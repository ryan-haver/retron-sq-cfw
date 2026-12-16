"""Replay a reader disconnect with the packed ARM kernel and two virtual USB ports.

Only the test guest maps QEMU port 1 to the SQ reader and uses RAM for
userdata. Generated FAT16 and FAT32 snapshots use the observed BTE disk
and partition sizes. The guest runs the packaged udev rules and checks
backing counters before and after use. A different port takes the old
name before the first reconnects.
"""

import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from smoke_ethernet import offset, prepare
from sq_bench_roms import originals
from sq_patterns import patterns


SCENARIOS = ("basic", "gb", "gbc", "max-gba")


def media(root, image, scenario):
    """Build only original fixtures. The two readers have different saves."""
    if scenario not in SCENARIOS:
        raise ValueError("Unsupported test cartridge")
    ext = scenario if scenario in ("gb", "gbc") else "gba"
    game = root / ("sqpath." + ext)
    if ext == "gba":
        data, tag = originals(image)[0], None
    else:
        _, _, tag, _, data = next(item for item in patterns() if item[0].lower() == ext)
    with game.open("xb") as stream:
        stream.write(data)
        if scenario == "max-gba":
            # Exercise the same total read size as the physical loader while
            # retaining the original SQ Path header. Index every 4 KiB block.
            for i in range(1, 8192):
                stream.write(struct.pack("<I", i) + bytes(4092))
    digest = hashlib.sha256(game.read_bytes()).hexdigest()
    (root / "reader-fixture").write_bytes(f"{scenario} {digest}\n".encode("ascii"))
    if scenario != "basic":
        for bits in (16, 32):
            header = bytes((tag, bits//16)) if tag else b"SQP\x01" + bytes((bits, 255-bits))
            (root / f"battery{bits}").write_bytes(header.ljust(8192 if tag else 32768, b"\0"))
        if tag:
            # Stand in for progress written by the game between insertions.
            (root / "progress").write_bytes(bytes((tag, 2, 42)) + bytes(8189))
    return game


def make_reader(work, game, bits, battery=None):
    # The SQ 08 report identifies the capacity and partition geometry.
    # Exercise both FAT variants without assuming either was on the cart.
    cluster, partition_type = {16: ("4", 0x0E), 32: ("1", 0x0C)}[bits]
    fat = work / f"test{bits}.fat"
    subprocess.run(["mkfs.fat", "-C", "-F", str(bits), "-s", cluster, fat, "80896"], check=True)
    subprocess.run(["mcopy", "-i", fat, game, "::/" + game.name], check=True)
    if battery is not None:
        subprocess.run(["mcopy", "-i", fat, battery, "::/sqpath.sav"], check=True)
    if fat.stat().st_size != 161792 * 512:
        raise ValueError("Unexpected test partition size")
    mbr = bytearray(512)
    mbr[450] = partition_type
    struct.pack_into("<II", mbr, 454, 2048, 161792)
    mbr[510:] = b"\x55\xaa"
    with (work / f"reader{bits}.img").open("xb") as disk, fat.open("rb") as data:
        disk.write(mbr)
        disk.truncate(243712 * 512)
        disk.seek(2048 * 512)
        shutil.copyfileobj(data, disk)


def fixture(image, work, scenario="basic"):
    prepare(image, work, False, None)
    root = work / "root"
    subprocess.run([
        "unsquashfs", "-force", "-no-progress", "-processors", "2", "-o", str(offset("rootfs")),
        "-d", root, image, "etc/retron-storage.sh", "usr/bin/cartridge_mount.sh",
        "usr/bin/sq-archive", "usr/bin/basename", "usr/bin/dirname", "usr/lib/sq-reader/loop.ko",
        "etc/init.d/S10udev", "etc/udev", "usr/lib/udev", "usr/bin/udevadm",
        "usr/lib/libkmod.so*", "usr/lib/libselinux.so*", "usr/lib/libpcre.so*",
        "usr/lib/libz.so*", "usr/lib/libffi.so*",
    ], check=True, stdout=subprocess.DEVNULL)
    for name in ("media/usb0", "userdata"):
        (root / name).mkdir(parents=True)
    for name in ("etc/retron-storage.sh", "usr/bin/cartridge_mount.sh"):
        path = root / name
        source = path.read_text()
        internal = "/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/*"
        if source.count(internal) != 1:
            raise ValueError("Check the guest mapping against the current reader policy")
        source = source.replace(internal, "*/2-1.1/2-1.1:1.0/*")
        if name.startswith("etc/"):
            # Adapt the R/O USB identity check to QEMU's virtual MSD.
            source = (source.replace("/3-1:1.1/", "/2-1.1:1.0/").replace("/3-1/", "/2-1.1/")
                      .replace(" = 2e24 ]", " = 46f4 ]").replace(" = 888c ]", " = 0001 ]"))
            source += '\nuserdata_ready() { [ -d /userdata ] && [ "$$" != 1 ]; }\n'
        path.write_text(source)
    shutil.copyfile(HERE / "arm/sq_reader.sh", root / "init")
    game = media(root, image, scenario)
    for bits in (16, 32):
        make_reader(work, game, bits, None if scenario == "basic" else root / f"battery{bits}")
    subprocess.run(["mksquashfs", root, work / "reader.sqsh", "-noappend", "-all-root",
                    "-processors", "2", "-comp", "gzip", "-no-progress"], check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", work / "test.dtb",
                    HERE / "arm/sq_ethernet.dts"], check=True)


def run(work, timeout=90):
    args = [
        "qemu-system-arm", "-M", "orangepi-pc", "-smp", "4", "-nodefaults", "-no-reboot",
        "-display", "none", "-serial", "file:console", "-monitor", "stdio", "-nic", "none",
        "-kernel", "zImage", "-dtb", "test.dtb",
        "-append", "console=ttyS0,115200 loglevel=3 mem=256M root=/dev/sda rootwait "
                   "rootfstype=squashfs ro init=/init sq_reader_test=1",
        "-drive", "if=none,format=raw,file=reader.sqsh,readonly=on,id=root",
        "-device", "usb-storage,bus=usb-bus.0,drive=root",
        "-device", "usb-hub,bus=usb-bus.4,port=1,ports=4",
    ]
    actions = []
    for name, port, bits in (("FIRST", 1, 16), ("OTHER", 2, 16), ("RETURN", 1, 32)):
        args.extend(["-drive", f"if=none,format=raw,file=reader{bits}.img,snapshot=on,id=media{name}"])
        actions.append(("READER-" + name, "device_add usb-storage,bus=usb-bus.4,"
                        f"port=1.{port},drive=media{name},id=reader{name}"))
    actions.insert(1, ("READER-UNPLUG", "device_del readerFIRST"))
    log = work / "console"
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, cwd=work) as vm:
        try:
            end = time.monotonic() + timeout
            output = ""
            while vm.poll() is None and time.monotonic() < end:
                time.sleep(0.1)
                if not log.is_file():
                    continue
                output = log.read_text(errors="replace")
                if "READER-FAIL" in output or "Kernel panic" in output:
                    break
                if actions and actions[0][0] in output:
                    _, command = actions.pop(0)
                    vm.stdin.write((command + "\n").encode())
                    vm.stdin.flush()
                if not actions and "READER-PASS" in output:
                    print("\n".join(line for line in output.splitlines() if line.startswith("READER-")))
                    return
            raise RuntimeError("Reader replay failed\n" + output[-1800:])
        finally:
            if vm.poll() is None:
                vm.terminate()
                try:
                    vm.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    vm.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--scenario", choices=SCENARIOS, default="basic",
                        help="add a battery snapshot comparison for GB, GBC or 32 MiB GBA")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sq-reader-") as tmp:
        fixture(args.image.resolve(), Path(tmp), args.scenario)
        run(Path(tmp), 420 if args.scenario == "max-gba" else 90)
