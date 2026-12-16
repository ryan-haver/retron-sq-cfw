"""Exercise original movement tests with a trusted sq_panel host for each core."""
import argparse
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/build"))
from release_image import require
import sq_motion


def check_motion_runs(log, cases, boot, paced):
    """Verify the requested comparison ran, independently of the save bytes."""
    require(boot in (1, 2), "invalid motion test boot")
    frames = 512 if boot == 1 else 40
    mode = "paced" if paced else "free"
    rows = [line for line in log.splitlines() if line.startswith("SQ Motion run ")]
    require(len(rows) == len(cases), "missing or duplicate SQ Motion timings")
    previous = 0
    for line, (label, _, _, name, _) in zip(rows, cases):
        match = re.fullmatch(rf"SQ Motion run {mode} {frames} (\d+\.\d{{2}}) "
                             rf"(\d+\.\d{{2}}) {re.escape(name)}", line)
        require(match, f"unexpected SQ Motion run for {label} on boot {boot}")
        start, stop = (int(v.replace(".", "")) for v in match.groups())
        require(previous <= start <= stop, f"invalid SQ Motion times for {label}")
        previous = stop
        # This measures process lifetime in guest centiseconds, including
        # startup. Reject clearly unbounded runs. It cannot certify frame rate.
        if paced:
            require((stop - start) * 65 >= (frames - 1) * 100,
                    f"paced SQ Motion {label} ran too quickly on boot {boot}")


def check_motion_saves(saves, cases, boot):
    """Check just the known disposable fixtures, after the guest unmounts."""
    require(boot in (1, 2), "invalid motion test boot")
    errors = []
    for label, _, tag, name, _ in cases:
        filename = Path(name).stem + ".srm"
        data = saves.get(("saves", filename))
        expected = bytes((tag, boot, 14, 241))
        if data is None:
            errors.append(f"{label}: missing {filename}")
        elif len(data) != 8192 or data[:4] != expected:
            errors.append(f"{label}: expected 8192 bytes and {expected.hex()}, "
                          f"got {len(data)} bytes and {data[:4].hex() or 'empty'}")
    require(not errors, f"SQ Motion boot {boot}: " + ", ".join(errors))


def check_frame(frame, expected, name):
    header, raw = frame.read_bytes().split(b"\n", 1)
    width, height, size = map(int, header.split())
    require((width, height) == (len(expected[0]), len(expected)) and size in (2, 4)
            and len(raw) == width * height * size, f"{name} frame size mismatch")
    # Match every pixel. A palette entry must consistently produce one
    # distinct color, irrespective of the core's native pixel format.
    palette = {}
    for offset, index in enumerate(b"".join(expected)):
        pixel = raw[offset*size:(offset+1)*size]
        require(palette.setdefault(index, pixel) == pixel, f"{name} frame mismatch")
    require(len(set(palette.values())) == len(palette), f"{name} merged colors")


def cases(tag, stress):
    """Yield input, expected position, repeat badge and optional save override."""
    yield ".", 0, False, None
    for keys, position in [("R"*20, 5), (".", 5), ("L"*8, 3),
                           ("R"*80, 14), ("L"*100, 0), ("R"*28 + "...." + "L"*8, 5)]:
        yield keys, position, True, None
    # A torn position and an out-of-range position reset to zero. An old
    # panel tag cannot count as a previous launch of this program.
    yield ".", 0, True, (tag, 2, 3, 253)
    yield ".", 0, True, (tag, 2, 15, 240)
    yield ".", 0, False, (tag & 127, 2, 6, 249)
    if stress:
        rng = random.Random(282)
        position = 0
        sequences = ["R"]*14 + ["L"]*14
        sequences += ["".join(rng.choices("LR.", k=n)) for n in [32]*16 + [900]*2]
        for ticks in sequences:
            for key in ticks:
                position = max(0, min(14, position + {"L": -1, "R": 1, ".": 0}[key]))
            yield "".join(key*4 for key in ticks), position, True, None
        # Same chord as the guest pad. Include five starting phases because
        # the virtual evdev pad is already active on entry to each game.
        for phase in range(5):
            pattern = ("." * 3 + "W" * 12) * 36
            yield pattern[phase*3:phase*3 + 512], 14, False, (tag & 127, 1, 0, 255)
            yield "." * 40, 14, True, None


def check_motion(base, hosts, stress=False):
    """Check the frame and the actual 8 KiB save after each fresh process."""
    for label, core, tag, name, body in sq_motion.programs():
        require(core in hosts, f"Motion test needs {core}")
        folder = base / ("motion-" + label)
        folder.mkdir()
        game = folder / name
        game.write_bytes(body)
        previous = "-"
        runs = list(cases(tag, stress))
        for i, (keys, position, again, bad) in enumerate(runs):
            if bad is not None:
                previous = folder / f"bad-{i}.srm"
                previous.write_bytes(bytes(bad).ljust(8192, b"\0"))
            save = folder / f"{i}.srm"
            frame = folder / f"{i}.frame"
            subprocess.run([*hosts[core], game, previous, save, frame, keys],
                           check=True, cwd=folder, timeout=35)
            data = save.read_bytes()
            expected = bytes((tag, 2 if again else 1, position, 255-position))
            require(len(data) == 8192 and data[:4] == expected,
                    f"{name} step {i} saved the wrong position")
            check_frame(frame, sq_motion.screen(label, again, position), f"{name} step {i}")
            previous = save
        print(f"{label} {core} passed {len(runs)} movement and save checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("gambatte", "fceumm", "snes9x2005"):
        parser.add_argument("--" + name, type=Path, required=True, help="native test host")
    parser.add_argument("--stress", action="store_true",
                        help="add every position, mixed input and two 3,600-frame sequences")
    args = parser.parse_args()
    hosts = {name: [getattr(args, name).resolve(strict=True)]
             for name in ("gambatte", "fceumm", "snes9x2005")}
    with tempfile.TemporaryDirectory(prefix="sq-motion-") as work:
        check_motion(Path(work), hosts, args.stress)
