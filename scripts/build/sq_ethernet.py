"""Build the read-only cartridge adapter and optional USB LAN drivers offline."""

import os
import re
import struct
import subprocess
import sys

from arm_runtime import resolve
from build_kernel import snapshot
from prepare_release import REPO, merge_config, put
from release_image import digest, regular, require
from sq_field import compile_arm
from sq_bench import install_bench

sys.path.insert(0, str(REPO / "scripts/device"))
from sq_boot import KERNEL_PARTS, extract

TREE = "4d34316e3f41f55dfa26674e262ba7c5aa3900c6"
VERMAGIC = b"4.4.159 SMP mod_unload ARMv7 p2v8 "
CROSS = "arm-linux-gnueabihf-"
ECM_PATCH = REPO / "cfw/ethernet/rtl8153-ecm.patch"
# Order matters for insmod. Kbuild handles composite drivers and their aliases.
MODULES = {
    "mii": "MII",
    "libphy": "PHYLIB",
    "microchip": "MICROCHIP_PHY",
    "usbnet": "USB_USBNET",
    # Prefer ECM if USB core already picked it. Older r8152 can switch
    # away from working ECM before recognizing an unsupported revision.
    "cdc_ether": "USB_NET_CDCETHER",
    "r8152": "USB_RTL8152",
    "asix": "USB_NET_AX8817X",
    "ax88179_178a": "USB_NET_AX88179_178A",
    "cdc_ncm": "USB_NET_CDC_NCM",
    "smsc95xx": "USB_NET_SMSC95XX",
    "dm9601": "USB_NET_DM9601",
    "sr9700": "USB_NET_SR9700",
    "lan78xx": "USB_LAN78XX",
}


def stock_exports(image):
    """Only for the SHA-pinned stock Image in sq_boot.extract.

    ARM kernel_symbol is a pair of little-endian 32-bit pointers. The two
    sorted tables precede __ksymtab_strings. This kernel has no MODVERSIONS.
    Supply the real exports to modpost even though we never rebuild vmlinux.
    """
    base = 0xC0008000
    normal, gpl, strings = 0x79AA68, 0x7A30A8, 0x7A93C0
    require(VERMAGIC + b"\0" in image, "stock module ABI changed")
    result = {}
    for offset in range(normal, strings, 8):
        _, pointer = struct.unpack_from("<II", image, offset)
        start = pointer - base
        require(strings <= start < len(image), "bad kernel export pointer")
        name = image[start:start + 160].split(b"\0", 1)[0].decode("ascii")
        require(re.fullmatch(r"\w+", name) and name not in result, "bad kernel export")
        result[name] = "EXPORT_SYMBOL" if offset < gpl else "EXPORT_SYMBOL_GPL"
    return result


def check_module(path, available):
    data = regular(path).read_bytes()
    require(data[:6] == b"\x7fELF\x01\x01" and data[16:20] == b"\x01\x00\x28\x00",
            f"expected an ARM relocatable object: {path}")
    require(b"vermagic=" + VERMAGIC + b"\0" in data, f"wrong module ABI: {path}")
    symbols = subprocess.check_output([CROSS + "nm", "-P", path], text=True)
    imports, exports = set(), set()
    for line in symbols.splitlines():
        name, kind, *_ = line.split()
        if kind == "U":
            imports.add(name)
        elif name.startswith("__ksymtab_"):
            exports.add(name[len("__ksymtab_"):])
    missing = imports - available
    require(not missing, f"{path.name}: unresolved imports {sorted(missing)}")
    require(not exports & available, f"duplicate kernel export from {path.name}")
    available.update(exports)


def build_modules(work, boot, ethernet):
    parts = extract(regular(boot).read_bytes())
    exports = stock_exports(parts["Image"])
    tree = work / "kernel"
    snapshot(tree, TREE, [])
    if ethernet:
        subprocess.run(["git", "apply", "--no-index", regular(ECM_PATCH)], cwd=tree, check=True)
    config = tree / ".config"
    config.write_bytes(parts["kernel.config"])
    env = dict(os.environ, ARCH="arm", CROSS_COMPILE=CROSS, LC_ALL="C",
               KBUILD_BUILD_USER="builder", KBUILD_BUILD_HOST="retron",
               PYTHONDONTWRITEBYTECODE="1")
    for key in ("KBUILD_OUTPUT", "KCONFIG_CONFIG", "MAKEFLAGS", "MFLAGS", "LOCALVERSION"):
        env.pop(key, None)

    def make(*args):
        # Select GCC directly. The SDK's optional gcc-wrapper uses Python 2.
        subprocess.run(["make", "-s", "-j4", "HOSTCFLAGS=-O2 -std=gnu89 -fcommon",
                        "CC=" + CROSS + "gcc", *args], cwd=tree, env=env, check=True)

    make("olddefconfig")
    make("modules_prepare")
    require(config.read_bytes() == parts["kernel.config"], "kernel configuration drift")
    (tree / "Module.symvers").write_text("".join(
        f"0x00000000\t{name}\tvmlinux\t{kind}\n" for name, kind in exports.items()
    ))
    # Restrict external Kbuild to the requested drivers. The kernel headers
    # and all ABI-sensitive configuration stay exactly as the SQ shipped.
    # The stock kernel has loop disabled. Build the stock tree's own loop
    # driver as a separate module without changing the kernel or its ABI.
    make("M=drivers/block", "CONFIG_BLK_DEV_LOOP=m",
         "KCFLAGS=-Wno-missing-attributes -DCONFIG_BLK_DEV_LOOP_MIN_COUNT=1", "modules")
    loop = tree / "drivers/block/loop.ko"
    require(list((tree / "drivers/block").rglob("*.ko")) == [loop],
            "unexpected reader module set")
    subprocess.run([CROSS + "strip", "--strip-debug", loop], check=True)
    check_module(loop, set(exports))
    if not ethernet:
        return loop, {}
    make("M=drivers/net", "CONFIG_USB_NET_DRIVERS=m",
         "KCFLAGS=-Wno-missing-attributes -DCONFIG_USB_RTL8152_MODULE=1",
         *(f"CONFIG_{key}=m" for key in MODULES.values()), "modules")
    modules = list((tree / "drivers/net").rglob("*.ko"))
    paths = {file.stem: file for file in modules}
    require(len(modules) == len(MODULES) and paths.keys() == MODULES.keys(),
            "unexpected Ethernet module set")
    subprocess.run([CROSS + "strip", "--strip-debug", *modules], check=True)
    available = set(exports)
    for name in MODULES:
        check_module(paths[name], available)
    return loop, paths


def install_modules(work, root, user, boot, ethernet):
    loop, paths = build_modules(work, boot, ethernet)
    for name in ("sbin/insmod", "bin/mount", "bin/umount"):
        require(resolve(root, name) == root / "bin/busybox", "missing applet " + name)
    dest = root / "usr/lib/sq-reader/loop.ko"
    put(dest, loop.read_bytes(), 0o644)
    features = {"cartridge_reader": {
        "access": "loop-read-only",
        "source_tree": TREE,
        "kernel_sha256": KERNEL_PARTS["Image"],
        "vermagic": VERMAGIC.decode().rstrip(),
        "loop_sha256": digest(dest),
    }}
    if ethernet:
        features["usb_ethernet"] = install_ethernet(work, root, user, paths)
    return features


def private_defaults(user):
    # The inherited updater uses HTTP and the core directory is read-only.
    # Keep automatic network actions and inbound remote commands disabled.
    keys = ("netplay_public_announce", "netplay_nat_traversal", "network_cmd_enable",
            "network_remote_enable", "network_on_demand_thumbnails",
            "core_updater_auto_extract_archive", "menu_show_core_updater",
            "menu_show_online_updater")
    config = regular(user / "retroarch/retroarch.cfg")
    settings = "".join(f'{key} = "false"\n' for key in keys)
    put(config, merge_config(config.read_text(), settings).encode(), 0o644)


def install_ethernet(work, root, user, paths):
    for name in ("sbin/insmod", "sbin/ifconfig", "sbin/udhcpc", "sbin/ip",
                 "bin/mktemp", "usr/bin/flock", "usr/bin/readlink", "usr/bin/sha256sum",
                 "usr/bin/id", "usr/bin/awk", "usr/bin/cmp", "usr/bin/hexdump"):
        require(resolve(root, name) == root / "bin/busybox", "missing applet " + name)
    require(os.readlink(root / "etc/resolv.conf") == "../tmp/resolv.conf",
            "expected the SQ volatile resolver")
    dest = root / "usr/lib/sq-ethernet"
    for name in MODULES:
        put(dest / (name + ".ko"), paths[name].read_bytes(), 0o644)
    put(dest / "modules", "".join(n + "\n" for n in MODULES).encode(), 0o644)
    for source, target in (("S41ethernet.sh", root / "etc/init.d/S41ethernet"),
                           ("lease.sh", dest / "lease")):
        file = regular(REPO / "cfw/ethernet" / source)
        data = file.read_bytes()
        require(data.startswith(b"#!/bin/sh\n") and b"\r" not in data, "invalid " + source)
        subprocess.run(["sh", "-n", file], check=True)
        put(target, data)
    compile_arm("sq_link.c", dest / "check")
    compile_arm("sq_live.c", dest / "live")
    ssh = install_bench(work, root, dest)
    private_defaults(user)
    return {
        "source_tree": TREE,
        "rtl8153_ecm_patch_sha256": digest(ECM_PATCH),
        "kernel_sha256": KERNEL_PARTS["Image"],
        "config_sha256": KERNEL_PARTS["kernel.config"],
        "vermagic": VERMAGIC.decode().rstrip(),
        "load_order": list(MODULES),
        "live_status": {"default": "off", "protocol": "SQ1", "port": 39307,
                        "sha256": digest(dest / "live")},
        "bench_ssh": ssh,
        "modules": {name: digest(paths[name]) for name in MODULES},
    }
