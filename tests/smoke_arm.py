#!/usr/bin/env python3
"""Exercise a trusted local release under qemu-arm, without mounting it.

No target video, audio, input, cartridge, or other physical devices are used.
The tiny test programs below have no game assets or proprietary boot code.
"""

import argparse
import os
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "scripts/build"))
from check_motion import check_frame, check_motion
import release_image as image
import sq_patterns
from release_image import require


def test_programs(folder):
    # Jump over the header, enable MBC1 RAM, write 0x42 to A000, then idle.
    gb = bytearray(32768)
    gb[0x100:0x104] = bytes.fromhex("00 c3 50 01")
    gb[0x134:0x13C] = b"TESTLOOP"
    gb[0x147] = 3
    gb[0x149] = 2
    gb[0x150:0x15C] = bytes.fromhex("3e 0a ea 00 00 3e 42 ea 00 a0 18 fe")
    gb[0x14D] = (-sum(gb[0x134:0x14D]) - 25) & 255
    gb[0x14E:0x150] = (sum(gb) & 65535).to_bytes(2, "big")
    game = folder / "marker.gb"
    game.write_bytes(gb)
    yield "vbam", game

    # Two different ARM programs with the same basename. An override
    # that discards the loader's save path would conflate these two saves.
    for index, core in enumerate(("mgba", "gpsp")):
        gba = bytearray(256 * 1024)
        # Branch past the header. Write 0x42 to 0x0e000000, then loop.
        gba[:4] = bytes.fromhex("2e 00 00 ea")
        gba[4] = 0x24
        gba[0xA0:0xA8] = b"TESTLOOP"
        gba[0xB2] = 0x96
        gba[0xBC] = index
        gba[0xBD] = (-sum(gba[0xA0:0xBD]) - 0x19) & 255
        gba[0xC0:0xD0] = bytes.fromhex("0e 04 a0 e3 42 10 a0 e3 00 10 c0 e5 fe ff ff ea")
        gba[0x100:0x109] = b"SRAM_V113"
        game = folder / core / "marker.gba"
        game.parent.mkdir()
        game.write_bytes(gba)
        yield core, game

    # Change the header and checksum so Gambatte uses its own save directory.
    gb[0x134] = ord("G")
    gb[0x14D] = (-sum(gb[0x134:0x14D]) - 25) & 255
    gb[0x14E:0x150] = b"\0\0"
    gb[0x14E:0x150] = (sum(gb) & 65535).to_bytes(2, "big")
    game = folder / "gambatte.gb"
    game.write_bytes(gb)
    yield "gambatte", game

    # Battery-backed NROM. Store 0x42 at $6000 and idle.
    nes = bytearray(16 + 16384 + 8192)
    nes[:9] = b"NES\x1a\x01\x01\x02\x00\x01"
    nes[16:26] = bytes.fromhex("78 d8 a9 42 8d 00 60 4c 07 80")
    nes[16 + 16384 - 6 : 16 + 16384] = b"\x00\x80" * 3
    game = folder / "nrom.nes"
    game.write_bytes(nes)
    yield "fceumm", game

    # 32 KiB LoROM, 8 KiB battery RAM. Store 0x42 at $70:0000.
    snes = bytearray(32768)
    snes[:10] = bytes.fromhex("78 d8 a9 42 8f 00 00 70 80 fe")
    snes[0x7FC0:0x7FD5] = b"SAVE TEST".ljust(21)
    snes[0x7FD5:0x7FE0] = bytes.fromhex("20 02 05 03 01 01 00 ff ff 00 00")
    snes[0x7FFA:0x8000] = b"\x00\x80" * 3
    checksum = sum(snes) & 65535
    snes[0x7FDC:0x7FDE] = (checksum ^ 65535).to_bytes(2, "little")
    snes[0x7FDE:0x7FE0] = checksum.to_bytes(2, "little")
    game = folder / "lorom.sfc"
    game.write_bytes(snes)
    yield "snes9x2005", game


def unpack(path, base):
    root = base / "root"
    user = base / "userdata"
    data = base / "userdata.ext2"
    subprocess.run(
        [
            "fakeroot",
            "--",
            "unsquashfs",
            "-no-progress",
            "-processors",
            "2",
            "-offset",
            str(image.offset("rootfs")),
            "-d",
            root,
            path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    with path.open("rb") as src, data.open("xb") as dst:
        src.seek(image.offset("userdata"))
        for block in image.chunks(src, image.capacity("userdata")):
            dst.write(block)
    # Check the actual on-disk partition, including the unused tail, before
    # copying its contents into the headless runtime fixture.
    subprocess.run(["e2fsck", "-fn", data], check=True, stdout=subprocess.DEVNULL)
    user.mkdir()
    result = subprocess.run(
        ["fakeroot", "--", "debugfs", "-R", f'rdump / "{user}"', data],
        check=True,
        capture_output=True,
        text=True,
    )
    errors = [
        line
        for line in (result.stderr + result.stdout).splitlines()
        if line and not line.startswith("debugfs ")
    ]
    require(not errors, f"debugfs extraction failed: {errors[:2]}")
    return root, user


def headless_config(root, user):
    path = user / "retroarch/retroarch.cfg"
    text = path.read_text().replace("/userdata", str(user))
    text = text.replace("/usr/lib/libretro", str(root / "usr/lib/libretro"))
    drivers = dict.fromkeys(
        ("video_driver", "audio_driver", "input_driver", "input_joypad_driver"), "null"
    )
    for key in (
        "audio_enable",
        "video_fullscreen",
        "video_threaded",
        "video_vsync",
        "input_autodetect_enable",
    ):
        drivers[key] = "false"
    for key, value in drivers.items():
        text = re.sub("^" + key + " = .*$", "", text, flags=re.MULTILINE) + f'\n{key} = "{value}"\n'
    path.write_text(text)
    return path


def exercise_stop(base, root, user, qemu, launcher, config, game, newer, env):
    """Run the real service logic around a bounded, headless emulator process."""
    run = base / "service"
    wrapper = base / "headless"
    wrapper.write_text(
        '#!/bin/sh\nexec "$QEMU" -cpu cortex-a7 -L "$ROOT" '
        '"$ROOT/usr/bin/retroarch" --max-frames="$FRAMES" "$@"\n'
    )
    wrapper.chmod(0o755)
    # Replace only the filesystem and hardware hooks. Use real Linux process
    # birth times, signals, locking, wait, output pipe and completion markers.
    harness = base / "service.sh"
    harness.write_text(
        launcher[launcher.index("process_birth()") :]
        + """
PROC=/proc
CORES="$ROOT/usr/lib/libretro"
AUDIO=/bin/true
resume_userdata() { return 0; }
release_userdata() { return 1; }
prepare_userdata() { return 0; }
roms_ready() { return 1; }
sync() { :; }
if [ "$1" = status ]; then game_alive; else service_action "$@"; fi
"""
    )
    environment = dict(
        env,
        USERDATA=str(user),
        RUN=str(run),
        EMU=str(wrapper),
        QEMU=str(qemu),
        ROOT=str(root),
        CFG=str(config),
        FRAMES="6000" if newer else "2400",
    )
    save = user / "saves" / image.digest(game) / (game.stem + ".srm")
    # Disable periodic saves so a successful result proves the exit path.
    config.write_text(
        re.sub(
            r"^autosave_interval = .*$",
            'autosave_interval = "0"',
            config.read_text(),
            flags=re.MULTILINE,
        )
    )
    save.unlink()

    def service(*args):
        return subprocess.run(
            ["sh", harness, *args],
            env=environment,
            cwd=base,
            text=True,
            capture_output=True,
            timeout=16,
            check=False,
        )

    started = service("start", "vbam", game)
    require(started.returncode == 0, f"headless service startup failed: {started.stderr}")
    try:
        # Allow video initialization and execution of the marker program.
        # head -c may not flush the final partial buffer until EOF. A quiet
        # frontend can finish every frame before the history line is visible.
        # Bound the wait independently and still insist on a live process and
        # the program's battery write after the stop.
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            if (run / "exited").exists() or b"content_history.lpl" in (
                run / "retroarch.log"
            ).read_bytes():
                break
            time.sleep(0.025)
        time.sleep(0.2)
        require(service("status").returncode == 0,
                "emulator exited before the stop check: " +
                (run / "retroarch.log").read_text(errors="replace")[-512:])
        stopped = service("stop")
    finally:
        deadline = time.monotonic() + 20
        while not (run / "exited").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    require((run / "exited").read_text().strip() == "0", "abnormal headless service exit")
    if newer:
        require(stopped.returncode == 0 and (run / "stop.request").exists(), "no clean stop")
    else:
        require(
            stopped.returncode == 1
            and "Safe exit unavailable" in stopped.stderr
            and not (run / "stop.request").exists(),
            "stock null driver must never receive an unhandled stop signal",
        )
        require(service("stop").returncode == 0, "normal exit was not acknowledged")
    require(save.read_bytes()[0] == 0x42, "service exit did not save the test program's write")
    print(
        "Service exit preserved battery RAM.", "TERM handled." if newer else "Unsafe TERM refused."
    )


def check_splash(root, base, qemu):
    logo = root / "etc/sq-unleashed.png"
    hook = root / "etc/init.d/S12splash"
    if not (logo.exists() or hook.exists()):
        build = root / "etc/sq-build"
        if build.exists():
            version = re.match(r"SQ \w+ (\d+) ", build.read_text())
            require(version and int(version[1]) < 4, "SQ 04 and later must include the boot logo")
        return  # Earlier release without a splash
    for file in logo, hook:
        source = REPO / "cfw/overlay" / file.relative_to(root)
        if file == hook and image.digest(file) == "2d76dbcbe53d5e32101b413ec0eb662db725223c907d91f7e6c3708441f9bd0c":
            # Preserve offline retests of the two pre-timing logo candidates.
            version = (root / "etc/sq-build").read_text()
            require(re.match(r"SQ \w+ 0[34] ", version), "obsolete splash in a newer release")
            continue
        require(image.digest(file) == image.digest(source), f"splash differs from checkout: {file}")
    compiler = shutil.which("arm-linux-gnueabihf-gcc")
    if not compiler:
        print("Skipping framebuffer rendering, no ARM cross compiler.")
        return
    fixture = base / "fb.so"
    subprocess.run([
        compiler, "-std=c11", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared",
        REPO / "tests/arm/sq_framebuffer.c", "-o", fixture,
    ], check=True)
    # Hash the full XRGB8888 scanout, including letterboxing on the smaller mode.
    for width, height, expected in (
        (1280, 720, "24b63ba24344b8fdde2c916a15c2dce2d1e6b0610948b0da17b5295c60c80c68"),
        (720, 576, "c53e4597150c85697e9653565fe5bfa81adf900475ffa58b0d3b9947fde61fe7"),
    ):
        frame = base / f"frame-{width}"
        with frame.open("xb") as output:
            output.truncate(width * height * 4)
        result = subprocess.run([
            qemu, "-cpu", "cortex-a7", "-L", root, "-E", f"FRAMEBUFFER={frame}",
            "-E", f"LD_PRELOAD={fixture}", root / "usr/bin/fbv",
            "-c", "-u", "-i", "-f", "-s", "1", logo,
        ], stdin=subprocess.DEVNULL, capture_output=True, timeout=8, check=True)
        require(not result.stderr and not result.stdout, f"fbv diagnostic: {result.stderr[:256]}")
        require(image.digest(frame) == expected, f"unexpected {width}x{height} splash pixels")
        print(f"Verified SQ Unleashed on a simulated {width}x{height} framebuffer.")


def check_panels(root, base, qemu, arm, args, user, motion=False):
    # The frontend exercises save routing. A minimal host also checks every
    # pixel returned by the same ARM cores, including the second-boot badge.
    lib = root / "usr/lib/libretro"
    hosts = {}
    for label, core, tag, name, data in sq_patterns.patterns():
        if not (lib / f"{core}_libretro.so").is_file():
            continue
        program = user / "rom" / name
        program.write_bytes(data)
        battery = user / "saves" / (program.stem + ".srm")
        require(not battery.exists(), "unexpected existing panel save")
        host = base / ("panel-" + core)
        if not host.exists():
            # Gambatte normally resolves C++ runtime symbols from RetroArch.
            subprocess.run([
                "arm-linux-gnueabihf-gcc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                REPO / "tests/arm/sq_panel.c", "-L" + str(lib),
                "-Wl,-rpath-link," + str(root / "usr/lib"), "-Wl,-rpath,/usr/lib/libretro",
                f"-l:{core}_libretro.so", "-Wl,--no-as-needed", root / "usr/lib/libstdc++.so.6",
                "-lm", "-lpthread", root / "usr/lib/libz.so.1", "-o", host,
            ], check=True)
        hosts[core] = [qemu, "-cpu", "cortex-a7", "-L", root, host]
        previous = "-"
        for run in (1, 2):
            save = base / f"{label}-{run}.srm"
            frame = base / f"{label}-{run}.frame"
            subprocess.run([*hosts[core], program, previous, save, frame],
                           cwd=base, check=True, timeout=25)
            require(save.stat().st_size == 8192 and save.read_bytes()[:2] == bytes((tag, run)),
                    f"{name} failed test host save {run}")
            previous = save
            check_frame(frame, sq_patterns.panel(label, run == 2), name)
            arm("usr/bin/retroarch", *args[:-1], "--max-frames=24", "-L",
                lib / f"{core}_libretro.so", program)
            require(battery.is_file() and battery.stat().st_size == 8192
                    and battery.read_bytes()[:2] == bytes((tag, run)),
                    f"{name} failed RetroArch save {run}")
        print(label, core, "panel FIRST and SAVED frames and both frontend saves passed")
    if motion:
        check_motion(base, hosts)


def smoke(path, qemu, base, motion=False):
    print("Verified", image.verify(path))
    root, user = unpack(path, base)
    check_splash(root, base, qemu)
    env = {
        "HOME": str(user),
        "LC_ALL": "C",
        "TMPDIR": str(base),
        "PATH": "/usr/bin:/bin",
        "XDG_RUNTIME_DIR": str(base),
        "XDG_CONFIG_HOME": str(user),
    }

    def arm(program, *args, stdin=subprocess.DEVNULL):
        result = subprocess.run(
            [qemu, "-cpu", "cortex-a7", "-L", root, root / program, *args],
            env=env,
            cwd=base,
            stdin=stdin,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=25,
            check=False,
        )
        require(
            result.returncode == 0, f"{program} exited {result.returncode}: {result.stderr[-900:]}"
        )
        return result.stdout + result.stderr

    launcher = (REPO / "cfw/overlay/userdata/custom_check_dumper.sh").read_text()
    require(
        (root / "etc/check_dumper.sh").read_text() == launcher,
        "image launcher differs from checkout",
    )
    helper = launcher[launcher.index("write_game_config()") : launcher.index("launch()")]
    # Check the shell shipped on the console. Never run the boot hooks here.
    scripts = [
        root / "etc/init.d/rcS",
        root / "etc/init.d/rcK",
        *sorted((root / "etc/init.d").glob("S??*")),
        root / "etc/check_dumper.sh",
        root / "etc/retron-storage.sh",
        root / "etc/reset-btn.sh",
        root / "usr/bin/cartridge_mount.sh",
        root / "usr/bin/drm-hotplug.sh",
        *(s for s in sorted((root / "usr/bin").glob("sq-*")) if s.read_bytes().startswith(b"#!")),
    ]
    for script in scripts:
        require(script.is_file() and os.access(script, os.X_OK), f"missing executable: {script}")
        arm("bin/busybox", "sh", "-n", script)
    arm("bin/busybox", "sleep", "0.1")
    # SQ 04 showed ".gba" in RetroArch but the original glob skipped it.
    # Run just the file-selection loop with the packed ARM shell. Hardware
    # discovery, mount and archive stay outside this isolated fixture.
    probe = (root / "usr/bin/cartridge_mount.sh").read_text()
    if "Untitled cartridge entry." in probe:
        folder = base / "reader"
        folder.mkdir()
        (folder / ".gba").write_bytes(b"untitled selection fixture")
        (folder / ".unrelated.gba").write_bytes(b"must stay hidden")
        scan = probe[probe.index("\ngame=\n"):probe.index("\nbytes=$(stat")]
        script = ('CART=$1\nreject() { exit 1; }\n' + scan
                  + '\n[ "$game" = "$CART/.gba" ] && [ "$files" = 1 ]')
        arm("bin/busybox", "sh", "-c", script, "probe", folder)
        print("Verified extension-only cartridge selection with the shipped ARM shell.")
    pair = arm("bin/busybox", "sh", "-c", 'printf "%d:%d" "0xb3" "0x5"')
    require(pair == "179:5", "packaged shell could not convert the SD device numbers")
    storage = (root / "etc/retron-storage.sh").read_text()
    awk = storage.split('mode="$4" \'', 1)[1].split('\' "$MOUNTINFO"', 1)[0]
    table = base / "mountinfo"
    table.write_text(
        "11 0 0:1 / / ro - squashfs /dev/root ro\n"
        "22 11 179:5 / /userdata rw,nosuid,nodev,noexec - ext2 /dev/mmcblk0p5 rw\n"
    )
    mounted = arm(
        "bin/busybox",
        "awk",
        "-v",
        "dest=/userdata",
        "-v",
        "id=179:5",
        "-v",
        "fs=ext2",
        "-v",
        "mode=rw",
        awk,
        table,
    )
    require(mounted.strip() == "22", "packaged awk could not identify the userdata mount")
    with table.open("rb") as stream:
        arm("bin/busybox", "flock", "-n", "0", stdin=stream)
    with table.open("rb") as stream:
        value = arm("bin/busybox", "sha256sum", stdin=stream)
    require(value.split(" ", 1)[0] == image.digest(table), "wrong content hash from BusyBox")
    require(arm("bin/busybox", "head", "-c", "4", table) == "11 0", "missing byte-counted head")
    print(f"Checked ext2, {len(scripts)} boot scripts and ARM BusyBox applets.")
    for library in (root / "usr/lib/libretro").glob("*_libretro.so"):
        arm("lib/ld-linux-armhf.so.3", "--list", library)
    version = arm("usr/bin/retroarch", "--version").strip().replace("\n", " ")
    print(version[:180])
    base_config = headless_config(root, user)
    extra = base / "content.cfg"
    extra.write_text(f'rgui_browser_directory = "{user / "rom"}"\n')
    args = ("-v", "-c", base_config, "--appendconfig", extra, "--max-frames=4")
    arm("usr/bin/retroarch", *args, "--menu")
    print("Headless menu exited normally.")
    if (root / "usr/bin/sq-rescue").exists():
        require("1.7.4" in arm("usr/bin/sq-rescue", "--version"),
                "unexpected menu recovery version")
        arm("usr/bin/sq-rescue", *args, "--menu")
        print("Stock recovery frontend started and exited normally.")
    require(not (root / "usr/lib/libretro/core_info.cache").exists(), "core cache written to root")
    fixture = user / "rom/SQ Hardware Check.sqtest"
    check = root / "usr/lib/libretro/sqcheck_libretro.so"
    if motion or check.exists() or fixture.exists():
        require(check.is_file() and fixture.is_file(), "incomplete hardware check")
        arm("usr/bin/retroarch", *args, "-L", check, fixture)
        save = user / "saves/SQ Hardware Check.srm"
        require(save.is_file() and save.read_bytes() == b"SQC1" + bytes(28),
                "SQ Check did not initialize its save marker")
        save.write_bytes(b"SQC1\x05" + bytes(27))
        arm("usr/bin/retroarch", *args, "-L", check, fixture)
        require(save.read_bytes() == b"SQC1\x05" + bytes(27), "SQ Check lost its save marker")
        print("SQ Check initialized and restored its 32-byte save.")
        game = user / "rom/SQ Path.gba"
        require(game.stat().st_size == 4096, "missing GBA diagnostic")
        args_game = (*args[:-1], "--max-frames=20")
        save = user / "saves/SQ Path.srm"
        expected = 0
        # Use exactly one save path, like a player switching cores. Check
        # both the first load by each core and its own reload after a change.
        for name in ("mgba", "gpsp", "vbam", "mgba"):
            core = root / f"usr/lib/libretro/{name}_libretro.so"
            arm("usr/bin/retroarch", *args_game, "-L", core, game)
            require(save.is_file() and save.stat().st_size == 32768 and
                    save.read_bytes()[:6] == b"SQP\x01" + bytes((expected, 255 - expected)),
                    f"{name} did not preserve SQ Path score {expected}")
            data = bytearray(save.read_bytes())
            expected += 1
            data[4:6] = bytes((expected, 255 - expected))
            save.write_bytes(data)
            arm("usr/bin/retroarch", *args_game, "-L", core, game)
            require(save.read_bytes()[:6] == data[:6], f"{name} failed SQ Path reload")
            print(name, "played SQ Path and restored score", expected)
        save.unlink()
        check_panels(root, base, qemu, arm, args, user, motion)
    for name, game in test_programs(user / "rom"):
        core = root / f"usr/lib/libretro/{name}_libretro.so"
        if name not in ("vbam", "mgba", "gpsp") and not core.exists():
            continue
        digest = image.digest(game)
        settings = arm(
            "bin/busybox",
            "sh",
            "-c",
            helper + '\nUSERDATA=$1\nwrite_game_config "$2"',
            "check",
            user,
            digest,
        )
        extra.write_text(settings)
        save = user / "saves" / digest / (game.stem + ".srm")
        arm("usr/bin/retroarch", *args, "-L", core, game)
        require(save.is_file() and save.stat().st_size > 0, f"{name} did not write {save}")
        require(not (user / "saves" / save.name).exists(), "unexpected shared save")
        data = bytearray(save.read_bytes())
        require(data[0] == 0x42, f"{name} test program did not write battery RAM")
        data[1] = 0x73
        save.write_bytes(data)
        arm("usr/bin/retroarch", *args, "-L", core, game)
        require(save.read_bytes()[:2] == b"\x42\x73", f"{name} save was not reloaded")
        print(name, "passed", save.name, save.stat().st_size, "bytes")
    exercise_stop(
        base,
        root,
        user,
        qemu,
        launcher,
        base_config,
        user / "rom/marker.gb",
        "1.16.0" in version,
        env,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--qemu", default="qemu-arm")
    parser.add_argument("--motion", action="store_true",
                        help="also exercise Left and Right and reload positions on all four panels")
    args = parser.parse_args()
    require(os.getuid() != 0, "use an ordinary Linux user")
    qemu = shutil.which(args.qemu)
    require(qemu, "install qemu-user or provide --qemu")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory(prefix="retron-arm-") as directory:
        smoke(args.image.absolute(), str(Path(qemu).absolute()), Path(directory), args.motion)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"ARM smoke test failed: {exc}")
