"""Exercise a packaged SQ kernel, USB LAN modules and userspace with QEMU.

The virtual board provides an EHCI boot disk and a separate OHCI hub with
keyboard and hot-pluggable CDC Ethernet. It cannot verify the SQ's DWC2,
connector power or a particular physical adapter. No host devices are used.
"""

import argparse
import contextlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts/device"))
from sq_boot import BOOT_BYTES, extract
import sq_live
import sq_connect
from release_image import offset, require, verify


TEST_ID = "c0de0123456789ab"

# The emulated adapter exercises CDC ECM only. Also check the two model
# IDs read from the physical bench dongles against the *packaged* drivers.
BENCH_ALIASES = {
    "asix": b"usb:v0B95p1780d*dc*dsc*dp*ic*isc*ip*in*",
    "ax88179_178a": b"usb:v0B95p1790d*dc*dsc*dp*ic*isc*ip*in*",
    "cdc_ether": b"usb:v*p*d*dc*dsc*dp*ic02isc06ip00in*",
}


def check_bench_drivers(folder):
    order = (folder / "modules").read_text(encoding="ascii").splitlines()
    for name, alias in BENCH_ALIASES.items():
        require(order.count(name) == 1, f"missing or repeated driver: {name}")
        entries = (folder / (name + ".ko")).read_bytes().split(b"\0")
        require(b"alias=" + alias in entries, f"{name}: missing bench USB alias")


def prepare(image, work, online, hold_x, live=False, ssh=False):
    verify(image)
    with image.open("rb") as stream:
        stream.seek(offset("boot"))
        kernel = extract(stream.read(BOOT_BYTES))["zImage"]
    (work / "zImage").write_bytes(kernel)
    root = work / "root"
    subprocess.run([
        "unsquashfs", "-no-progress", "-processors", "2", "-o", str(offset("rootfs")),
        "-d", root, image, "bin", "sbin", "lib", "etc/nsswitch.conf", "etc/resolv.conf",
        "etc/passwd", "etc/group", "etc/shells", "etc/sq-build", "etc/init.d/S41ethernet",
        "usr/lib/sq-ethernet", "usr/bin/cmp", "usr/bin/cut", "usr/bin/id", "usr/bin/hexdump",
        "usr/bin/sha256sum", "usr/bin/tr", "usr/bin/tail",
        "usr/bin/readlink", "usr/bin/flock", "usr/bin/awk", "usr/bin/head", "usr/bin/env",
        "usr/lib/libretro/sqcheck_libretro.so",
    ], check=True, stdout=subprocess.DEVNULL)
    require((root / "etc/init.d/S41ethernet").is_file(), "choose an Ethernet build")
    check_bench_drivers(root / "usr/lib/sq-ethernet")
    for name in ("proc", "sys", "dev", "tmp", "run"):
        (root / name).mkdir()
    shutil.copyfile(HERE / "arm/sq_ethernet.sh", root / "init")
    (root / "init").chmod(0o755)
    if online:
        (root / "online").touch()
    if live:
        require((root / "usr/lib/sq-ethernet/live").is_file(), "choose an SQ live build")
        # This guest has no MMC controller. Substitute a read-only test directory
        # for the verified ROMS volume. The SD fixtures test the real mount checks.
        (root / "mnt/sdcard").mkdir(parents=True)
        (root / "mnt/sdcard/SQ-LIVE.TXT").write_text(f"SQ1 10.0.2.2 {TEST_ID}\n")
        (root / "etc/retron-storage.sh").write_text(
            "ROMS=/mnt/sdcard\nroms_ready() { [ -r /mnt/sdcard/SQ-LIVE.TXT ]; }\n"
            "USERDATA=/tmp/userdata\nuserdata_ready() { [ -d /tmp/userdata ]; }\n")
        (root / "live-test").touch()
    if ssh:
        pc = work / "test-pc"
        sq_connect.setup(pc, "10.0.2.2")
        shutil.copyfile(pc / "SQ-SSH.PUB", root / "mnt/sdcard/SQ-SSH.PUB")
        (root / "ssh-test").touch()
    if hold_x:
        require((root / "usr/lib/libretro/sqcheck_libretro.so").is_file(),
                "controller check requires Hardware or Universal")
        shutil.copyfile(hold_x, root / "sq-hold")
        (root / "sq-hold").chmod(0o755)
    subprocess.run(["mksquashfs", root, work / "guest.sqsh", "-noappend", "-all-root",
                    "-processors", "2", "-comp", "gzip", "-no-progress"], check=True,
                   stdout=subprocess.DEVNULL)


def check_bench(work, port, code, online):
    pc = work / "test-pc"
    host = "127.0.0.1"
    sq_connect.verify_host(pc, host, code, port)

    def fetch(key_dir, command):
        return sq_connect.request(key_dir, command, port=port, host=host)

    status = fetch(pc, "status")
    require(b"boot 7\n" in status and b"network " in status, "missing SSH status")
    version = re.search(rb"^build SQ [a-z]+ ([0-9]{2}) ", status, re.MULTILINE)
    require(version is not None, "missing build revision")
    if int(version[1]) >= 10:
        require(status.splitlines().count(b"flag recovery.log") == 1,
                "missing SSH menu recovery flag")
    if int(version[1]) >= 12:
        for key in (b"available_kib", b"shared_kib", b"anonymous_kib", b"cached_kib",
                    b"unreclaimable_slab_kib", b"swap_free_kib", b"cma_free_kib"):
            values = [row[len(key)+1:] for row in status.splitlines() if row.startswith(key + b" ")]
            require(len(values) == 1 and re.fullmatch(rb"[0-9]{1,10}", values[0]),
                    "missing or invalid kernel counter " + key.decode())
        print("Verified seven kernel memory counters in the packaged SSH status")
    require(b"private diagnostic text" not in status, "recovery text leaked through status")
    progress = fetch(pc, "progress")
    require(b"marker 001" in progress and b"score 02" in progress, f"bad test progress {progress!r}")
    require(b"H: Handlers=" in fetch(pc, "inputs"), "missing input report")
    sq_connect.export_reports(pc, work / "export", fetch)
    require(set(sq_connect.read_export(work / "export")[7]) == {"START", "READY"},
            "incomplete SSH report export")
    result = subprocess.run(sq_connect.ssh_args(host, port, pc / "known_hosts", pc / "id_ed25519") +
                            ["unknown-action"], capture_output=True, timeout=15)
    require(result.returncode == 2 and not result.stdout, "unexpected command accepted")
    if online:
        require(b"Requested" in fetch(pc, "test-link"), "bench link test failed")
    print("Verified SSH display code, allowed diagnostics, test saves and command restriction")


def emulate(work, online, receiver=None, ssh=False):
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", work / "test.dtb",
                    HERE / "arm/sq_ethernet.dts"], check=True)
    log = work / "console"
    messages = set()
    network = "user,id=lan,ipv6=off"
    paired = False
    if ssh:
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        network += f",hostfwd=tcp:127.0.0.1:{port}-:2222"
    commands = [
        ("SQ-ATTACH", "device_add usb-net,bus=usb-bus.4,port=1.1,netdev=lan,id=eth1"),
        ("SQ-DETACH", "device_del eth1"),
        ("SQ-REATTACH", "device_add usb-net,bus=usb-bus.4,port=1.1,netdev=lan,id=eth2"),
    ]
    with (work / "qemu.log").open("wb") as errors, subprocess.Popen([
        "qemu-system-arm", "-M", "orangepi-pc", "-smp", "4", "-nodefaults", "-no-reboot",
        "-display", "none", "-serial", "file:console", "-monitor", "stdio", "-nic", "none",
        "-kernel", "zImage", "-dtb", "test.dtb",
        "-append", "console=ttyS0,115200 loglevel=3 mem=256M root=/dev/sda rootwait "
                   "rootfstype=squashfs ro init=/init",
        "-drive", "if=none,format=raw,file=guest.sqsh,readonly=on,id=disk",
        "-device", "usb-storage,bus=usb-bus.0,drive=disk",
        "-device", "usb-hub,bus=usb-bus.4,port=1",
        "-device", "usb-kbd,bus=usb-bus.4,port=1.2",
        "-netdev", network,
    ], cwd=work, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
       stderr=errors) as vm:
        deadline = time.monotonic() + (170 if ssh else 100)
        output = ""
        next_key = time.monotonic()
        try:
            while vm.poll() is None and time.monotonic() < deadline:
                time.sleep(0.2)
                if not log.exists():
                    continue
                output = log.read_text(errors="replace")
                if receiver:
                    try:
                        data, _ = receiver.recvfrom(256)
                    except BlockingIOError:
                        pass
                    else:
                        sample = sq_live.decode(data, TEST_ID)
                        require(sample is not None, "bad SQ status packet")
                        if sample.session not in messages:
                            print(sample.display(), flush=True)
                        require(sample.boot == 7 and sample.driver == "cdc_ether" and
                                sample.cart == "LOADER" and sample.log == "OK" and
                                sample.roms == "OK" and sample.kernel == "OK", "status drift")
                        messages.add(sample.session)
                if "SQ-FAIL" in output or "Kernel panic" in output:
                    break
                if ssh and not paired:
                    code = re.search(r"SQ-PAIR 10\.0\.2\.15 ([A-F0-9]{16})", output)
                    if code:
                        require("SQ-SNAPSHOT-OK" in output, "missing local snapshot check")
                        print("Verified the guest snapshot and save markers before pairing", flush=True)
                        check_bench(work, port, code[1], online)
                        paired = True
                    elif "SQ-ATTACH" in output and time.monotonic() >= next_key:
                        # The virtual board idles with no RNG peripheral. Exercise
                        # the guest's own input and interrupt timing sources while
                        # getrandom waits. No key material is provided by the image.
                        key = secrets.choice(("up", "left", "right", "down"))
                        vm.stdin.write(f"sendkey {key} {50 + secrets.randbelow(110)}\n".encode())
                        vm.stdin.flush()
                        next_key = time.monotonic() + 0.2 + secrets.randbelow(450) / 1000
                if commands and commands[0][0] in output:
                    marker, cmd = commands.pop(0)
                    print(marker, flush=True)
                    vm.stdin.write((cmd + "\n").encode())
                    vm.stdin.flush()
                if "SQ-PASS" in output:
                    require(paired == ssh, "SSH test did not finish")
                    if receiver:
                        require({"STARTED", "RELEASED"} <= messages, "missing live status")
                        if ssh:
                            require("RECOVERY" in messages, "missing live recovery flag")
                        print("Received opt-in SQ status through QEMU's loopback gateway")
                    require(not commands and ("SQ-INTERNET" in output) == online,
                            "test skipped a requested step")
                    if (work / "root/sq-hold").exists():
                        require("SQ-BUTTON" in output, "core test did not run")
                        print("Passed 120-frame X hold and rendered result in the packaged core")
                        if ssh:
                            require("SQ-PAIR-SCREEN" in output, "missing SQ pairing overlay")
                            print("Verified the Select hold, pairing overlay and timeout")
                    print("Passed module load, keyboard, hub, DHCP, gateway, unplug, "
                          "reattach and cleanup" + (" plus public DNS and TCP" if online else ""))
                    return
            detail = (work / "qemu.log").read_text(errors="replace")
            # Avoid printing a temporary pairing code on a later failure.
            tail = re.sub(r"SQ-PAIR [^\r\n]*", "SQ-PAIR [hidden]", output)
            raise RuntimeError(detail[-500:] + "\n" + tail[-1200:])
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    vm.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--online", action="store_true",
                        help="also ask the guest to resolve example.com and connect to TCP 443")
    parser.add_argument("--hold-x", type=Path, help="trusted ARM build of tests/arm/sq_hold.c")
    parser.add_argument("--live", action="store_true",
                        help="exercise the packaged sender against a loopback-only host socket")
    parser.add_argument("--ssh", action="store_true",
                        help="test key-only diagnostics using temporary guest and PC keys")
    args = parser.parse_args()
    if args.ssh:
        args.live = True
    if args.hold_x and not args.online:
        parser.error("--hold-x requires --online")
    with tempfile.TemporaryDirectory(prefix="sq-ethernet-") as temp, contextlib.ExitStack() as stack:
        receiver = None
        if args.live:
            receiver = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            receiver.bind(("127.0.0.1", sq_live.PORT))
            receiver.setblocking(False)
        prepare(args.image.resolve(), Path(temp), args.online, args.hold_x, args.live, args.ssh)
        emulate(Path(temp), args.online, receiver, args.ssh)
