#!/usr/bin/env python3
"""Exercise both ROMS geometries on sparse Linux files. No mount or device needed."""

import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/build"))
from release_image import SECTOR, layout, regular, require


def folders():
    # Read only the literal array. Never evaluate PowerShell from Python.
    code = (REPO / "scripts/flash/Flash-RetronSQ.ps1").read_text(encoding="utf-8")
    lists = re.findall(r"(?ms)^\$folders\s*=\s*@\((.*?)\)\s*$", code)
    require(len(lists) == 1, "expected one installer folder list")
    result = []
    for entry in lists[0].split(","):
        parsed = re.fullmatch(r"'([A-Za-z0-9 \\-]+)'", entry.strip())
        require(parsed, "expected a literal relative folder name")
        result.append(parsed[1].replace("\\", "/"))
    require(len(result) == len(set(result)) == 21, "missing or duplicate ROMS folders")
    require("Roms/Nintendo - Game Boy Advance" in result, "missing GBA folder")
    return result


def run(*args):
    process = subprocess.run(
        args,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=45,
    )
    require(process.returncode == 0, f"{args[0]} failed: {process.stdout[-750:]}")


def check(gib, work, names):
    disk_size = gib * 1024**3
    part = layout(disk_size)[2][5]
    size = part["size"]
    require(
        part["name"] == "ROMS"
        and part["offset"] == 425984 * SECTOR
        and part["offset"] + size == disk_size - 33 * SECTOR,
        "wrong ROMS extent",
    )
    # The only format target is a newly created regular file in a private
    # temporary directory. Neither a device path nor an input image is accepted.
    data = work / "roms.fixture"
    with data.open("xb") as stream:
        stream.truncate(8 * 1024 * 1024)
        require(os.fstat(stream.fileno()).st_blocks == 0, "use storage supporting sparse files")
        stream.truncate(size)
    regular(data)
    cluster = ["-s", "64"] if size > 32 * 1024**3 else []
    run("mkfs.fat", "-F", "32", "-n", "ROMS", "-S", str(SECTOR), *cluster, data)
    with data.open("rb") as stream:
        bpb = stream.read(SECTOR)
    require(
        bpb[82:90] == b"FAT32   " and bpb[71:82].strip() == b"ROMS" and bpb[510:] == b"\x55\xaa",
        "unexpected FAT32 boot sector",
    )
    capacity = struct.unpack_from("<I", bpb, 32)[0] * SECTOR
    require(0 <= size - capacity < 1024 * 1024, "unexpected formatted volume size")
    require(not cluster or bpb[13] == 64, "unexpected large-card cluster size")
    for folder in names:
        run("mmd", "-i", data, "::/" + folder)
    marker = work / "sample.dat"
    marker.write_bytes(bytes(range(256)) * 280)
    target = "::/Roms/Nintendo - Game Boy Advance/Long Name (read back).dat"
    run("mcopy", "-i", data, marker, target)
    result = work / "read-back.dat"
    run("mcopy", "-i", data, target, result)
    require(marker.read_bytes() == result.read_bytes(), "file did not survive copy")
    require(data.stat().st_size == size, "filesystem tools changed partition boundaries")
    run("fsck.fat", "-n", data)
    print(
        f"{gib} GiB layout, {size} bytes, {bpb[13]} sectors per cluster, "
        f"{len(names)} folders and {result.stat().st_size} bytes copied and verified. "
        f"FAT32 check passed. Sparse allocation {data.stat().st_blocks * 512} bytes."
    )


def main():
    require(sys.platform.startswith("linux") and os.geteuid() != 0, "use an ordinary Linux user")
    require(len(sys.argv) == 1, "no arguments accepted")
    for command in ("mkfs.fat", "fsck.fat", "mmd", "mcopy"):
        require(shutil.which(command), "missing tool: " + command)
    names = folders()
    for gib in (4, 64):
        with tempfile.TemporaryDirectory(prefix="retron-fat-") as directory:
            check(gib, Path(directory), names)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"ROMS test failed: {exc}")
