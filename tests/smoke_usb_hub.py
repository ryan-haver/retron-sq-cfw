"""Run the packaged SQ kernel and USB Ethernet service with simulated hubs.

Use only temporary read-only disks, including a two-slot FAT32 reader.
No host USB passthrough or public network probe.
"""
import argparse
import errno
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from smoke_ethernet import offset, prepare
from sq_bench_roms import originals


def prepare_guest(image, work, local_only):
    prepare(image, work, False, None)
    root = work / "root"
    (root / "init").write_bytes((HERE / "arm/sq_usb_hub.sh").read_bytes())
    options = HERE.parent / "cfw/overlay/userdata/retroarch/config/gpSP/gpSP.opt"
    (root / "etc/hub-gpsp.opt").write_bytes(options.read_bytes())
    subprocess.run([
        "unsquashfs", "-force", "-no-progress", "-processors", "2", "-o", str(offset("rootfs")),
        "-d", root, image, "usr/bin/retroarch", "usr/lib/libretro/mgba_libretro.so",
        "usr/lib/libretro/gpsp_libretro.so", "usr/lib/libmali*.so*", "usr/lib/libgbm.so*",
        "usr/lib/libGLESv2.so*", "usr/lib/libEGL.so*", "usr/lib/libasound.so*",
        "usr/lib/libstdc++.so*", "usr/lib/libdrm.so*", "usr/lib/libwayland-*.so*",
        "usr/bin/udevadm", "usr/lib/libkmod.so*", "usr/lib/libz.so*",
        "usr/lib/libffi.so*", "usr/lib/libselinux.so*", "usr/lib/libpcre.so*",
    ], check=True, stdout=subprocess.DEVNULL)
    policy = subprocess.check_output([
        "unsquashfs", "-processors", "1", "-o", str(offset("rootfs")), "-cat",
        image, "etc/retron-storage.sh",
    ])
    (root / "etc/retron-storage.sh").write_bytes(policy)
    if local_only:
        (root / "local-only").touch()
    (root / "media/usb0").mkdir(parents=True, exist_ok=True)
    game = work / "sqpath.gba"
    game.write_bytes(originals(image)[0])
    marker = work / "hubtest.txt"
    for slot in (0, 1):
        marker.write_text(f"SQ-HUB-{slot}", encoding="ascii")
        # -C creates a new 40 MiB file under this run's private directory.
        media = work / f"slot{slot}.fat"
        subprocess.run(["mkfs.fat", "-C", "-F", "32", "-s", "1", media, "40960"], check=True)
        for item, name in ((marker, "hubtest.txt"), (game, "sqpath.gba")):
            subprocess.run(["mcopy", "-i", media, item, "::/" + name], check=True)
    subprocess.run(["mksquashfs", root, work / "mixed.sqsh", "-noappend", "-all-root",
                    "-processors", "2", "-comp", "gzip", "-no-progress"], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", work / "test.dtb",
                    HERE / "arm/sq_ethernet.dts"], check=True)


def emulate(work, nested, local_only):
    hub = "1.1" if nested else "1"
    bus = "bus=usb-bus.4,port="
    lan = f"device_add usb-net,{bus}{hub}.1,netdev=lan,id="
    input_check = "sendkey a 80\nmouse_move 4 2"
    actions = [
        ("HUB-DISK", f"device_add usb-bot,{bus}{hub}.4,id=reader,attached=false\n"
                     "device_add scsi-hd,bus=reader.0,drive=media,lun=0,scsi-id=0,removable=on\n"
                     "device_add scsi-hd,bus=reader.0,drive=media2,lun=1,scsi-id=0,removable=on\n"
                     "qom-set /machine/peripheral/reader attached true"),
        ("HUB-LAN1", lan + "eth1"),
        ("HUB-INPUT-online", input_check),
        ("HUB-UNPLUG", "device_del eth1"),
        ("HUB-INPUT-disconnected", input_check),
        ("HUB-LAN2", lan + "eth2"),
        ("HUB-INPUT-reconnected", input_check),
        ("HUB-EJECT", "device_del reader"),
        ("HUB-INPUT-ejected", input_check),
    ]
    args = [
        "qemu-system-arm", "-M", "orangepi-pc", "-smp", "4", "-nodefaults", "-no-reboot",
        "-display", "none", "-serial", "file:console", "-monitor", "stdio", "-nic", "none",
        "-kernel", "zImage", "-dtb", "test.dtb",
        "-append", "console=ttyS0,115200 loglevel=3 mem=256M root=/dev/sda rootwait "
                   "rootfstype=squashfs ro init=/init sq_hub_test=1",
        "-drive", "if=none,format=raw,file=mixed.sqsh,readonly=on,id=disk",
        "-drive", "if=none,format=raw,file=slot0.fat,readonly=on,id=media",
        "-drive", "if=none,format=raw,file=slot1.fat,readonly=on,id=media2",
        "-device", "usb-storage,bus=usb-bus.0,drive=disk",
        "-device", f"usb-hub,{bus}1,ports=4",
    ]
    if nested:
        args.extend(["-device", f"usb-hub,{bus}{hub},ports=4"])
    args.extend(["-device", f"usb-kbd,{bus}{hub}.2", "-device", f"usb-mouse,{bus}{hub}.3",
                 "-netdev", "user,id=lan,ipv6=off" + (",restrict=on" if local_only else "")])
    output = ""
    log = work / "console"
    with (work / "qemu.log").open("wb") as err, subprocess.Popen(
            args, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err) as vm:
        try:
            deadline = time.monotonic() + 165
            next_key = 0
            while vm.poll() is None and time.monotonic() < deadline:
                time.sleep(0.08)
                if not log.is_file():
                    continue
                try:
                    output = log.read_text(errors="replace")
                except OSError as exc:
                    # A concurrent append on a WSL-mounted NTFS directory can
                    # leave a short ENODATA window. Keep the original deadline.
                    if exc.errno == errno.ENODATA:
                        continue
                    raise
                if "HUB-FAIL" in output or "Kernel panic" in output:
                    break
                # HMP queues key transitions. Leave enough time for release
                # before the next press and before the independent evdev check.
                playing = output.rfind("HUB-PLAY-") > output.rfind("PLAY ")
                if playing and time.monotonic() >= next_key:
                    vm.stdin.write(b"sendkey right 320\n")
                    vm.stdin.flush()
                    next_key = time.monotonic() + 0.90
                if actions and actions[0][0] in output:
                    marker, cmd = actions.pop(0)
                    print(marker, flush=True)
                    vm.stdin.write((cmd + "\n").encode())
                    vm.stdin.flush()
                if "HUB-PASS" in output and not actions:
                    print("\n".join(s for s in output.splitlines()
                                    if s.startswith(("HUB-OK", "TOPO ", "DISK ", "NET ", "PLAY ", "HUB-PASS"))))
                    return
            detail = (work / "qemu.log").read_text(errors="replace")
            raise RuntimeError(detail[-500:] + "\n" + output[-1600:])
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
    parser.add_argument("--nested", action="store_true", help="insert a second four-port hub")
    parser.add_argument("--local-only", action="store_true", help="exercise DHCP without a gateway")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sq-hub-") as temp:
        prepare_guest(args.image.resolve(), Path(temp), args.local_only)
        emulate(Path(temp), args.nested, args.local_only)
