#!/usr/bin/env python3
"""Boot the release storage hooks twice under ARM Linux on a private SD file."""

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts/device"))
from read_sq_reports import Reports
from smoke_arm import image, require, unpack
from check_motion import check_motion_runs, check_motion_saves
import sq_motion

CARD_SIZE = 2 * 1024**3


def guest(root, modules, output, pad, switch_cores=False, history=False, motion=(),
          pace_motion=False):
    fixtures = root / "sq-test"
    fixtures.mkdir()
    (fixtures / "fixture").touch(exist_ok=False)
    if switch_cores:
        (fixtures / "switch-cores").touch(exist_ok=False)
    if history:
        (fixtures / "history").touch(exist_ok=False)
    if motion:
        # The additional games exist only in this guest's initramfs. Keep
        # both the original image and the FAT32 comparison files unchanged.
        lines = []
        for _, core, _, name, data in motion:
            require((root / f"usr/lib/libretro/{core}_libretro.so").is_file(),
                    f"SQ Motion requires {core}")
            (fixtures / name).write_bytes(data)
            lines.append(f"{core} {name}\n")
        (fixtures / "motion").write_bytes("".join(lines).encode("ascii"))
        if pace_motion:
            (fixtures / "pace-motion").touch(exist_ok=False)
    shutil.copyfile(HERE / "arm/sd_init.sh", fixtures / "init")
    (fixtures / "init").chmod(0o755)
    for path in (
        "drivers/mmc/host/sdhci-pci.ko",
        "fs/nls/nls_iso8859-1.ko",
        "fs/nls/nls_utf8.ko",
    ):
        shutil.copyfile(modules / path, fixtures / Path(path).name)
    if pad:
        shutil.copyfile(pad, fixtures / "pad")
        (fixtures / "pad").chmod(0o755)
        (fixtures / "hid").mkdir()
        for ko in ("hid.ko", "hid-generic.ko", "uhid.ko"):
            shutil.copyfile(modules / "drivers/hid" / ko, fixtures / "hid" / ko)
    members = subprocess.check_output(["find", ".", "-print0"], cwd=root)
    with output.open("xb") as archive:
        subprocess.run(
            ["cpio", "-o", "--quiet", "--null", "-H", "newc", "--owner=0:0"],
            input=members,
            stdout=archive,
            cwd=root,
            check=True,
        )


def boot(kernel, initrd, card):
    require(
        card.is_file() and not card.is_symlink() and "," not in str(card),
        "invalid fixture",
    )
    command = [
        "qemu-system-arm",
        "-M",
        "virt,highmem=off",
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
        "-rtc",
        "base=1970-01-01T00:00:00",
        "-nodefaults",
        "-no-reboot",
        "-display",
        "none",
        "-monitor",
        "none",
        "-serial",
        "stdio",
        "-kernel",
        kernel,
        "-initrd",
        initrd,
        "-append",
        "console=ttyAMA0 rdinit=/sq-test/init panic=1 quiet",
        "-drive",
        f"file={card},format=raw,if=none,id=sq",
        "-device",
        "sdhci-pci",
        "-device",
        "sd-card,drive=sq",
    ]
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=160,
            check=False,  # Print guest diagnostics before raising via check_returncode.
        )
    except subprocess.TimeoutExpired as error:
        print((error.stdout or b"")[-2000:].decode(errors="replace"), flush=True)
        raise
    lines = [s for s in result.stdout.splitlines() if "SQ " in s or "ROMS" in s]
    if "SQ SD complete" not in result.stdout:
        print(result.stdout[-1600:], flush=True)
    print("\n".join(lines)[-1800:], flush=True)
    result.check_returncode()
    require("SQ SD complete" in result.stdout, "guest did not finish")
    return result.stdout


def hash_area(card, start, length):
    digest = hashlib.sha256()
    with card.open("rb") as src:
        src.seek(start)
        for data in image.chunks(src, length):
            digest.update(data)
    return digest.digest()


def prepare_installed_card(card, user, untitled=False):
    """Model the PC installer layout and test files on a private sparse disk."""
    head, tail, parts = image.layout(CARD_SIZE)
    roms = parts[-1]
    require(
        card.is_file() and not card.is_symlink() and card.stat().st_size == CARD_SIZE,
        "invalid installer fixture",
    )
    with card.open("r+b") as dst:
        dst.write(head)
        dst.seek(image.SIZE - len(tail))
        dst.write(bytes(len(tail)))
        dst.seek(CARD_SIZE - len(tail))
        dst.write(tail)
    volume = f"{card}@@{roms['offset']}"
    # Use a separate FAT implementation. Explicitly bound the volume before
    # the physical backup GPT. Neither the PC nor the guest mounts a host disk.
    subprocess.run(
        [
            "mformat",
            "-i",
            volume,
            "-F",
            "-v",
            "ROMS",
            "-c",
            "8",
            "-H",
            str(roms["offset"] // 512),
            "-T",
            str(roms["size"] // 512),
            "::",
        ],
        check=True,
    )
    folders = (
        "Game Boy",
        "Game Boy Color",
        "Game Boy Advance",
        "Nintendo Entertainment System",
        "Super Nintendo Entertainment System",
    )
    for directory in ["::/Roms", *(f"::/Roms/Nintendo - {name}" for name in folders)]:
        subprocess.run(["mmd", "-i", volume, directory], check=True)
    for name, folder in (
        ("SQ Hardware Check.sqtest", "::/Roms/"),
        ("SQ Path.gba", "::/Roms/Nintendo - Game Boy Advance/"),
    ):
        subprocess.run(["mcopy", "-i", volume, user / "rom" / name, folder], check=True)
    if untitled:
        # Reproduce the extension-only long filename seen on the SQ 04
        # reader, using only the project's original diagnostic cartridge.
        subprocess.run(
            ["mcopy", "-i", volume, user / "rom/SQ Path.gba", "::/.gba"], check=True
        )
    return hash_area(card, roms["offset"], roms["size"])


def exercise(
    path,
    kernel,
    modules,
    base,
    pad=None,
    occupied_tail=False,
    relocated=False,
    installed=False,
    switch_cores=False,
    untitled=False,
    history=False,
    motion=False,
    pace_motion=False,
):
    require(not untitled or installed, "--untitled requires --installed")
    require(not motion or (pad and not switch_cores),
            "--motion requires --pad without --switch-cores")
    require(not pace_motion or motion, "--pace-motion requires --motion")
    require(not history or switch_cores, "--history requires --switch-cores")
    require(
        not switch_cores or (installed and pad),
        "--switch-cores requires --installed and --pad",
    )
    print("Verified", image.verify(path), flush=True)
    root, user = unpack(path, base)
    clock = root / "usr/bin/sq-clock"
    last_exit = 0
    universal = (root / "usr/bin/sq-provision").is_file()
    require(universal == (user / ".sq-new").is_file(), "inconsistent opt-in")
    require(
        not occupied_tail or universal, "the refusal test needs the Universal edition"
    )
    require(
        not relocated or (universal and not occupied_tail),
        "the relocated-header test needs an unused Universal fixture",
    )
    require(
        not installed
        or (
            not occupied_tail
            and not relocated
            and (user / "rom/SQ Path.gba").is_file()
            and (user / "rom/SQ Hardware Check.sqtest").is_file()
        ),
        "the installed layout requires a separate fixture with the two test files",
    )
    expanded = installed or (universal and not occupied_tail)
    archive = base / "test.cpio"
    cases = list(sq_motion.programs()) if motion else []
    guest(root, modules, archive, pad, switch_cores, history, cases, pace_motion)
    card = base / "card.img"
    with path.open("rb") as src, card.open("xb") as dst:
        shutil.copyfileobj(src, dst)
        dst.truncate(CARD_SIZE)
        if occupied_tail:
            dst.seek(CARD_SIZE - 512)
            dst.write(b"keep existing tail".ljust(512, b"\0"))
        if relocated:
            # Simulate the exact header-only relocation recorded on the SQ.
            head, tail, _ = image.layout(CARD_SIZE, relocated_compact=True)
            dst.seek(0)
            dst.write(head)
            dst.seek(CARD_SIZE - len(tail))
            dst.write(tail)
    if installed:
        installed_hash = prepare_installed_card(card, user, untitled)
    first, last, parts = image.layout(CARD_SIZE if expanded else image.SIZE)
    last_offset = (CARD_SIZE if expanded else image.SIZE) - len(last)
    original_tail = hash_area(card, CARD_SIZE - len(last), len(last))
    original_p6 = hash_area(
        card, image.offset("ROMS"), image.SIZE - image.offset("ROMS")
    )
    start = len(first)
    preserved = hash_area(card, start, image.offset("userdata") - start)
    for n in (1, 2):
        log = boot(kernel, archive, card)
        splash = root / "etc/init.d/S12splash"
        if splash.exists() and "splash.time" in splash.read_text():
            require("SQ splash handoff passed" in log, "missing timed splash test")
        if "release_userdata()" in (root / "etc/retron-storage.sh").read_text():
            require("SQ SD clean Quit and restart passed" in log, "missing Quit test")
            with card.open("rb") as src:
                src.seek(image.offset("userdata") + 1024 + 58)
                require(src.read(2) == b"\x01\x00", "userdata was not cleanly unmounted")
        if switch_cores and n == 1:
            require("SQ menu core switch passed" in log, "core switch was not tested")
            if history:
                require("SQ History close passed" in log, "History close was not tested")
        if pad:
            require("SQ Path saved 1" in log, "game and input check failed")
            require(
                ("SQ menu toggle passed" if n == 1 else "SQ check marker persisted")
                in log,
                "menu or controller marker check failed",
            )
        require(f"SQ SD reports: {n}" in log, "boot record missing")
        require(
            ("SQ SD mounted read-only" if expanded else "SQ SD local only") in log,
            "unexpected ROMS state",
        )
        with card.open("rb") as src:
            require(src.read(len(first)) == first, "unexpected primary GPT")
            src.seek(last_offset)
            require(src.read(len(last)) == last, "unexpected backup GPT")
            reader = Reports(src)
            reports = reader.collect()
            if cases:
                check_motion_saves(dict(reader.library()), cases, n)
                check_motion_runs(log, cases, n, pace_motion)
                print(f"Boot {n} verified all four SQ Motion saves at position 14.")
            if expanded and not installed:
                print(reader.verify_expansion(CARD_SIZE))
            if installed:
                require(".sq-attempt" not in reader.directory(2), "unexpected setup")
                require(
                    hash_area(card, parts[-1]["offset"], parts[-1]["size"])
                    == installed_hash,
                    "preformatted ROMS changed during boot",
                )
                print(f"Boot {n} preserved all installed ROMS bytes and skipped setup.")
            if expanded:
                require("SQ archive verified" in log, "FAT archive missing")
                games = [(p, b) for p, b in reader.library() if p[0] == "rom"]
                original_game = (user / "rom/SQ Path.gba").read_bytes()
                expected_names = {"SQ Path"}
                if untitled:
                    require("SQ untitled backup verified" in log, "missing .gba exercise")
                    expected_names.add("Game")
                short = hashlib.sha256(original_game).hexdigest()[:12]
                require(
                    len(games) == len(expected_names)
                    and {p[-1] for p, _ in games}
                    == {f"{name} [{short}].gba" for name in expected_names}
                    and all(data == original_game for _, data in games),
                    "archive readback differs from content",
                )
            if (root / "usr/bin/sq-boot-copy").is_file():
                with path.open("rb") as original_image:
                    original_image.seek(image.offset("boot"))
                    require(
                        reader.boot_copy()
                        == original_image.read(image.capacity("boot")),
                        "saved kernel differs from input",
                    )
                require(
                    ("Saved SQBOOT.IMG" if n == 1 else "Existing SQBOOT.IMG") in log,
                    "kernel archive was not created exactly once",
                )
            require(len(reports) == 4 * n, "lost a boot report")
            if clock.is_file():
                current = {phase: data for number, phase, data in reports if number == n}
                startup = current["START"]
                boot_epoch = re.search(rb"^clock_boot_unix=([0-9]+)$", startup, re.M)
                require(boot_epoch and int(boot_epoch[1]) < 31536000,
                        "virtual clock did not start in 1970")
                require(b"\nclock_source=build\n" in startup, "clock fallback failed")
                first_stamp = int(re.search(rb"^clock_now_unix=([0-9]+)$", startup, re.M)[1])
                if n == 1:
                    require(first_stamp >= int((root / "etc/sq-build").stat().st_mtime)
                            and b"clock_resumed_from=" not in startup, "invalid initial time")
                else:
                    resume = re.search(rb"^clock_resumed_from=([0-9]+)$", startup, re.M)
                    require(resume and first_stamp > int(resume[1]) >= last_exit,
                            "clock did not advance from the previous shutdown")
                last_exit = int(re.search(rb"^clock_now_unix=([0-9]+)$", current["EXIT"], re.M)[1])
                require(last_exit >= first_stamp, "clock went backwards before Quit")
                print(f"Boot {n} recovered from the epoch. START {first_stamp}, EXIT {last_exit}.")
            for number, phase, data in reports:
                require(
                    b"[Storage]" in data and b"mmcblk0p5" in data,
                    "missing device evidence",
                )
                if phase != "START" and expanded:
                    require(
                        b"ROMS: verified read-only FAT" in data, "missing mount result"
                    )
        require(
            hash_area(card, start, image.offset("userdata") - start) == preserved,
            "boot or root partition changed",
        )
        current = hash_area(
            card, image.offset("ROMS"), image.SIZE - image.offset("ROMS")
        )
        if not expanded:
            require(original_p6 == current, "compact partition overwritten")
            require(
                original_tail == hash_area(card, CARD_SIZE - len(last), len(last)),
                "physical tail overwritten",
            )
        if occupied_tail:
            require("nonblank area" in log, "expected explicit nonblank refusal")
            require(
                ("Earlier first-boot result" in log) == (n == 2),
                "unexpected setup retry",
            )
        if n == 1:
            original = current
        else:
            require(current == original, "ROMS metadata changed on second boot")
    print(
        "Two SD boots, eight verified reports, unchanged loader, firmware and root filesystem."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument(
        "--modules", type=Path, required=True, help="matching kernel module tree"
    )
    parser.add_argument(
        "--pad", type=Path, help="trusted static ARM build of tests/arm/sd_pad.c"
    )
    initial = parser.add_mutually_exclusive_group()
    initial.add_argument(
        "--occupied-tail",
        action="store_true",
        help="require refusal to touch a nonblank physical tail",
    )
    initial.add_argument(
        "--relocated",
        action="store_true",
        help="place the compact backup GPT at both the old and physical card ends",
    )
    initial.add_argument(
        "--installed",
        action="store_true",
        help="preformat FAT32 with mtools and verify both boots skip expansion",
    )
    parser.add_argument(
        "--switch-cores",
        action="store_true",
        help="play SQ Check, mGBA and gpSP via the menu on boot one (requires --installed and --pad)",
    )
    parser.add_argument(
        "--untitled",
        action="store_true",
        help="check .gba selection and backup with the packed ARM scripts (requires --installed)",
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="relaunch gpSP from History and close with the first D-pad inputs (requires --switch-cores)",
    )
    parser.add_argument(
        "--motion", action="store_true",
        help="cycle Right+A on four SQ Motion tests and restore them on boot two (requires --pad)",
    )
    parser.add_argument(
        "--pace-motion", action="store_true",
        help="limit only the virtual Motion games to core speed (requires --motion)",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sq-sd-") as folder:
        exercise(
            args.image.absolute(),
            args.kernel.absolute(),
            args.modules.absolute(),
            Path(folder),
            args.pad,
            args.occupied_tail,
            args.relocated,
            args.installed,
            args.switch_cores,
            args.untitled,
            args.history,
            args.motion,
            args.pace_motion,
        )
