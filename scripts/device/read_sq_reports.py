"""Read SQ boot reports without mounting, repairing or writing a card."""

import argparse
import gzip
import hashlib
import json
import os
import re
import stat
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from release_image import SIZE, USERDATA_KIB, layout, offset, require
import sq_boot

BLOCK = 1024
LIMIT = 128 * BLOCK
PHASES = ("START", "READY", "LATE", "CART", "RESET", "FAULT", "EXIT")
PATTERN = re.compile(r"B([0-3])(" + "|".join(PHASES) + r")\.TXT")
HEADER = b"RetroN SQ report v1\n"
ROM_FILE = re.compile(r"[A-Za-z0-9_ .-]{1,80} \[([0-9a-f]{12})\]\.(gb|gbc|gba)")
BATTERY = re.compile(r"([0-9a-f]{64})\.(sav|srm)", re.IGNORECASE | re.ASCII)
GAME_FOLDERS = {
    "Nintendo - Game Boy",
    "Nintendo - Game Boy Color",
    "Nintendo - Game Boy Advance",
}
PROGRESS = re.compile(
    r".+\.(srm|sav|rtc|state(?:\d{1,5}|\.auto)?)", re.IGNORECASE | re.ASCII
)


def integer(data, pos):
    return struct.unpack_from("<I", data, pos)[0]


def clock_warning(superblock):
    """Check ext2 s_mtime and s_wtime without relying on the PC's local timezone."""
    # Zero can mean never mounted. The physical SQ saved times just seconds
    # after the Unix epoch even on a card that had been unmounted cleanly.
    if any(0 < integer(superblock, pos) < 365 * 86400 for pos in (44, 48)):
        return ("SQ userdata has a 1970 timestamp. Use boot number and uptime for "
                "reports. Check save contents before deciding which copy is newer.")
    return None


def read_at(source, pos, size):
    # PhysicalDrive reads must be sector aligned. Keep a single small buffer.
    require(pos >= 0 and pos % 512 == 0 and size % 512 == 0, "misaligned card read")
    source.seek(pos)
    data = source.read(size)
    require(len(data) == size, "short read from SQ media")
    return data


def check_disk(source):
    # The SQ can move both GPT headers while leaving all six partition entries
    # and the protective MBR compact. Require the original table at its old
    # location too. Never accept an arbitrary GPT just because p5 looks right.
    head = read_at(source, 0, 34 * 512)
    sectors = struct.unpack_from("<Q", head, 512 + 32)[0] + 1
    require(SIZE <= sectors * 512 < 2**40, "invalid SQ disk length")
    primary, backup, _ = layout(sectors * 512)
    if head != primary and sectors * 512 >= 2**30:
        primary, backup, _ = layout(sectors * 512, relocated_compact=True)
        if head == primary:
            _, original, _ = layout()
            require(
                read_at(source, SIZE - len(original), len(original)) == original,
                "unexpected original compact backup SQ partition table",
            )
    require(head == primary, "unexpected disk or modified primary SQ partition table")
    require(
        read_at(source, sectors * 512 - len(backup), len(backup)) == backup,
        "unexpected backup SQ partition table",
    )


def check_expanded_roms(source, card_bytes):
    """Check the original Universal writer's geometry before any PC library edits."""
    require(2**30 <= card_bytes < 2**40, "expected the whole card size in bytes")
    primary, backup, parts = layout(card_bytes)
    require(
        read_at(source, 0, len(primary)) == primary
        and read_at(source, card_bytes - len(backup), len(backup)) == backup,
        "both GPTs must describe the full card with an expanded partition 6",
    )
    start = parts[5]["offset"]
    sectors = parts[5]["size"] // 512
    # Derive addresses from the validated GPT, never from an unchecked BPB.
    spc = 8 if sectors <= 2**24 else 16 if sectors <= 2**25 else 32 if sectors <= 2**26 else 64
    fat = (sectors - 32 + 2 * spc + 128 * spc + 1) // (128 * spc + 2)
    boot = read_at(source, start, 512)
    require(
        boot == read_at(source, start + 6 * 512, 512)
        and boot[510:] == b"\x55\xaa"
        and struct.unpack_from("<HBHB", boot, 11) == (512, spc, 32, 2)
        and struct.unpack_from("<III", boot, 28) == (start // 512, sectors, fat)
        and struct.unpack_from("<IHH", boot, 44) == (2, 1, 6)
        and boot[71:90] == b"ROMS       FAT32   ",
        "unexpected Universal FAT32 geometry or backup boot sector",
    )
    for index in (1, 7):
        info = read_at(source, start + index * 512, 512)
        require(
            info[:4] == b"RRaA" and info[484:488] == b"rrAa" and info[510:] == b"\x55\xaa",
            "invalid Universal FAT32 information sector",
        )
    # Check both copies of the allocation entries for the ten original
    # clusters. Windows may change the mount flags and free-space hints.
    for index in (0, 1):
        table = read_at(source, start + (32 + index * fat) * 512, 512)
        require(
            integer(table, 0) == 0x0FFFFFF8
            and (integer(table, 4) & 0x03FFFFFF) == 0x03FFFFFF
            and all(integer(table, n * 4) == 0x0FFFFFFF for n in range(2, 12)),
            "unexpected initial Universal FAT32 allocation entries",
        )
    return sectors, spc, start + (32 + 2 * fat) * 512


class Reports:
    """Restricted reader for the release's 1 KiB ext2 filesystem and short files."""

    def __init__(self, source):
        check_disk(source)
        self._open_volume(source, offset("userdata"))

    @classmethod
    def from_backup(cls, source):
        """Read only a standalone logical volume. The card path still requires GPT validation."""
        source.seek(0, 2)
        require(source.tell() == USERDATA_KIB * BLOCK, "wrong SQ userdata backup size")
        reader = cls.__new__(cls)
        reader._open_volume(source, 0)
        return reader

    def _open_volume(self, source, start):
        self.source = source
        self.start = start
        sb = self.block(1)
        require(
            sb[56:58] == b"\x53\xef"
            and integer(sb, 4) == USERDATA_KIB
            and integer(sb, 20) == 1
            and integer(sb, 24) == 0
            and integer(sb, 96) == 2
            and sb[120:136].rstrip(b"\0") == b"userdata",
            "unexpected SQ userdata superblock",
        )
        self.superblock = sb
        self.inodes = integer(sb, 0)
        self.state = struct.unpack_from("<H", sb, 58)[0]
        self.per_group = integer(sb, 40)
        self.inode_size = struct.unpack_from("<H", sb, 88)[0]
        require(
            0 < self.inodes <= USERDATA_KIB
            and 0 < self.per_group <= 8192
            and self.inode_size in (128, 256),
            "unexpected inode geometry",
        )

    def state_description(self):
        # EXT2_VALID_FS and EXT2_ERROR_FS in kernel/fs/ext2/ext2.h.
        # This is a flag from the last mount, not a filesystem check.
        if self.state & 2:
            return "error flag set"
        if self.state == 1:
            return "marked clean"
        return "clean unmount unconfirmed"

    def block(self, number):
        require(0 < number < USERDATA_KIB, "block outside SQ userdata")
        return read_at(self.source, self.start + number * BLOCK, BLOCK)

    def pointers(self, block, count, sparse):
        require(0 <= count <= 256, "invalid indirect length")
        if not block and sparse:
            return [0] * count
        return struct.unpack_from(f"<{count}I", self.block(block))

    def contents(self, blocks, size, sparse):
        # Coalesce adjacent ext2 blocks to avoid thousands of tiny USB reads.
        parts = bytearray()
        pos = 0
        while pos < len(blocks):
            start = blocks[pos]
            if not start and sparse:
                parts.extend(bytes(BLOCK))
                pos += 1
                continue
            count = 1
            while (
                count < 128
                and pos + count < len(blocks)
                and blocks[pos + count] == start + count
            ):
                count += 1
            require(
                0 < start and start + count <= USERDATA_KIB, "invalid SQ data extent"
            )
            parts.extend(
                read_at(self.source, self.start + start * BLOCK, count * BLOCK)
            )
            pos += count
        require(len(parts) >= size, "short ext2 file")
        return bytes(parts[:size])

    def file(self, ino, *, directory=False, limit=LIMIT, sparse=False):
        require(0 < ino <= self.inodes, "invalid SQ inode")
        group, idx = divmod(ino - 1, self.per_group)
        require(group < 32, "unsupported SQ inode group")
        table = integer(self.block(2), group * 32 + 8)
        block, pos = divmod(idx * self.inode_size, BLOCK)
        require(table > 2, "invalid inode table")
        meta = self.block(table + block)[pos : pos + self.inode_size]
        mode = struct.unpack_from("<H", meta)[0]
        require(
            stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode),
            "invalid SQ entry type, links are unsupported",
        )
        size = integer(meta, 4)
        require(
            0 < size <= (16 * BLOCK if directory else limit)
            and integer(meta, 20) == 0
            and not integer(meta, 32) & 0x80000
            and (directory or integer(meta, 108) == 0),
            "invalid size or deleted report",
        )
        count = (size + BLOCK - 1) // BLOCK
        require(count <= 12 + 256 + 256**2, "unsupported ext2 file length")
        blocks = list(struct.unpack_from("<12I", meta, 40))[:count]
        if count > 12:
            blocks.extend(
                self.pointers(integer(meta, 88), min(256, count - 12), sparse)
            )
        if count > 268:
            for table in self.pointers(
                integer(meta, 92), (count - 268 + 255) // 256, sparse
            ):
                blocks.extend(
                    self.pointers(table, min(256, count - len(blocks)), sparse)
                )
        return self.contents(blocks, size, sparse)

    def directory(self, ino):
        data = self.file(ino, directory=True)
        require(len(data) % BLOCK == 0, "incomplete directory")
        pos = 0
        entries = {}
        while pos < len(data):
            require(len(data) - pos >= 8, "truncated directory entry")
            num, length, n = struct.unpack_from("<IHB", data, pos)
            require(
                length >= 8 + n and length % 4 == 0 and (pos % BLOCK) + length <= BLOCK,
                "malformed ext2 directory record",
            )
            if num:
                name = data[pos + 8 : pos + 8 + n].decode(
                    "ascii", errors="surrogateescape"
                )
                require(
                    name
                    and "/" not in name
                    and "\0" not in name
                    and name not in entries,
                    "invalid directory name",
                )
                entries[name] = num
            pos += length
        return entries

    def verify_expansion(self, card_bytes):
        """Distinguish the SQ's successful one-time setup from a prepared PC card."""
        root = self.directory(2)
        require(".sq-attempt" in root, "no Universal setup attempt was recorded")
        entries = self.directory(root[".sq-attempt"])
        require("result.txt" in entries, "missing Universal setup result")
        result = self.file(entries["result.txt"], limit=1024)
        sectors, spc, first = check_expanded_roms(self.source, card_bytes)
        expected = f"Expanded ROMS to {sectors} sectors with {spc} sectors/cluster.\n"
        require(result == expected.encode("ascii"), "inspect the first-boot result in READY")
        require("rom" in root, "missing original test folder")
        files = self.directory(root["rom"])
        for name, cluster, length in (("SQ Hardware Check.sqtest", 9, 16), ("SQ Path.gba", 11, 4096)):
            require(name in files, "missing userdata test file")
            original = self.file(files[name], sparse=True, limit=length)
            block = read_at(self.source, first + (cluster - 2) * spc * 512, spc * 512)
            require(len(original) == length and block[:length] == original, f"{name} data mismatch")
        return expected.strip()

    def report_entries(self):
        root = self.directory(2)
        require(
            "SQREPORT" in root,
            "No reports yet. Boot the SQ with the reporting build first.",
        )
        entries = self.directory(root["SQREPORT"])
        require(
            "FORMAT.TXT" in entries
            and self.file(entries["FORMAT.TXT"]) == b"RetroN SQ reports v1\n",
            "unknown SQ report directory",
        )
        return entries

    def boot_copy(self):
        entries = self.report_entries()
        require(
            "SQBOOT.IMG" in entries, "No kernel backup. Check the latest LATE report."
        )
        data = self.file(entries["SQBOOT.IMG"], limit=sq_boot.BOOT_BYTES, sparse=True)
        return sq_boot.checked_boot(data)

    def collect(self):
        entries = self.report_entries()
        found = []
        for name, num in entries.items():
            match = PATTERN.fullmatch(name)
            if not match:
                continue
            data = self.file(num)
            tag = re.match(
                rb"RetroN SQ report v1\nboot=(\d{1,10})\nphase=([A-Z]+)\n", data
            )
            require(
                tag
                and int(tag[1]) % 4 == int(match[1])
                and tag[2].decode() == match[2]
                and data.endswith(b"\n[end]\n")
                and b"\0" not in data,
                f"incomplete or invalid {name}",
            )
            found.append((int(tag[1]), match[2], data))
        require(found, "No complete reports on this card.")
        return sorted(found)

    def library(self):
        """Only the archive, its battery snapshots, local saves and states."""
        root = self.directory(2)
        seen = set()
        budget = USERDATA_KIB * BLOCK

        def load(ino, size, expected=None):
            nonlocal budget
            require(
                ino not in seen and len(seen) < 4096,
                "duplicate or excessive library entries",
            )
            seen.add(ino)
            data = self.file(ino, limit=min(size, budget), sparse=True)
            budget -= len(data)
            digest = hashlib.sha256(data).hexdigest()
            require(
                expected is None or digest.startswith(expected),
                "archive digest mismatch",
            )
            return data

        if "rom" in root:
            for system, folder in self.directory(root["rom"]).items():
                if system not in GAME_FOLDERS:
                    continue
                for name, item in self.directory(folder).items():
                    match = ROM_FILE.fullmatch(name)
                    if match:
                        yield ("rom", system, name), load(item, 32 * 1024**2, match[1])
        if "cart-saves" in root:
            for game, folder in self.directory(root["cart-saves"]).items():
                if not re.fullmatch("[0-9a-f]{64}", game):
                    continue
                for name, item in self.directory(folder).items():
                    match = BATTERY.fullmatch(name)
                    if match:
                        yield (
                            ("cart-saves", game, name),
                            load(item, 1024**2, match[1].lower()),
                        )
        for top in ("saves", "states"):
            if top not in root:
                continue
            entries = self.directory(root[top])
            for name, item in entries.items():
                if re.fullmatch("[0-9a-f]{64}", name):
                    for file, child in self.directory(item).items():
                        if PROGRESS.fullmatch(file):
                            yield (top, name, file), load(child, 32 * 1024**2)
                elif PROGRESS.fullmatch(name):
                    yield (top, name), load(item, 32 * 1024**2)


def safe_component(name):
    """Produce a reversible ASCII name when a title cannot be used on Windows."""
    # Hex-encode filesystem bytes, never construct a drive, stream or device name.
    raw = name.encode("ascii", errors="surrogateescape")
    if (
        not re.fullmatch(r"[A-Za-z0-9_ .()\[\]+-]{1,140}", name)
        or name.startswith((".", " "))
        or name.endswith((".", " "))
        or re.fullmatch(
            r"(?i:CON|AUX|NUL|PRN|COM\d|LPT\d)", name.split(".")[0].rstrip()
        )
    ):
        return (
            "file-"
            + hashlib.sha256(raw).hexdigest()[:24]
            + "."
            + name.rsplit(".", 1)[-1]
        )
    return name


def export_library(reader, directory):
    directory.mkdir(exist_ok=False, parents=True)
    records = []
    used = set()
    for components, data in reader.library():
        # All components except the last one are fixed names or SHA-256 values.
        name = safe_component(components[-1])
        path = directory.joinpath(*components[:-1], name)
        relative = path.relative_to(directory).as_posix()
        require(
            relative.casefold() not in used,
            "PC filename collision. Originals unchanged.",
        )
        used.add(relative.casefold())
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as output:
            output.write(data)
        records.append(
            {
                "source": "/".join(components),
                "path": relative,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        )
    with (directory / "manifest.json").open("x", encoding="ascii", newline="\n") as out:
        json.dump(records, out, indent=2)
        out.write("\n")
    print("Exported", len(records), "verified card files to", directory)


def export_userdata(reader, directory):
    """Preserve only the verified logical ext2 volume, excluding p5 slack and ROMS."""
    directory.mkdir(parents=True, exist_ok=False)
    path = directory / "userdata.ext2.gz"
    length = USERDATA_KIB * BLOCK
    step = 1024 * 1024
    original = hashlib.sha256()
    # Read the card once. Verify by decompressing the PC copy and withhold
    # the manifest if either operation fails. Never overwrite an old export.
    with path.open("xb") as dest:
        with gzip.GzipFile(filename="", fileobj=dest, mode="wb", compresslevel=4, mtime=0) as gz:
            for pos in range(0, length, step):
                chunk = read_at(reader.source, reader.start + pos, min(step, length - pos))
                if pos == 0:
                    require(chunk[BLOCK : 2 * BLOCK] == reader.superblock, "userdata changed")
                original.update(chunk)
                gz.write(chunk)
        dest.flush()
        os.fsync(dest.fileno())
    restored = hashlib.sha256()
    with gzip.open(path, "rb") as copy:
        for pos in range(0, length, step):
            size = min(step, length - pos)
            chunk = copy.read(size)
            require(len(chunk) == size, "incomplete userdata backup")
            restored.update(chunk)
        require(not copy.read(1), "oversized userdata backup")
    require(restored.digest() == original.digest(), "userdata backup checksum mismatch")
    packed = hashlib.sha256()
    with path.open("rb") as copy:
        for chunk in iter(lambda: copy.read(step), b""):
            packed.update(chunk)
    metadata = {
        "file": path.name,
        "compressed_bytes": path.stat().st_size,
        "compressed_sha256": packed.hexdigest(),
        "userdata_bytes": length,
        "userdata_sha256": original.hexdigest(),
        "ext2_state": reader.state,
    }
    with (directory / "manifest.json").open("x", encoding="ascii", newline="\n") as out:
        json.dump(metadata, out, indent=2)
        out.write("\n")
    print("Verified private userdata backup", original.hexdigest(), "in", directory)


def export(reports, destination):
    destination.mkdir(parents=True, exist_ok=False)
    with (destination / "SHA256SUMS.txt").open(
        "x", encoding="ascii", newline="\n"
    ) as manifest:
        for boot, phase, body in reports:
            name = f"boot-{boot:04d}-{phase.lower()}.txt"
            with (destination / name).open("xb") as out:
                out.write(body)
            manifest.write(f"{hashlib.sha256(body).hexdigest()}  {name}\n")
            print(f"Boot {boot}, {phase.lower()}, {len(body)} bytes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image", type=Path, help="local complete SQ card image")
    source.add_argument(
        "--disk", type=int, help="Windows card reader disk number (read-only)"
    )
    parser.add_argument(
        "--output", type=Path, help="new private directory for the reports"
    )
    parser.add_argument(
        "--with-boot",
        action="store_true",
        help="also verify and extract the backup made by the booted OS",
    )
    parser.add_argument(
        "--with-library",
        action="store_true",
        help="also export archived games, battery snapshots, local saves and states",
    )
    parser.add_argument(
        "--with-userdata",
        action="store_true",
        help="also save a private, checksummed copy of the 150 MiB ext2 volume, including free blocks",
    )
    parser.add_argument(
        "--check-expansion", type=int, metavar="CARD_BYTES",
        help="after export, verify first-boot Universal setup on an unmodified card of this exact size",
    )
    args = parser.parse_args()
    try:
        if args.disk is not None:
            require(
                os.name == "nt" and 0 <= args.disk <= 999,
                "expected Windows disk number",
            )
            device = rf"\\.\PhysicalDrive{args.disk}"
        else:
            require(
                args.image.is_file() and not args.image.is_symlink(),
                "expected image file",
            )
            device = args.image
        destination = args.output or Path("archive") / "sq-reports" / time.strftime(
            "%Y%m%dT%H%M%SZ", time.gmtime()
        )
        with open(device, "rb", buffering=0) as stream:
            reader = Reports(stream)
            print("SQ userdata ext2", reader.state_description())
            warning = clock_warning(reader.superblock)
            if warning:
                print(warning)
            export(reader.collect(), destination)
            print(f"Reports saved to {destination.resolve()}")
            if args.with_userdata:
                export_userdata(reader, destination / "userdata")
            if args.with_library:
                export_library(reader, destination / "library")
            if args.with_boot:
                sq_boot.save_parts(
                    reader.boot_copy(),
                    destination / "kernel",
                    source="SQREPORT/SQBOOT.IMG",
                    include_boot=True,
                )
            if args.check_expansion is not None:
                print(reader.verify_expansion(args.check_expansion))
                print("Verified setup result, full GPTs, FAT32 headers, initial entries and test data.")
    except (OSError, EOFError, ValueError, struct.error, zlib.error) as error:
        parser.exit(1, f"Report collection failed. {error}\n")


if __name__ == "__main__":
    main()
