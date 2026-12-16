"""Prepare and inspect only fresh Linux extractions of the pinned stock filesystems."""

import hashlib
import os
import re
import stat
import subprocess
from pathlib import Path

from arm_runtime import closure, resolve
from release_image import digest, regular, require

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OVERLAY = REPO / "cfw/overlay"
SPLASH_SHA = "aa1c2cb1112c11ea00da498e4ffaa644f9daf2913db61accd56051c8334463ef"
ASSETS = ("asound.state", "gb.txt", "retroarch/autoconfig/Hyperkin_SQ.cfg")
STOCK_CORES = ("vbam", "mgba", "gpsp")
EXTRA_CORES = ("gambatte", "fceumm", "snes9x2005", "gpsp", "picodrive", "pcsx_rearmed")
INIT = (
    "rcS",
    "S00debug",
    "S05expand",
    "S10udev",
    "S21mountall.sh",
    "S49alsa",
    "S50retroarch",
    "S99debug",
)
PROGRAMS = ("cartridge_mount.sh", "drm-hotplug.sh", "volctrl.sh", "saves_watcher.sh",
            "sq-report", "sq-archive", "sq-clock")
DISABLED = (
    "etc/init.d/S50ui",
    "etc/init.d/S50usbdevice",
    "usr/share/usbmount/usbmount",
    "etc/usbmount/mount.d/01_try_launch_retroarch",
    "etc/usbmount/umount.d/01_kill_retroarch",
)
RULES = ("lib/udev/rules.d/61-usbdevice.rules", "lib/udev/rules.d/usbmount.rules")
ELF_ROOTS = (
    "/usr/bin/retroarch",
    "/usr/bin/fbv",
    "/usr/lib/libEGL.so.1",
    "/usr/lib/libGLESv2.so.2",
    "/usr/lib/libgbm.so.1",
    "/usr/bin/amixer",
    "/usr/sbin/alsactl",
    "/usr/bin/input-event-daemon",
    "/sbin/udevd",
    "/usr/bin/udevadm",
    "/bin/busybox",
    "/bin/bash",
)


def put(path, data, mode=0o755):
    require(not path.is_symlink(), f"refusing to replace a symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def overlay_text(name):
    data = regular(OVERLAY / name).read_bytes()
    require(
        data and b"\r" not in data and b"\0" not in data,
        f"empty, binary or CRLF overlay file: {name}",
    )
    return data


def merge_config(original, overrides):
    """Preserve stock keys we don't own. Replace each override exactly once."""
    keys = set()
    for line in overrides.splitlines():
        if line.lstrip().startswith("#") or not line.strip():
            continue
        match = re.fullmatch(r'(\w+)\s*=\s*"[^"]*"', line)
        require(match and match[1] not in keys, f"invalid or duplicate RetroArch setting: {line}")
        keys.add(match[1])
    keys.add("libretro_path")
    lines = []
    for line in original.splitlines():
        match = re.match(r"^\s*(\w+)\s*=", line)
        if not match or match[1] not in keys:
            lines.append(line)
    return "\n".join(lines) + "\n" + overrides


def install_splash(root):
    # All editions draw the same reviewed PNG from the immutable root.
    # Neither the stock boot partition nor its backup digest changes.
    logo = regular(OVERLAY / "etc/sq-unleashed.png").read_bytes()
    require(hashlib.sha256(logo).hexdigest() == SPLASH_SHA, "unexpected SQ Unleashed boot artwork")
    put(root / "etc/sq-unleashed.png", logo, 0o644)
    put(root / "etc/init.d/S12splash", overlay_text("etc/init.d/S12splash"))


def audit_splash(root):
    logo = regular(root / "etc/sq-unleashed.png")
    hook = regular(root / "etc/init.d/S12splash")
    require(digest(logo) == SPLASH_SHA and stat.S_IMODE(logo.stat().st_mode) == 0o644,
            "incorrect SQ Unleashed boot artwork or permissions")
    require(hook.read_bytes() == overlay_text("etc/init.d/S12splash")
            and stat.S_IMODE(hook.stat().st_mode) == 0o755, "incorrect SQ splash hook")


def install_ui(root, *, stock):
    # Use an allowlist. Neither the Windows-expanded tree, legacy sfdisk binary
    # nor any writable userdata script is a suitable rootfs overlay.
    for hook in INIT:
        name = f"etc/init.d/{hook}"
        put(root / name, overlay_text(name))
    install_splash(root)
    for program in PROGRAMS:
        name = f"usr/bin/{program}"
        put(root / name, overlay_text(name))
    for name in (
        "etc/fstab",
        "etc/udev/rules.d/99-cartridge.rules",
        "lib/udev/rules.d/61-sd-cards-auto-mount.rules",
    ):
        put(root / name, overlay_text(name), 0o644)
    put(root / "etc/retron-storage.sh", overlay_text("etc/retron-storage.sh"))
    put(root / "etc/check_dumper.sh", overlay_text("userdata/custom_check_dumper.sh"))
    put(root / "etc/reset-btn.sh", overlay_text("userdata/custom_reset-btn.sh"))
    disabled = (
        DISABLED if stock else DISABLED + ("etc/init.d/S22mountroms", "etc/init.d/S99debuglog")
    )
    for name in disabled:
        if stock:
            regular(root / name)
        elif not os.path.lexists(root / name):
            continue
        put(root / name, b"#!/bin/sh\n# CFW owns the UI and removable media.\nexit 0\n")
    for name in RULES:
        if stock:
            regular(root / name)
        put(root / name, b"# Media are handled by the CFW launcher.\n", 0o644)
    put(root / "etc/usbmount/usbmount.conf", b"ENABLED=0\n", 0o644)
    init = root / "etc/inittab"
    text = init.read_bytes()
    if stock:
        require(text.count(b"mount -o remount,rw /") == 1, "unexpected stock inittab")
    put(init, text.replace(b"mount -o remount,rw /", b"mount -o remount,ro /"), 0o644)
    put(root / "etc/default/logging", b'SYSLOGD_ARGS="-n -s 64 -b 1"\nKLOGD_ARGS="-n"\n', 0o644)


def install_root(root):
    install_ui(root, stock=True)
    (root / "dev/console").chmod(0o600)


def check_handheld_remaps(config):
    """The SQ profile supplies RetroPad buttons. A core remap must not swap A and B again."""
    for core in ("gpSP", "Gambatte"):
        path = regular(config / "remaps" / core / f"{core}.rmp")
        text = path.read_text(encoding="utf-8")
        for player in (1, 2):
            for button, target in (("a", "8"), ("b", "0")):
                key = f"input_player{player}_btn_{button}"
                matches = re.findall(r"^[ \t]*" + key + r'[ \t]*=[ \t]*"([^"]*)"[ \t]*$', text, re.M)
                require(matches == [target], f"incorrect {core} remap: {key}")


def install_userdata(user):
    assets = {name: digest(user / name) for name in ASSETS}
    config = user / "retroarch/retroarch.cfg"
    overrides = overlay_text("userdata/retroarch/retroarch.cfg").decode()
    merged = merge_config(regular(config).read_text(encoding="utf-8"), overrides)
    put(config, merged.encode(), 0o644)
    for name in (
        "rom",
        "saves",
        "states",
        "retroarch/database",
        "retroarch/database/rdb",
        "retroarch/database/cursors",
        "retroarch/system",
        "retroarch/playlists",
        "retroarch/config",
        "retroarch/thumbnails",
        "retroarch/assets",
        "retroarch/screenshots",
    ):
        (user / name).mkdir(exist_ok=True)
    source = OVERLAY / "userdata"
    for subdir in ("autoconfig", "config"):
        for path in (source / "retroarch" / subdir).rglob("*"):
            if path.suffix not in (".cfg", ".opt", ".rmp"):
                continue
            rel = path.relative_to(source)
            require(not (user / rel).exists(), f"would overwrite a stock profile: {rel}")
            put(user / rel, overlay_text(path.relative_to(OVERLAY)), 0o644)
    return assets


def install_binaries(root, target=None, cores=None):
    """Use only an explicit Buildroot result or an explicitly selected core directory."""
    if target:
        binary = regular(target / "usr/bin/retroarch")
        require(binary.stat().st_size > 0, "empty Buildroot frontend")
        put(root / "usr/bin/retroarch", binary.read_bytes())
    if cores:
        files = sorted(cores.glob("*_libretro.so"))
        require(files, f"no cores in {cores}")
        for file in files:
            require(
                file.name in {f"{name}_libretro.so" for name in EXTRA_CORES},
                f"undeclared core: {file.name}",
            )
            require(
                0 < regular(file).stat().st_size <= 32 * 1024 * 1024, f"invalid core: {file.name}"
            )
            put(root / "usr/lib/libretro" / file.name, file.read_bytes())


def inventory(root):
    """Include modes, case-sensitive names, symlink text, node numbers and bytes."""
    items = {}
    for folder, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            file = Path(folder) / name
            attr = file.lstat()
            if stat.S_ISREG(attr.st_mode):
                item = ("file", digest(file))
            elif stat.S_ISLNK(attr.st_mode):
                item = ("link", os.readlink(file))
            elif stat.S_ISDIR(attr.st_mode):
                item = ("dir",)
            elif stat.S_ISCHR(attr.st_mode):
                item = ("char", attr.st_rdev)
            else:
                raise ValueError(f"unexpected filesystem entry: {file}")
            items[file.relative_to(root).as_posix()] = (
                stat.S_IMODE(attr.st_mode),
                attr.st_uid,
                attr.st_gid,
                *item,
            )
    return items


def audit_tree(root, user, assets):
    reader = regular(root / "usr/lib/sq-reader/loop.ko")
    require(reader.read_bytes()[:6] == b"\x7fELF\x01\x01" and stat.S_IMODE(reader.stat().st_mode) == 0o644,
            "missing SQ cartridge isolation module")
    subprocess.run(["sh", HERE / "remediate_boot_issues.sh", root], check=True)
    subprocess.run(["sh", REPO / "scripts/verify/check_libmali_deps.sh", root], check=True)
    for name in (
        "dev/pts",
        "dev/shm",
        "proc",
        "sys",
        "tmp",
        "run",
        "userdata",
        "mnt/sdcard",
        "media/usb0",
    ):
        require(
            (root / name).is_dir() and resolve(root, name) == root / name,
            f"missing or linked mount point: {name}",
        )
    for name in (
        "bin/sh",
        "sbin/init",
        "usr/bin/flock",
        "usr/bin/sha256sum",
        "usr/bin/mkfifo",
        "usr/bin/awk",
        "usr/bin/head",
        "bin/stat",
        "bin/date",
        "usr/bin/readlink",
        "bin/mount",
        "bin/umount",
        "bin/sync",
        "bin/sleep",
    ):
        require(resolve(root, name) == root / "bin/busybox", f"missing stock applet: {name}")
    console = root / "dev/console"
    require(
        console.is_char_device() and console.stat().st_rdev == os.makedev(5, 1),
        "missing /dev/console character device (5,1)",
    )
    for name in ("etc/shadow", "etc", "usr/bin", "etc/init.d"):
        require(not (root / name).lstat().st_mode & 0o002, f"world-writable: {name}")
    require(not (root / "etc/shadow").stat().st_mode & 0o077, "incorrect shadow mode")
    require(
        {k: digest(user / k) for k in assets} == assets, "stock audio/controller assets changed"
    )
    config = (user / "retroarch/retroarch.cfg").read_text()
    check_handheld_remaps(user / "retroarch/config")
    gp_options = (user / "retroarch/config/gpSP/gpSP.opt").read_text()
    require(
        re.findall(r'^gpsp_drc\s*=\s*"(.*)"$', gp_options, re.MULTILINE) == ["disabled"],
        "keep gpSP dynamic recompiler off for the tested SQ core-switch workaround",
    )
    require(
        re.findall(r'^gpsp_save_method\s*=\s*"(.*)"$', gp_options, re.MULTILINE) == ["libretro"],
        "gpSP must use frontend-managed saves",
    )
    for key, value in (
        ("libretro_directory", "/usr/lib/libretro"),
        ("log_verbosity", "true"),
        ("core_info_cache_enable", "false"),
        ("video_context_driver", ""),
        ("savefile_directory", "/userdata/saves"),
        ("savestate_directory", "/userdata/states"),
        ("aspect_ratio_index", "22"),
        ("input_menu_toggle_gamepad_combo", "4"),
        ("content_database_path", "/userdata/retroarch/database/rdb"),
        ("libretro_info_path", "/usr/lib/libretro"),
        ("audio_out_rate", "48000"),
        ("audio_resampler", "sinc"),
        ("audio_rate_control_delta", "0.005"),
    ):
        require(
            re.findall(r"^" + key + r'\s*=\s*"(.*)"$', config, re.MULTILINE) == [value],
            f"configuration drift: {key}",
        )
    cores = sorted((root / "usr/lib/libretro").glob("*_libretro.so"))
    require(
        {f"{c}_libretro.so" for c in STOCK_CORES} <= {f.name for f in cores}, "missing stock core"
    )
    paths = list(ELF_ROOTS) + ["/" + f.relative_to(root).as_posix() for f in cores]
    audit_splash(root)
    for program in ("sq-provision", "sq-rescue"):
        if (root / "usr/bin" / program).exists():
            paths.append(f"/usr/bin/{program}")
    if (root / "etc/init.d/S41ethernet").exists():
        paths.extend("/usr/lib/sq-ethernet/" + name
                     for name in ("check", "live", "dropbear", "dropbearkey", "serve"))
        paths.append("/lib/libnss_files.so.2")
        paths.append("/lib/libnss_dns.so.2")
    result = closure(root, paths)
    print(f"Validated {len(result['objects'])} ARM objects and {len(cores)} cores.")
    return {obj["path"]: obj["sha256"] for obj in result["objects"]}
