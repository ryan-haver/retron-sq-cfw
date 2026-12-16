"""Run ARM RetroArch with the SQ pad or a Joypad SInput fixture inside QEMU."""

import argparse
import hashlib
import os
import re
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from input_carts import make_cartridge, verify_cartridge
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from smoke_arm import image, require, unpack


def sinput_descriptor(path):
    """Read only the known SInput descriptor from the UF2. Never execute firmware."""
    firmware = path.read_bytes()
    require(0 < len(firmware) <= 8 * 1024 * 1024 and len(firmware) % 512 == 0,
            "unexpected UF2 length")
    flash = bytearray()
    for pos in range(0, len(firmware), 512):
        magic, tag, flags, addr, size = struct.unpack_from("<5I", firmware, pos)
        require((magic, tag) == (0x0A324655, 0x9E5D5157) and 0 < size <= 476
                and firmware[pos+508:pos+512] == b"0o\xb1\n", "invalid UF2 block")
        if not flags & 1 and 0x10000000 <= addr < 0x11000000:
            flash.extend(firmware[pos + 32:pos + 32 + size])
    require(all(s in flash for s in (b"Joypad\0", b"Joypad (SInput)\0",
                                      bytes.fromhex("8a 2e c6 10"))),
            "missing SInput USB identification")
    for match in re.finditer(bytes.fromhex("05 01 09 05 a1 01 85 02"), flash):
        desc = flash[match.start():match.start() + 179]
        if hashlib.sha256(desc).hexdigest() == (
            "1694dad134f3aaf52a47368a22481e9141c84ca586b17753ffae16895d5db4d7"
        ):
            return desc
    raise ValueError("no known Joypad 2.4.0 SInput report descriptor in UF2")


def prepare(root, user, modules, joypad=None, receivers=1, cartridge=None):
    guest = root / "test"
    guest.mkdir()
    (root / "guest-sq-fixture").touch(exist_ok=False)
    require(not (root / "userdata").is_symlink(), "unexpected userdata link")
    shutil.copytree(user / "retroarch", root / "userdata/retroarch", symlinks=True)
    for name in ("hid.ko", "hid-generic.ko", "uhid.ko"):
        shutil.copyfile(modules / name, guest / name)
    shutil.copyfile(HERE / "arm/init.sh", guest / "init")
    (guest / "init").chmod(0o755)
    # Keep the release's input drivers, device profiles and remapping policy.
    text = (user / "retroarch/retroarch.cfg").read_text()
    for key, value in {
        "video_driver": "null",
        "audio_driver": "null",
        "video_vsync": "false",
        "video_threaded": "false",
        "video_fullscreen": "false",
        "audio_enable": "false",
        "log_verbosity": "true",
    }.items():
        text = re.sub(rf"^{key}\s*=.*$", "", text, flags=re.MULTILINE)
        text += f'\n{key} = "{value}"\n'
    cc = ["arm-linux-gnueabihf-gcc", "-Wall", "-Werror", "-O2", f"-DRECEIVERS={receivers}"]
    if cartridge:
        emulator = "fceumm" if cartridge == "nes" else "snes9x2005"
        require((root / "usr/lib/libretro" / (emulator + "_libretro.so")).is_file(),
                "Missing emulator " + emulator)
        make_cartridge(guest, cartridge)
        cc.append("-DTEST_CARTRIDGE")
        if cartridge == "snes":
            cc.append("-DTEST_SNES")
        text += '\nfastforward_ratio = "1.0"\nsort_savefiles_enable = "false"\n'
    (guest / "ra.cfg").write_text(text)
    if joypad is not None:
        descriptor = sinput_descriptor(joypad)
        (guest / "sinput.h").write_text(
            "static const unsigned char sinput_descriptor[] = {"
            + ",".join(map(str, descriptor)) + "};\n"
        )
        cc.extend(["-DTEST_SINPUT", "-I", guest])
    subprocess.run(
        cc
        + [
            "-static",
            HERE / "arm/joystick.c",
            "-o",
            guest / "joystick",
        ],
        check=True,
    )
    subprocess.run(
        cc + ["-fPIC", "-shared", HERE / "arm/core.c", "-o", guest / "core.so"],
        check=True,
    )


def run(args, base):
    path = args.image.absolute()
    print("Verified", image.verify(path))
    root, user = unpack(path, base)
    prepare(root, user, args.modules, args.joypad_uf2, args.receivers, args.cartridge)
    archive = base / "guest.cpio"
    names = subprocess.check_output(["find", ".", "-print0"], cwd=root)
    with archive.open("xb") as output:
        subprocess.run(
            ["cpio", "-o", "--quiet", "--null", "-H", "newc", "--owner=0:0"],
            input=names,
            stdout=output,
            cwd=root,
            check=True,
        )
    # Only serial output. No disk, network, USB passthrough or host input.
    qemu = [
        "qemu-system-arm",
        "-M",
        "virt",
        "-cpu",
        "cortex-a15",
        "-accel",
        "tcg",
        "-m",
        "512M",
        "-smp",
        "2",
        "-nic",
        "none",
        "-nodefaults",
        "-no-reboot",
        "-display",
        "none",
        "-monitor",
        "none",
        "-serial",
        "stdio",
        "-kernel",
        args.kernel,
        "-initrd",
        archive,
        "-append",
        "console=ttyAMA0 rdinit=/test/init panic=1 quiet",
    ]
    result = subprocess.run(
        qemu,
        check=False,  # Print the bounded guest log before surfacing a failed process.
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        # Some 1.7.4 builds need extra time to auto-configure identical pads in TCG.
        timeout=420 if args.receivers > 1 else 180,
        text=True,
        errors="replace",
    )
    print(result.stdout[-3200:])
    result.check_returncode()
    lines = result.stdout.splitlines()
    require(lines.count("ID_INPUT_JOYSTICK=1") == args.receivers,
            "guest did not classify the expected number of joysticks")
    # 1.7.4 logs the path. 1.16 logs the display name and port instead.
    filename, name, count = ("Joypad_SInput.cfg", "Joypad SInput", 17) if args.joypad_uf2 else (
        "Hyperkin_SQ.cfg", "Hyperkin     SQ Game Pad", 13
    )
    profile_path = f"/userdata/retroarch/autoconfig/{filename}"
    profile = (root / profile_path.lstrip("/")).read_text()
    require(
        f'input_device_display_name = "{name}"' in profile.splitlines(),
        f"unexpected profile display name for {filename}",
    )
    if args.cartridge:
        # The frontend can coalesce identical on-screen status messages during
        # a fast core start. Verify each udev device and the two actual serial
        # port logs. Report separately how many profile messages were visible.
        require("SQ core exit 0" in lines and "SQ guest finished" in lines,
                "guest did not finish")
        require(all(any(f"[udev]: Pad #{n} (" in line for line in lines)
                    for n in range(2)), "missing udev pad")
        ports = [p for p in (1, 2)
                 if f"[INFO] [Autoconf]: {name} configured in port {p}." in lines]
        print("Explicit SInput profile announcements on ports", ports)
        require(ports, "no SInput profile announcement")
        if args.cartridge == "snes":
            require(any("checksum ok" in line and "Corrupt" not in line for line in lines),
                    "SNES image header or checksum invalid")
        verify_cartridge(lines, args.cartridge)
        return
    require(
        lines.count(f"[INFO] [autoconf]: selected configuration: {profile_path}") >= args.receivers
        or all(f"[INFO] [Autoconf]: {name} configured in port {p}." in lines
               for p in range(1, args.receivers + 1)),
        f"RetroArch did not auto-select {filename}",
    )
    if args.receivers > 1:
        require("SQ RESULT simultaneous distinct inputs on 4 ports" in lines,
                "no simultaneous independent input")
        count *= args.receivers
    for expected in (
        "SQ core exit 0",
        f"SQ RESULT {count} presses {count} releases 0 errors",
        "SQ guest finished",
    ):
        require(expected in lines, f"missing guest confirmation {expected!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--joypad-uf2", type=Path, help="test Joypad OS 2.4.0 SInput")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--receivers", type=int, default=1, choices=(1, 4),
                      help="exercise independent SInput devices in the guest")
    mode.add_argument("--cartridge", choices=("nes", "snes"),
                      help="read both controller ports in the SQ 02 game core")
    parser.add_argument(
        "--kernel", type=Path, required=True, help="ARMv7 generic virt kernel"
    )
    parser.add_argument(
        "--modules",
        type=Path,
        required=True,
        help="matching kernel/drivers/hid directory",
    )
    args = parser.parse_args()
    if args.cartridge:
        args.receivers = 2
    if args.receivers > 1 and args.joypad_uf2 is None:
        parser.error("multiple receivers require --joypad-uf2")
    require(os.getuid() != 0, "use an ordinary Linux user")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory(prefix="sq-input-") as work:
        run(args, Path(work))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"SQ input test failed. {exc}")
