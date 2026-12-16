"""Summarize a saved SQ report export without reopening the system card."""

import argparse
import gzip
import hashlib
import json
import mmap
import os
import re
import stat
import struct
import sys
import zlib
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from read_sq_reports import (
    BATTERY, BLOCK, GAME_FOLDERS, HEADER, LIMIT, PHASES, ROM_FILE, USERDATA_KIB,
    Reports, integer, offset, require, safe_component, sq_boot,
)
from sq_patterns import SYSTEMS

ENTRY = re.compile(
    rb"([a-f0-9]{64})  (boot-([0-9]{4,10})-("
    + "|".join(PHASES).lower().encode("ascii")
    + rb")\.txt)"
)


def file_length(path, limit):
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and not getattr(info, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
        and 0 < info.st_size <= limit,
        "expected a bounded regular export file",
    )
    return info.st_size


def read_file(path, limit):
    length = file_length(path, limit)
    with path.open("rb") as source:
        data = source.read(limit + 1)
    require(len(data) == length, "file size changed")
    return data


def read_export(directory):
    """Accept only the reader's fixed filenames, slot counts and v1 headers."""
    entries = read_file(directory / "SHA256SUMS.txt", 4 * len(PHASES) * 100).splitlines()
    require(1 <= len(entries) <= 4 * len(PHASES), "invalid report count")
    slots = set()
    boots = defaultdict(dict)
    for entry in entries:
        match = ENTRY.fullmatch(entry)
        require(match, "invalid export manifest")
        number = int(match[3])
        phase = match[4].decode().upper()
        slot = (number % 4, phase)
        require(number and slot not in slots, "invalid or duplicate report slot")
        slots.add(slot)
        name = f"boot-{number:04d}-{phase.lower()}.txt"
        require(match[2] == name.encode(), "unexpected report name")
        data = read_file(directory / name, LIMIT)
        require(
            hashlib.sha256(data).hexdigest().encode() == match[1],
            f"checksum mismatch for {name}",
        )
        require(
            data.startswith(HEADER + f"boot={number}\nphase={phase}\n".encode())
            and data.endswith(b"\n[end]\n")
            and b"\0" not in data,
            f"invalid report in {name}",
        )
        boots[number][phase] = data
    return boots


def check_state(raw):
    """Decode only the 64-byte default SQ Check state, with or without RZIP."""
    if raw.startswith(b"#RZIPv\x01#"):
        require(len(raw) > 24 and int.from_bytes(raw[8:12], "little") == 131072
                and int.from_bytes(raw[12:20], "little") == 64
                and int.from_bytes(raw[20:24], "little") == len(raw) - 24,
                "unexpected SQ Check state size")
        stream = zlib.decompressobj()
        try:
            raw = stream.decompress(raw[24:], 65)
        except zlib.error as exc:
            raise ValueError("invalid SQ Check compressed state") from exc
        require(stream.eof and not stream.unused_data, "incomplete or extra SQ Check state data")
    require(len(raw) == 64 and raw.startswith(b"RASTATE\x01MEM (\0\0\0SQC1")
            and raw[56:] == b"END \0\0\0\0", "unsupported SQ Check state")
    keys = int.from_bytes(raw[48:52], "little")
    require(keys <= 0xfff, "invalid SQ Check state buttons")
    return f"SQ Check slot 0 marker {raw[20]:03d}, {bin(keys).count('1')}/12 controls at save"


def check_export_dir(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT, "expected an export directory")


def library_entries(library):
    check_export_dir(library)
    try:
        entries = json.loads(read_file(library / "manifest.json", 8 * 1024 * 1024))
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid library manifest") from exc
    require(isinstance(entries, list) and len(entries) <= 4096, "invalid library inventory")
    for item in entries:
        require(isinstance(item, dict), "invalid library record")
        yield item


def check_free_counts(reader):
    """Compare the SQ's ext2 allocation bitmaps, group counts and superblock totals."""
    sb = reader.superblock
    per_group = integer(sb, 32)
    require(0 < per_group <= BLOCK * 8 and per_group % 8 == 0
            and integer(sb, 28) == 0 and integer(sb, 36) == per_group,
            "invalid SQ block group size")
    groups = (USERDATA_KIB - 2) // per_group + 1  # block zero precedes the first group
    require(groups <= BLOCK // 32 and reader.inodes == groups * reader.per_group,
            "unsupported SQ group geometry")
    table = reader.block(2)
    blocks = inodes = 0
    for i in range(groups):
        first = 1 + i * per_group
        end = min(first + per_group, USERDATA_KIB)
        bm, im, it, nb, ni = struct.unpack_from("<IIIHH", table, i * 32)
        table_blocks = (reader.per_group * reader.inode_size + BLOCK - 1) // BLOCK
        require(first <= bm < im < it and it + table_blocks <= end,
                "unexpected SQ bitmap or inode table location")
        for block, count, free in ((bm, end - first, nb), (im, reader.per_group, ni)):
            bits = int.from_bytes(reader.block(block), "little") & ((1 << count) - 1)
            require(count - bin(bits).count("1") == free, f"SQ allocation mismatch in group {i}")
        blocks += nb
        inodes += ni
    require(blocks == integer(sb, 12) and inodes == integer(sb, 16),
            "SQ allocation totals disagree with the superblock")
    return groups


def restore_volume(folder, volume, *, allow_legacy=False):
    """Inflate exactly one SQ userdata image in bounded anonymous memory."""
    check_export_dir(folder)
    try:
        meta = json.loads(read_file(folder / "manifest.json", 4096))
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid userdata manifest") from exc
    size = USERDATA_KIB * BLOCK
    path = folder / "userdata.ext2.gz"
    length = file_length(path, size + 1024 * 1024)
    require(isinstance(meta, dict) and type(meta.get("compressed_bytes")) is int
            and meta["compressed_bytes"] == length and type(meta.get("userdata_bytes")) is int
            and meta["userdata_bytes"] == size, "userdata manifest or size mismatch")
    # The SQ 02–10 bench exports stored the gzip hash under the filename.
    # They recorded the volume's offset instead of its clean flag.
    legacy = allow_legacy and "userdata.ext2.gz" in meta
    if legacy:
        require(not {"file", "compressed_sha256", "ext2_state"}.intersection(meta)
                and type(meta.get("userdata_offset")) is int
                and meta["userdata_offset"] == offset("userdata"), "invalid earlier SQ manifest")
    else:
        require(meta.get("file") == path.name and type(meta.get("ext2_state")) is int,
                "invalid SQ userdata manifest")
    packed, raw = hashlib.sha256(), hashlib.sha256()
    step = 1024 * 1024
    with path.open("rb") as source:
        for pos in range(0, length, step):
            piece = source.read(min(step, length - pos))
            require(len(piece) == min(step, length - pos), "truncated userdata file")
            packed.update(piece)
        key = "userdata.ext2.gz" if legacy else "compressed_sha256"
        require(not source.read(1) and packed.hexdigest() == meta.get(key),
                "compressed userdata checksum mismatch")
        source.seek(0)
        try:
            with gzip.GzipFile(fileobj=source, mode="rb") as stream:
                for pos in range(0, size, step):
                    piece = stream.read(min(step, size - pos))
                    require(len(piece) == min(step, size - pos), "short userdata backup")
                    raw.update(piece)
                    volume.write(piece)
                require(not stream.read(1), "oversized userdata backup")
        except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
            raise ValueError("invalid userdata gzip stream") from exc
    require(raw.hexdigest() == meta.get("userdata_sha256"), "userdata checksum mismatch")
    reader = Reports.from_backup(volume)
    require(legacy or reader.state == meta["ext2_state"], "userdata state differs from manifest")
    return reader


def match_library(reader, folder):
    """Derive each expected local path from the recovered SQ directory, never from JSON."""
    entries = {}
    for item in library_entries(folder):
        source = item.get("source")
        require(isinstance(source, str) and source not in entries, "duplicate or invalid library entry")
        entries[source] = item
    matched = set()
    for parts, data in reader.library():
        item = entries.pop("/".join(parts), None)
        name = safe_component(parts[-1])
        local = folder.joinpath(*parts[:-1], name)
        relative = local.relative_to(folder).as_posix()
        require(item and relative.casefold() not in matched and item.get("path") == relative
                and type(item.get("bytes")) is int and item["bytes"] == len(data)
                and item.get("sha256") == hashlib.sha256(data).hexdigest(),
                "userdata and library manifest disagree")
        for depth in range(1, len(parts)):
            check_export_dir(folder.joinpath(*parts[:depth]))
        require(read_file(local, len(data)) == data, "userdata and library file disagree")
        matched.add(relative.casefold())
    require(not entries, "library manifest contains files missing from userdata")
    return len(matched)


def userdata_evidence(directory, boots, folder=None):
    with mmap.mmap(-1, USERDATA_KIB * BLOCK) as volume:
        reader = restore_volume(folder or directory / "userdata", volume,
                                allow_legacy=folder is not None)
        reports = reader.collect()
        require(reports == sorted((boot, phase, data) for boot, phases in boots.items()
                                  for phase, data in phases.items()),
                "userdata and exported reports disagree")
        result = [reader.state_description(), f"matching reports {len(reports)}"]
        if "SQBOOT.IMG" in reader.report_entries():
            reader.boot_copy()
            result.append("stock boot copy verified")
        library = directory / "library"
        if os.path.lexists(library):
            result.append(f"matching library files {match_library(reader, library)}")
        else:
            result.append("no separate library export to compare")
        # Even a capture made before unmount can have recoverable content.
        # Report which bytes matched without treating stale counts as clean.
        try:
            groups = check_free_counts(reader)
        except ValueError as exc:
            raise ValueError("Userdata hashes matched, " + ", ".join(result) + ". "
                             + str(exc) + ". Preserve the original backup.") from exc
        result.append(f"allocation groups checked {groups}")
        return "Verified userdata backup in memory, " + ", ".join(result) + "."


def archive_evidence(directory, boots):
    """Re-read the exported copies and match distinct full digests in retained reports."""
    library = directory / "library"
    seen, games, parents, verified = set(), set(), set(), set()
    budget = USERDATA_KIB * BLOCK
    for item in library_entries(library):
        source, relative = item.get("source"), item.get("path")
        require(isinstance(source, str) and isinstance(relative, str), "invalid library path")
        top, *parts = source.split("/")
        if top not in ("rom", "cart-saves"):
            require(top in ("states", "saves") and relative.split("/")[0] == top,
                    "unexpected library folder")
            continue
        require(len(parts) == 2, "invalid archive path")
        folder, name = parts
        if top == "rom":
            match = ROM_FILE.fullmatch(name)
            require(folder in GAME_FOLDERS and match, "invalid ROM archive name")
            limit = 32 * 1024**2
        else:
            match = BATTERY.fullmatch(name)
            require(re.fullmatch(r"[0-9a-f]{64}", folder) and match, "invalid battery archive name")
            parents.add(folder)
            limit = 1024**2
        filename = safe_component(name)
        require(relative == "/".join((top, folder, filename)) and relative.casefold() not in seen,
                "unexpected or duplicate archive path")
        seen.add(relative.casefold())
        try:
            check_export_dir(library / top)
            check_export_dir(library / top / folder)
            content = read_file(library / top / folder / filename, min(limit, budget))
        except OSError as exc:
            raise ValueError("missing or unreadable archive copy") from exc
        budget -= len(content)
        digest = hashlib.sha256(content).hexdigest()
        require(type(item.get("bytes")) is int and item["bytes"] == len(content)
                and digest == item.get("sha256") and digest.startswith(match[1].lower()),
                "archive size or checksum mismatch")
        if top == "rom":
            games.add(digest)
        verified.add((len(content), digest))
    require(games, "no archived ROM in this library export")
    require(parents <= games, "battery snapshot has no matching ROM archive")

    # The same event often appears again at RESET or EXIT. Never count it twice.
    logged = set()
    for reports in boots.values():
        for block in reports.values():
            head = b"\n[Media and emulator]\n"
            if block.count(head) != 1:
                continue
            media = block.partition(head)[2].partition(b"\n[Kernel device messages]\n")[0]
            for length, digest in re.findall(
                    rb"^(?:Archived|Already archived) ([1-9][0-9]{0,7}) bytes ([0-9a-f]{64})$",
                    media, re.MULTILINE):
                logged.add((int(length), digest.decode("ascii")))
    require(logged <= verified, "a reported archive does not match a local copy")
    return (f"Rechecked {len(seen)} archive file{'s' if len(seen) != 1 else ''}, "
            f"{len(games)} distinct ROM{'s' if len(games) != 1 else ''}. "
            f"Retained reports confirm {len(logged)} of {len(verified)} distinct file hashes. "
            "Original cartridge contents and write protection remain unconfirmed.")


def diagnostic_saves(directory):
    """Check only fixed test names from the card reader's local library export."""
    library = directory / "library"
    marker = "saves/SQ Hardware Check.srm"
    score = "saves/SQ Path.srm"
    state = "states/SQ Hardware Check.state"
    panels = {f"saves/SQ Panel {label}.srm": (label, tag)
              for label, (_, _, tag) in SYSTEMS.items()}
    motions = {f"saves/SQ Motion {label}.srm": (label, tag | 0x80)
               for label, (_, _, tag) in SYSTEMS.items()}
    names = [marker, state, score, *panels, *motions]
    tests = {}
    for item in library_entries(library):
        path = item.get("path")
        if path not in names and item.get("source") not in names:
            continue
        require(path in names and path == item.get("source") and path not in tests,
                "unexpected or duplicate diagnostic save")
        tests[path] = item
    require(tests, "no diagnostic saves in this export")
    results = []
    for name in names:
        if name not in tests:
            continue
        # Only constant relative names can reach the filesystem.
        path = library / name
        check_export_dir(path.parent)
        content = read_file(path, 32768)
        item = tests[name]
        require(type(item.get("bytes")) is int and item["bytes"] == len(content)
                and item.get("sha256") == hashlib.sha256(content).hexdigest(),
                "diagnostic save checksum or size mismatch")
        if name == marker:
            require(len(content) == 32 and content.startswith(b"SQC1"), "invalid SQ Check save")
            results.append(f"SQ Check marker {content[4]:03d}")
        elif name == state:
            results.append(check_state(content))
        elif name == score:
            require(len(content) in (8192, 32768) and content.startswith(b"SQP\x01")
                    and content[4] <= 99 and content[4] + content[5] == 255, "invalid SQ Path save")
            results.append(f"SQ Path score {content[4]:02d}")
        elif name in motions:
            label, tag = motions[name]
            require(len(content) == 8192 and content[0] == tag and content[1] in (1, 2)
                    and content[2] <= 14 and content[2] + content[3] == 255,
                    "invalid SQ Motion save")
            badge = "AGAIN" if content[1] == 2 else "FIRST"
            results.append(f"SQ Motion {label} {badge} position {content[2]}")
        else:
            label, tag = panels[name]
            require(len(content) == 8192 and content[0] == tag and content[1] in (1, 2),
                    "invalid SQ Panel save")
            results.append(f"SQ Panel {label} " + ("SAVED" if content[1] == 2 else "FIRST"))
    return results


def compare_ssh(card, directories):
    """Check the exact phase set and bytes for each supplied SSH boot."""
    require(len(directories) <= 4, "the SQ retains at most four boots per phase")
    matched = {}
    for directory in directories:
        remote = read_export(directory)
        require(len(remote) == 1, "each SSH export must contain exactly one boot")
        number, snapshot = next(iter(remote.items()))
        require(number not in matched, f"multiple SSH exports for boot {number}")
        require(number in card, f"boot {number} is absent from the card export")
        # RESET can replace EXIT in the same boot. A subset or an older
        # snapshot must not pass just because a few report hashes match.
        for phase in PHASES:
            if phase not in snapshot and phase not in card[number]:
                continue
            label = f"boot {number} {phase}"
            require(phase in snapshot, f"{label} missing from SSH export")
            require(phase in card[number], f"{label} missing from card export")
            require(snapshot[phase] == card[number][phase], f"{label} differs between exports")
        matched[number] = len(snapshot)
    return matched


def reset_evidence(final, directories):
    """Keep an earlier EXIT separate from the final, exact SSH comparison."""
    require(len(directories) <= 4, "expected at most four RESET snapshots")
    result = {}
    for directory in directories:
        remote = read_export(directory)
        require(len(remote) == 1, "each RESET snapshot must contain exactly one boot")
        number, interim = next(iter(remote.items()))
        require(number not in result, f"duplicate RESET snapshot for boot {number}")
        latest = final.get(number, {})
        require({"START", "READY", "LATE", "RESET", "EXIT"} <= interim.keys()
                and interim.keys() == latest.keys(),
                f"boot {number} needs the same complete phase set in both snapshots")
        for phase in interim:
            if phase != "EXIT":
                require(interim[phase] == latest[phase],
                        f"boot {number} {phase} differs from the RESET snapshot")
        before = uptime(interim["EXIT"])
        reset = uptime(interim["RESET"])
        after = uptime(latest["EXIT"])
        require(None not in (before, reset, after) and before < reset < after,
                f"boot {number} needs distinct exits before and after RESET")
        result[number] = interim["EXIT"]
    return result


def ethernet_summary(block):
    """Show numeric front-port IDs even if the USB NIC has no driver."""
    if b"\n[USB Ethernet]\n" not in block:
        return None
    section = block.split(b"\n[USB Ethernet]\n", 1)[1].split(b"\n[", 1)[0]
    state = re.search(
        rb"^status=(STARTING|STOPPED|TESTING|TIMEOUT|DRIVER ERROR|NO ADAPTER|NO LINK|"
        rb"DHCP WAIT|NO ROUTE|NO DNS|LAN READY|DNS FAIL|TCP FAIL|TCP OK)$",
        section, re.MULTILINE,
    )
    if not state:
        return None
    fields = [state[1].decode("ascii")]
    driver = re.search(rb"^driver=(r8152|asix|ax88179_178a|cdc_ether|cdc_ncm|smsc95xx|"
                       rb"dm9601|sr9700|lan78xx)$", section, re.MULTILINE)
    if driver:
        fields.append(driver[1].decode("ascii"))
    for match in re.finditer(
        rb"^[0-9.-]+ /sys/devices/platform/10180000\.usb/usb[0-9]+/[0-9./-]+\n"
        rb"(/sys/bus/usb/devices/[0-9.-]+/)idVendor=([a-f0-9]{4}) *\n"
        rb"\1idProduct=([a-f0-9]{4}) *\n\1bcdDevice=([a-f0-9]{4}) *$",
        block, re.MULTILINE,
    ):
        fields.append("{}:{} rev {}".format(*(v.decode("ascii") for v in match.groups()[1:])))
        if len(fields) >= 10:
            break
    return ", ".join(fields)


def sd_warnings(reports):
    """Identify only the SQ's system card in the kernel part of each report."""
    problems = set()
    for block in reports.values():
        _, marker, kernel = block.rpartition(b"\n[Kernel device messages]\n")
        if not marker:
            continue
        for line in kernel.splitlines():
            line = re.sub(rb"^\[ *[0-9]+(?:\.[0-9]+)?\] *", b"", line.lower())
            if re.search(
                rb"\b(?:i/o|medium|critical target) error,? (?:on )?dev(?:ice)? mmcblk0(?:p[1-6])?\b",
                line,
            ):
                problems.add("system SD I/O error")
            elif re.match(rb"^(?:mmc0|mmcblk0(?:p[1-6])?): ", line) and re.search(
                rb"\b(?:error|failed|timeout|timed out|crc error)\b", line
            ):
                problems.add("system SD controller error")
            elif line.startswith((b"ext2-fs (mmcblk0p5):", b"fat-fs (mmcblk0p6):")) and re.search(
                rb"\b(?:errors?|corrupt(?:ed)?|not (?:properly |cleanly )?unmounted|unchecked fs|read-only mode)\b",
                line,
            ):
                problems.add("system SD filesystem warning")
    return sorted(problems)


READER_PART = re.compile(
    rb"^/sys/devices/platform/101e0000\.usb/usb3/3-1/3-1:1\.1/"
    rb"[^ \r\n]*/block/(?P<disk>sd[a-z])/(?P=disk)1$", re.MULTILINE,
)
READER_MOUNT = re.compile(
    rb"^([0-9]+) [0-9]+ ([0-9]+:[0-9]+) / /media/usb0 ro(?:,[^ \n]+)? "
    rb"vfat /dev/(sd[a-z]1) ro(?:,[^ \n]+)? *$", re.MULTILINE,
)


def uptime(block):
    stamp = re.search(rb"^/proc/uptime=([0-9]{1,12})\.([0-9]{2}) ", block, re.MULTILINE)
    return int(stamp[1]) * 100 + int(stamp[2]) if stamp else None


def write_summary(counts):
    writes, sectors = counts
    return (f"{writes} write{'s' if writes != 1 else ''} and "
            f"{sectors} sector{'s' if sectors != 1 else ''} written")


def reader_findings(reports):
    # Never attribute an unrelated external USB disk to the internal reader.
    # A lingering mount requires both its original physical route and the
    # same mount ID, device number and block name in the later observation.
    def section(block, title):
        return block.partition(b"\n[" + title + b"]\n")[2].split(b"\n[", 1)[0]

    origins, samples = {}, {}
    events = set()
    for phase in PHASES:
        if phase not in reports:
            continue
        block = reports[phase]
        storage = section(block, b"Storage")
        disks = READER_PART.findall(storage)
        mounts = READER_MOUNT.findall(storage)
        now = uptime(block)
        samples[phase] = storage, disks, mounts, now
        if len(disks) == len(mounts) == 1 and mounts[0][2] == disks[0] + b"1" and now is not None:
            origins[mounts[0]] = min(origins.get(mounts[0], now), now)
    for phase, (storage, disks, mounts, now) in samples.items():
        block = reports[phase]
        media = section(block, b"Media and emulator").splitlines()
        kernel = block.rpartition(b"\n[Kernel device messages]\n")[2]
        if re.search(rb"^(?:\[ *[0-9.]+\] *)?usb 3-1: USB disconnect,", kernel, re.MULTILINE):
            events.add("internal reader disconnected")
        observations = []
        for token, label in (
            (b"Read-only FAT mount or identity check failed", "mount or identity check failed"),
            (b"Reader release unconfirmed", "release unconfirmed"),
            (b"Read-only reader mount released", "read-only mount released"),
            (b"Read-only loop verified. Reader writes zero before copy", "read-only loop verified"),
            (b"Reader writes zero after release", "zero backing writes at release"),
            (b"Reader zero-write check failed", "zero-write check failed"),
            (b"Reader isolation lost", "reader isolation lost"),
        ):
            if token in media:
                observations.append(label)
        if len(disks) == len(mounts) == 1 and mounts[0] in origins and now is not None:
            previous = mounts[0][2]
            if origins[mounts[0]] < now and previous != disks[0] + b"1":
                observations.append("previous reader mount still present after device change")
                if re.search(rb"^(?:\[ *[0-9.]+\] *)?Buffer I/O error on dev " + previous + rb",",
                             kernel, re.MULTILINE):
                    events.add("I/O error reported for the previous reader mount")
        if len(disks) == 1:
            # Linux 4.4 exposes 11 fields. Counters belong to the current
            # enumeration only and cannot prove the physical cartridge state.
            for suffix, kind in ((b"1", "partition"), (b"", "whole disk")):
                readings = write_samples(storage, disks[0] + suffix)
                if len(readings) == 1 and readings[0] is not None:
                    observations.append(f"{kind} counters show {write_summary(readings[0])}")
                else:
                    observations.append(f"{kind} counters unconfirmed")
                # An ambiguous report cannot clear a recorded nonzero reading.
                if any(item and any(item) for item in readings):
                    events.add("WARNING: reader write activity recorded. Pause cartridge tests. "
                               "Physical media changes are unconfirmed")
        roms = write_samples(storage, b"mmcblk0p6")
        if len(roms) == 1 and roms[0] and any(roms[0]):
            yield f"  ROMS ({phase}) counters show {write_summary(roms[0])}"
        if observations:
            yield f"  Reader ({phase}) " + ", ".join(observations)
    if events:
        yield "  " + ", ".join(sorted(events))


def write_samples(storage, node):
    prefix = b"/sys/class/block/" + node + b"/stat="
    samples = []
    for line in storage.splitlines():
        if line.startswith(prefix):
            fields = line[len(prefix):].split()
            if len(fields) == 11 and all(s.isdigit() and len(s) <= 20 for s in fields):
                samples.append((int(fields[4]), int(fields[6])))
            else:
                samples.append(None)
    return samples


def display_events(block):
    # A boot can contain several successful core changes and a later failure.
    # Keep probes in the same frontend launch and the same report snapshot.
    probes = failed = 0
    for line in block.splitlines():
        if line == b"[INFO] [Video]: Starting threaded video driver..":
            probes = failed = 0
        elif line == b"[INFO] [DRM]: Connector 0 has 0 modes.":
            probes += 1
        elif line == b"[ERROR] [KMS]: Couldn't find a suitable DRM device.":
            failed = probes
        elif line == b'[ERROR] Fatal error received in: "video_driver_init_internal()"':
            if failed:
                noun = "probe" if failed == 1 else "probes"
                yield f"{failed} DRM {noun} reported zero modes before video startup failed"
            probes = failed = 0
        elif line == b"[WARN] [DRM]: SQ HDMI retry: still unavailable after 10 waits.":
            yield "HDMI modes unavailable after 10 waits"
        elif line.startswith(b"[INFO] [DRM]: SQ HDMI retry: ready after "):
            match = re.fullmatch(rb"\[INFO\] \[DRM\]: SQ HDMI retry: ready after ([1-9]|10) waits\.", line)
            if match:
                count = int(match[1])
                yield f"HDMI modes returned after {count} x 100 ms"
                probes = failed = 0


# Accept only exact log paths for the original SQ diagnostics. Never print
# names supplied by the library or assume an unlabeled interval was a menu.
VIDEO_TESTS = {
    f'[INFO] [Runtime]: Saving runtime log file: "/userdata/retroarch/playlists/logs/{core}/{name}.lrtl".'.encode():
    f"{core} / {name}"
    for core, names in (
        ("SQ Check", ("SQ Hardware Check",)),
        ("mGBA", ("SQ Path",)), ("gpSP", ("SQ Path",)), ("VBA-M", ("SQ Path",)),
        ("Gambatte", ("SQ Panel GB", "SQ Panel GBC", "SQ Motion GB", "SQ Motion GBC")),
        ("FCEUmm", ("SQ Panel NES", "SQ Motion NES")),
        ("Snes9x 2005", ("SQ Panel SNES", "SQ Motion SNES")),
    )
    for name in names
}
VIDEO_COUNTS = re.compile(
    rb"\[INFO\] Threaded video stats: Frames pushed: ([0-9]{1,10}), Frames dropped: ([0-9]{1,10})\."
)


def video_runs(block):
    """Match one runtime record to one driver shutdown in a bounded log tail."""
    header = b"\n[Media and emulator]\n"
    if block.count(header) != 1:
        return
    tail = block.partition(header)[2].partition(b"\n[Kernel device messages]\n")[0]
    labels = []
    for line in tail.splitlines():
        if line.startswith((b"[INFO] [Video]: Starting threaded video driver",
                            b"[INFO] [Core]: Loading dynamic libretro core",
                            b"[Primary frontend video failure]", b"[Stock menu]")):
            labels.clear()
        elif line.startswith(b"[INFO] [Runtime]: Saving runtime log file"):
            labels.append(VIDEO_TESTS.get(line))
        elif line.startswith(b"[INFO] Threaded video stats"):
            label = labels[0] if len(labels) == 1 else None
            labels.clear()
            counts = VIDEO_COUNTS.fullmatch(line)
            if label and counts:
                pushed, dropped = map(int, counts.groups())
                if max(pushed, dropped) <= 0xffffffff and pushed + dropped > 0:
                    yield label, pushed, dropped


def video_evidence(reports, earlier_exit=None):
    # Logs are bounded and different phases can share a tail. Summing them
    # would count the same session twice. Keep their original order within each.
    snapshots = [(name, reports[name]) for name in PHASES if name in reports]
    if earlier_exit is not None:
        snapshots.insert(0, ("EXIT before RESET", earlier_exit))
    for phase, block in snapshots:
        for i, (label, pushed, dropped) in enumerate(video_runs(block), 1):
            share = dropped / (pushed + dropped)
            yield (f"  {phase} test {i}, {label}, pushed {pushed:,}, "
                   f"dropped {dropped:,} ({share:.2%} of submissions)")


def memory_evidence(reports, earlier_exit=None):
    """Keep each phase separate. Logs overlap and may have lost earlier lines."""
    labels = (b"MemAvailable", b"Shmem", b"AnonPages", b"Cached",
              b"SUnreclaim", b"CmaFree", b"SwapFree")
    samples = [(name, reports[name]) for name in PHASES if name in reports]
    if earlier_exit is not None:
        samples.append(("EXIT before RESET", earlier_exit))
    readings = []
    for phase, block in samples:
        stamp = uptime(block)
        if stamp is None or block.count(b"\n[Memory]\n") != 1:
            continue
        memory = block.partition(b"\n[Memory]\n")[2].partition(b"\n[")[0]
        values = []
        for key in labels:
            lines = [line for line in memory.splitlines() if line.startswith(key + b":")]
            if len(lines) == 1:
                match = re.fullmatch(key + rb":[ \t]+([0-9]{1,10})[ \t]+kB[ \t]*", lines[0])
                if match:
                    values.append(f"{key.decode()} {int(match[1])}")
        if not values:
            continue
        line = f"  {phase} at {stamp // 100}.{stamp % 100:02d} s, KiB " + ", ".join(values)
        video = block.partition(b"\n[Media and emulator]\n")[2]
        video = video.partition(b"\n[Kernel device messages]\n")[0]
        releases = video.splitlines().count(b"[INFO] [KMS]: SQ front buffers released.")
        if releases:
            line += f", display cleanup messages in this snapshot {releases}"
        readings.append((stamp, line))
    for _, line in sorted(readings):
        yield line


def clock_summary(block):
    """Never display arbitrary device strings or present an estimate as wall time."""
    platform = block.partition(b"\n[Platform]\n")[2].partition(b"\n[")[0]
    sources = re.findall(rb"^clock_source=(kernel|build|unset)$", platform, re.M)
    if len(sources) != 1:
        return None
    rtc = re.findall(rb"^rtc0=(present|absent)$", platform, re.M)
    label = "rtc0 " + rtc[0].decode() if len(rtc) == 1 else "rtc0 unknown"
    raw = re.findall(rb"^clock_boot_unix=([0-9]{1,10})$", platform, re.M)
    if len(raw) == 1 and int(raw[0]) < 31536000:
        label += ", booted in 1970"
    if sources[0] == b"kernel":
        return label + ", kernel time left unchanged"
    if sources[0] == b"unset":
        return label + ", clock unset. Order saves by contents and boot number."
    if b"\nclock_resume_failed=1\n" in platform + b"\n":
        return label + ", prior time restore failed. Check save contents."
    resumed = re.findall(rb"^clock_resumed_from=([0-9]{10})$", platform, re.M)
    origin = "last boot report" if len(resumed) == 1 else "firmware build"
    return label + f", estimated from {origin}. Time powered off is unknown."


def summarize(number, reports):
    # Phases can be out of order. For example, a launcher failure may generate
    # EXIT before the delayed LATE sample. Never borrow a phase from another boot.
    found = [phase for phase in PHASES if phase in reports]
    missing = [p for p in ("START", "READY", "LATE", "EXIT") if p not in reports]
    title = f"Boot {number} recorded " + ", ".join(found)
    if missing:
        title += " (missing " + ", ".join(missing) + ")"
    yield title
    data = b"\n".join(reports[p] for p in found)
    # Print only fixed phrases and strictly numeric fields. Titles, user paths,
    # USB names and arbitrary kernel messages stay in the private export.
    build = re.search(
        rb"^/etc/sq-build=SQ (universal|hardware|standard) ([0-9]{2}) RetroArch ([0-9.]{3,16})(?: USB Ethernet)? *$",
        data,
        re.MULTILINE,
    )
    if build:
        yield "  SQ {} {} ships RetroArch {}".format(
            *(part.decode() for part in build.groups())
        )
    clock = clock_summary(reports[found[0]]) if found else None
    if clock:
        yield "  Clock " + clock
    for phase in found:
        status = ethernet_summary(reports[phase])
        if status:
            yield f"  USB Ethernet ({phase}) {status}"
    display = []
    if re.search(
        rb"^/sys/class/drm/card\d+-HDMI-A-\d+/status=connected *$", data, re.MULTILINE
    ):
        display.append("HDMI connected")
    # The viewer can report a draw even if the monitor has not synced.
    # Use only the early snapshot for the boot splash and encoder state.
    start = reports.get("START", b"")
    for text, label in (
        (b"SQ Unleashed drawn on fb0", "SQ Unleashed framebuffer draw reported"),
        (b"Splash drawn, framebuffer activation unavailable", "splash activation unavailable"),
        (b"Splash skipped, no connected 32-bit framebuffer", "splash skipped"),
        (b"Splash viewer failed", "splash viewer failed"),
    ):
        if b"\nsplash.log\n" + text + b"\n" in start:
            display.append(label)
            break
    if b"\nsplash.log\n" in start:
        enabled = re.search(rb"^/sys/class/drm/card0-HDMI-A-1/enabled=(enabled|disabled) *$",
                            start, re.MULTILINE)
        if enabled:
            display.append("startup HDMI " + enabled[1].decode("ascii"))
    # Only the launch handoff knows how much of the target was spent
    # preparing the card. This is the requested sleep, not monitor time.
    hold = re.search(
        rb"^SQ splash hold ([012]\.[0-9]{2}|3\.00) seconds$",
        reports.get("READY", b""), re.MULTILINE,
    )
    if hold:
        display.append("splash hold requested " + hold[1].decode("ascii") + " s")
    elif b"SQ splash handoff without extra delay" in reports.get("READY", b""):
        display.append("splash needed no extra delay")
    failures = max(
        block.lower().count(b"failed to get edid") for block in reports.values()
    )
    if failures:
        noun = "error" if failures == 1 else "errors"
        display.append(f"{failures} EDID {noun} in one snapshot")
    if b"[DRM]: SQ HDMI route:" in data:
        display.append("SQ HDMI route selected")
    if b"Couldn't find DRM encoder" in data:
        display.append("no matching DRM encoder")
    if b'Fatal error received in: "video_driver_init_internal()"' in data:
        display.append("video startup failed")
    if (
        b"\n[Primary frontend video failure]\n" in data
        or b"Opening the stock 1.7.4 menu once." in data
    ):
        display.append("stock 1.7.4 recovery attempted")
    if display:
        yield "  " + ", ".join(display)
    for phase in found:
        events = sorted(set(display_events(reports[phase])))
        if events:
            yield f"  Display ({phase}) " + ", ".join(events)
    if b"Core session exited 139. Requesting a fresh menu once." in data:
        yield "  Core session exit 139, fresh menu requested"
    labels = []
    earlier = b"Earlier first-boot result. No new setup attempted." in data
    if earlier:
        labels.append("setup skipped after earlier attempt")
    for token, label in (
        (b"ROMS: verified read-only FAT", "ROMS mounted read-only"),
        (b"ROMS unavailable. Using local userdata.", "local storage selected"),
        (
            b"SQ card setup stopped:",
            "previous setup stopped" if earlier else "setup stopped",
        ),
        (
            b"Expanded ROMS to ",
            "previous expansion recorded" if earlier else "expansion recorded",
        ),
        (b"unexpected GPT or readback mismatch", "GPT or readback mismatch"),
        (
            b"cold boot required",
            "earlier cold boot request" if earlier else "cold boot requested",
        ),
        (
            b"Saved SQBOOT.IMG 8388608 bytes " + sq_boot.BOOT_SHA.encode(),
            "kernel backup saved",
        ),
        (
            b"Existing SQBOOT.IMG verified " + sq_boot.BOOT_SHA.encode(),
            "kernel backup verified",
        ),
        (b"Existing boot copy differs.", "kernel backup mismatch"),
        (b"\nsync.failed\n", "save sync failed"),
    ):
        if token in data:
            labels.append(label)
    if labels:
        yield "  " + ", ".join(labels)
    warnings = sd_warnings(reports)
    if warnings:
        yield "  " + ", ".join(warnings) + ". Preserve the card before further use."
    devices = []
    # A slow dumper can enumerate long after the launcher's initial probe.
    # Require the physical route. An arbitrary external sda1 does not qualify.
    reader = READER_PART.search(data)
    if b"No disk at the internal reader path" in data:
        devices.append("initial reader probe found no disk")
    if reader:
        devices.append("internal reader partition detected")
    if b"Verified late cartridge backup" in data:
        devices.append("late cartridge backup verified")
    if b"Empty untitled cartridge entry" in data:
        devices.append("empty untitled reader entry")
    if b"Verified untitled cartridge backup. Menu only." in data:
        devices.append("untitled cartridge archived, automatic launch skipped")
    if b"Untitled cartridge backup declined" in data:
        devices.append("untitled cartridge backup declined")
    if b"Verified cartridge loader backup. Menu only." in data:
        devices.append("cartridge loader archived, automatic launch skipped")
    reset = reports.get("RESET", b"")
    if (b"Verified cartridge loader backup. Menu only." in reset
            and b"Reader release unconfirmed" not in reset):
        devices.append("RESET verified loader and returned to menu")
    if b"No supported nonempty cartridge ROM visible" in data:
        devices.append("no supported game visible")
    for token, label in (
        (b"Bus=0003 Vendor=1209 Product=000c", "SQ Pad 1209:000c"),
        (b"Bus=0003 Vendor=2e24 Product=486a", "SQ Pad 2e24:486a"),
        (b"Read-only reader mount verified", "reader mounted read-only"),
        (b"Verified local cartridge copy", "local cartridge copy selected"),
        (b"/tmp/alsa_device.cfg=hdmi", "HDMI audio configured"),
    ):
        if token in data:
            devices.append(label)
    if devices:
        yield "  " + ", ".join(devices)
    yield from reader_findings(reports)
    status = re.search(
        rb"^exited\n([0-9]{1,3})$", reports.get("EXIT", b""), re.MULTILINE
    )
    if status:
        exited_at, reset_at = uptime(reports["EXIT"]), uptime(reset)
        earlier = exited_at is not None and reset_at is not None and exited_at < reset_at
        suffix = " before RESET. Final exit unconfirmed." if earlier else ""
        yield f"  Frontend exit code {int(status[1])}{suffix}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="report directory containing SHA256SUMS.txt"
    )
    parser.add_argument(
        "--test-saves", action="store_true",
        help="verify present SQ diagnostics in the card's --with-library export",
    )
    backup = parser.add_mutually_exclusive_group()
    backup.add_argument(
        "--check-userdata", action="store_true",
        help="reopen the saved userdata volume in memory and compare its reports and library",
    )
    backup.add_argument(
        "--userdata-from", type=Path, metavar="FOLDER",
        help="compare a separate userdata backup directory, including the older SQ 02–10 format",
    )
    parser.add_argument(
        "--check-archives", action="store_true",
        help="verify stored ROM and cartridge save copies against the local library and reports",
    )
    parser.add_argument(
        "--memory", action="store_true",
        help="show memory counters and display cleanup messages per snapshot, ordered by uptime",
    )
    parser.add_argument(
        "--video", action="store_true",
        help="show threaded video submissions for identifiable SQ tests in each log tail",
    )
    parser.add_argument(
        "--compare-ssh", action="append", type=Path, default=[], metavar="FOLDER",
        help="match one final SSH export against this card export, repeat for each boot",
    )
    parser.add_argument(
        "--reset-snapshot", action="append", type=Path, default=[], metavar="FOLDER",
        help="also check an interim SSH export from just after RESET and show earlier display events",
    )
    args = parser.parse_args()
    try:
        boots = read_export(args.directory)
        matched = compare_ssh(boots, args.compare_ssh)
        previous = reset_evidence(boots, args.reset_snapshot)
        saves = diagnostic_saves(args.directory) if args.test_saves else []
        archives = archive_evidence(args.directory, boots) if args.check_archives else None
        userdata = None
        if args.check_userdata or args.userdata_from:
            userdata = userdata_evidence(args.directory, boots, args.userdata_from)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Report review failed. {error}\n")
    for number in sorted(boots):
        if number in matched:
            count = matched[number]
            print(f"Boot {number} matched the SSH export byte for byte "
                  f"({count} report{'s' if count != 1 else ''}).")
        for line in summarize(number, boots[number]):
            print(line)
        if number in previous:
            print("  Earlier EXIT preserved separately. All other RESET snapshot phases matched.")
            for event in sorted(set(display_events(previous[number]))):
                print("  Display (before RESET) " + event)
        if args.memory:
            for line in memory_evidence(boots[number], previous.get(number)):
                print(line)
        if args.video:
            rows = list(video_evidence(boots[number], previous.get(number)))
            if rows:
                print("  Video thread counts. Snapshots may overlap. HDMI frame rate is unmeasured.")
                for line in rows:
                    print(line)
            else:
                print("  No complete SQ test video counts in the retained log tails.")
    if userdata:
        print(userdata)
    if archives:
        print(archives)
    if saves:
        print("Verified diagnostic files at card readback")
        for result in saves:
            print("  " + result)
    print("Verify picture, sound and controls on the console.")


if __name__ == "__main__":
    main()
