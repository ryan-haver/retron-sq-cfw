"""Regular-file RetroN SQ image assembly, verification and offline SD layout planning.

The boot chain and geometry are shared with the project's stock recovery work.
Only the Windows front end uses a device. This module never opens one.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import stat
import struct
import sys
import uuid
import zlib
from pathlib import Path

SECTOR = 512
SECTORS = 560000
SIZE = SECTOR * SECTORS
IMAGE_NAME = "retron_sq_cfw_v3.8.48_monolithic.img"
DISK_GUID = uuid.UUID("e180af36-4b41-4757-bd10-a6fb1bda96ae")
ROOT_GUID = uuid.UUID("614e0000-0000-4b53-8000-1d28000054a9")
LINUX = uuid.UUID("0fc63daf-8483-4772-8e79-3d69d8477de4")
BASIC = uuid.UUID("ebd0a0a2-b9e5-4433-87c0-68b6b72699c7")
PARTITIONS = {
    "uboot": (8192, 16383),
    "trust": (16384, 22527),
    "boot": (22528, 38911),
    "rootfs": (38912, 116735),
    "userdata": (116736, 423966),
    "ROMS": (425984, SECTORS - 34),
}
REGIONS = {"idbloader": (64, PARTITIONS["uboot"][0] - 1), **PARTITIONS}
STOCK = {
    "idbloader": (
        "rockdev/idbloader-original.img",
        131072,
        "646acecf52e4b8fbf3a7fbdc8aa0cbd8166f0ca94536d8aa13ded0e5ef17d6b2",
    ),
    "uboot": (
        "firmware/uboot.img",
        4194304,
        "ce109d3cce9c1e11cbc3fa55bac0703ac749fb8a4ad05c0551b092403ffbd9c7",
    ),
    "trust": (
        "firmware/trust.img",
        3145728,
        "f21ddb9782d9b4e3fe9b099b63a9576d7d28b25156fc9ae973f51801ed85ebdc",
    ),
    "boot": (
        "firmware/boot-stock.img",
        8388608,
        "f911da5413e67f5bf23b0c796ccb97bdf4a09d4c7a040bb246ab4ad18ba9d469",
    ),
    "rootfs": (
        "retron-sq-stock-extracted/partitions/rootfs.img",
        39845888,
        "10035e55e6defac5d184c2634970dc04248cdc5a37941e2fd78f7278489de392",
    ),
    "userdata": (
        "retron-sq-stock-extracted/partitions/userdata.img",
        68157440,
        "e7cc8d2f53de0e2b4202c8a71e58322fff8198d50e0dcc443db79f32d986bb7b",
    ),
}
BOOT_CHAIN = ("idbloader", "uboot", "trust", "boot")
CHUNK = 1024 * 1024
MIN_ROOTFS = 10 * CHUNK


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path):
    path = Path(path)
    require(stat.S_ISREG(path.lstat().st_mode), f"expected a regular file: {path}")
    return path


def chunks(stream, length):
    while length:
        data = stream.read(min(CHUNK, length))
        require(data, "unexpected end of input")
        length -= len(data)
        yield data


def hash_region(stream, offset, length):
    stream.seek(offset)
    digest = hashlib.sha256()
    for block in chunks(stream, length):
        digest.update(block)
    return digest.hexdigest()


def digest(path):
    with regular(path).open("rb") as stream:
        return hash_region(stream, 0, os.fstat(stream.fileno()).st_size)


def offset(name):
    return REGIONS[name][0] * SECTOR


def capacity(name):
    first, last = REGIONS[name]
    return (last - first + 1) * SECTOR


# Whole MiB only. The compact table leaves a fraction of a MiB at the end
# of userdata. Both the filesystem creator and the installer use this value.
USERDATA_KIB = (capacity("userdata") // (1024 * 1024)) * 1024


def verify_stock(root):
    result = {}
    for name, (filename, size, expected) in STOCK.items():
        file = regular(Path(root) / filename)
        require(
            file.stat().st_size == size and digest(file) == expected,
            f"wrong stock {name} size or SHA256: {file}",
        )
        result[name] = file
    return result


def extract_stock(source, output):
    """Accept only the pinned stock components. Never extract onto previous work."""
    with regular(source).open("rb") as stream:
        for name, (_, length, expected) in STOCK.items():
            require(
                hash_region(stream, offset(name), length) == expected,
                f"stock {name} SHA256 mismatch",
            )
        output.mkdir(parents=True, exist_ok=False)
        for name, (filename, length, _) in STOCK.items():
            target = output / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            stream.seek(offset(name))
            with target.open("xb") as dest:
                for block in chunks(stream, length):
                    dest.write(block)
    verify_stock(output)


def partition_guid(name):
    return ROOT_GUID if name == "rootfs" else uuid.uuid5(DISK_GUID, name)


def layout(size=SIZE, *, relocated_compact=False):
    """Compute the expected SQ tables, including the compact card seen on hardware.

    In the intermediate layout only the GPT headers have been relocated.
    The protective MBR, all six entries and the original backup are unchanged.
    Normal assembly and installation always use the fully sized form.
    """
    sectors, remainder = divmod(size, SECTOR)
    require(not remainder and SIZE <= size < 2**40, "invalid 512-byte target geometry")
    if relocated_compact:
        require(size >= 2**30, "unexpected relocated SQ disk size")
    partition_sectors = SECTORS if relocated_compact else sectors
    entries = bytearray(128 * 128)
    parts = []
    for index, (name, (first, last)) in enumerate(PARTITIONS.items()):
        if name == "ROMS":
            last = partition_sectors - 34
        kind = BASIC if name == "ROMS" else LINUX
        guid = partition_guid(name)
        struct.pack_into(
            "<16s16sQQQ72s",
            entries,
            index * 128,
            kind.bytes_le,
            guid.bytes_le,
            first,
            last,
            0,
            name.encode("utf-16le"),
        )
        parts.append(
            {
                "number": index + 1,
                "name": name,
                "offset": first * SECTOR,
                "size": (last - first + 1) * SECTOR,
                "guid": str(guid),
                "type": str(kind),
            }
        )

    def header(current, other, array):
        sector = bytearray(SECTOR)
        struct.pack_into(
            "<8sIIIIQQQQ16sQIII",
            sector,
            0,
            b"EFI PART",
            65536,
            92,
            0,
            0,
            current,
            other,
            34,
            sectors - 34,
            DISK_GUID.bytes_le,
            array,
            128,
            128,
            zlib.crc32(entries),
        )
        struct.pack_into("<I", sector, 16, zlib.crc32(sector[:92]))
        return sector

    mbr = bytearray(SECTOR)
    struct.pack_into("<B3sB3sII", mbr, 446, 0, b"\0\2\0", 0xEE, b"\xff" * 3, 1, partition_sectors - 1)
    mbr[510:] = b"\x55\xaa"
    primary = mbr + header(1, sectors - 1, 2) + entries
    backup = entries + header(sectors - 1, 1, sectors - 33)
    return primary, backup, parts


def check_filesystems(stream, root_length, userdata_length):
    stream.seek(offset("rootfs"))
    sb = stream.read(96)
    require(
        sb[:4] == b"hsqs"
        and struct.unpack_from("<H", sb, 20)[0] == 1
        and struct.unpack_from("<I", sb, 12)[0] == 131072
        and struct.unpack_from("<H", sb, 28)[0] == 4,
        "expected gzip SquashFS 4 with 128 KiB blocks",
    )
    used = struct.unpack_from("<Q", sb, 40)[0]
    require(MIN_ROOTFS <= used <= root_length, "invalid SquashFS size")
    stream.seek(offset("userdata") + 1024)
    sb = stream.read(256)
    blocks = struct.unpack_from("<I", sb, 4)[0]
    log_block = struct.unpack_from("<I", sb, 24)[0]
    compat, incompat, ro_compat = struct.unpack_from("<III", sb, 92)
    require(
        sb[56:58] == b"\x53\xef"
        and sb[120:136].rstrip(b"\0") == b"userdata"
        and not compat & ~0x38
        and not incompat & ~2
        and not ro_compat & ~7,
        "expected labelled ext2 userdata without a journal or ext4 features",
    )
    require(struct.unpack_from("<H", sb, 58)[0] == 1, "unclean ext2 userdata")
    require(
        log_block == 0 and blocks == USERDATA_KIB and blocks * 1024 <= userdata_length,
        "invalid ext2 size",
    )


def audit(path, payloads=None):
    """Compare canonical tables including CRCs and verify the *packed* payloads."""
    require(regular(path).stat().st_size == SIZE, f"expected exactly {SIZE} bytes")
    primary, backup, _ = layout()
    with path.open("rb") as stream:
        require(stream.read(len(primary)) == primary, "primary GPT or protective MBR mismatch")
        stream.seek(-len(backup), os.SEEK_END)
        require(stream.read(len(backup)) == backup, "backup GPT mismatch")
        for name in BOOT_CHAIN:
            _, size, expected = STOCK[name]
            require(
                hash_region(stream, offset(name), size) == expected,
                f"stock {name} mismatch in image",
            )
        if payloads is not None:
            require(set(payloads) == set(STOCK), "incomplete component record")
            for name, (length, expected) in payloads.items():
                require(
                    type(length) is int and 0 < length <= capacity(name), f"invalid {name} extent"
                )
                require(
                    hash_region(stream, offset(name), length) == expected,
                    f"packed {name} does not match input",
                )
        check_filesystems(
            stream, *(payloads[n][0] if payloads else capacity(n) for n in ("rootfs", "userdata"))
        )
        stream.seek(offset("ROMS"))
        for chunk in chunks(stream, capacity("ROMS")):
            require(chunk.count(0) == len(chunk), "ROMS placeholder must be empty")
        return hash_region(stream, 0, SIZE)


def assemble(payloads, path):
    """Write a new, unpublished candidate only after *every* region passes."""
    require(set(payloads) == set(STOCK), "expected exactly six input files")
    manifest = {}
    for name, file in payloads.items():
        size = regular(file).stat().st_size
        require(0 < size <= capacity(name), f"{name} empty or exceeds region")
        if name == "rootfs":
            require(size >= MIN_ROOTFS, "rootfs too small")
        manifest[name] = (size, digest(file))
        if name in BOOT_CHAIN:
            require(manifest[name] == STOCK[name][1:], f"wrong stock {name}")
    primary, backup, _ = layout()
    with path.open("xb") as out:
        out.write(primary)
        out.seek(SIZE - len(backup))
        out.write(backup)
        for name, file in payloads.items():
            out.seek(offset(name))
            with regular(file).open("rb") as src:
                for chunk in chunks(src, manifest[name][0]):
                    out.write(chunk)
                require(not src.read(1), f"{name} grew while copying")
        out.flush()
        os.fsync(out.fileno())
    return audit(path, manifest)


def verify(path, expected=None, *, require_universal=False):
    if not expected:
        sidecar = regular(str(path) + ".sha256")
        require(sidecar.stat().st_size <= 512, "invalid SHA256 sidecar")
        line = sidecar.read_text(encoding="ascii").rstrip("\r\n")
        expected, _, filename = line.partition("  ")
        require(filename == path.name, "SHA256 sidecar names another file")
    require(re.fullmatch("[0-9a-fA-F]{64}", expected), "expected a SHA256 digest")
    metadata = Path(str(path) + ".json")
    components = None
    if require_universal:
        require(os.path.lexists(metadata), "console setup requires the Universal build record")
    if os.path.lexists(metadata):
        require(regular(metadata).stat().st_size <= CHUNK, "oversized build record")
        record = json.loads(metadata.read_text(encoding="utf-8"))
        require(
            isinstance(record, dict)
            and record.get("sha256") == expected.lower()
            and record.get("bytes") == SIZE
            and isinstance(record.get("components"), dict),
            "build record does not match image checksum or size",
        )
        if require_universal:
            objects = record.get("arm_objects")
            require(
                record.get("edition") == "universal"
                and isinstance(objects, dict)
                and isinstance(objects.get("/usr/bin/sq-provision"), str)
                and re.fullmatch("[0-9a-f]{64}", objects["/usr/bin/sq-provision"]),
                "console setup requires a Universal image with the first-boot program",
            )
        components = {}
        for name, info in record["components"].items():
            require(isinstance(info, dict), f"invalid {name} build record")
            components[name] = (info.get("bytes"), info.get("sha256"))
            if name in BOOT_CHAIN:
                require(components[name] == STOCK[name][1:], f"wrong stock {name} record")
    actual = audit(path, components)
    require(actual == expected.lower(), "image SHA256 mismatch")
    return actual


def flash_plan(path, size, expected=None, *, require_universal=False):
    """A host tool writes these tables around the unchanged, verified body."""
    primary, backup, parts = layout(size)
    result = {
        "sha256": verify(path, expected, require_universal=require_universal),
        "imageBytes": SIZE,
        "targetBytes": size,
        "partitions": parts,
        "primary": base64.b64encode(primary).decode(),
        "backup": base64.b64encode(backup).decode(),
    }
    with path.open("rb") as source:
        result["bodySha256"] = hash_region(source, len(primary), SIZE - len(primary) - len(backup))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    stock = commands.add_parser("check-stock")
    stock.add_argument("directory", type=Path)
    extract = commands.add_parser("extract-stock")
    extract.add_argument("image", type=Path)
    extract.add_argument("directory", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("image", type=Path)
    check.add_argument("--sha256", help="expected digest instead of the .sha256 sidecar")
    check.add_argument("--target-bytes", type=int, help="return a Windows flash plan as JSON")
    check.add_argument("--require-universal", action="store_true",
                       help="require the matching Universal manifest and provisioner entry")
    args = parser.parse_args()
    if args.action == "check-stock":
        verify_stock(args.directory)
        print("All six stock inputs verified.")
    elif args.action == "extract-stock":
        extract_stock(args.image, args.directory)
        print(f"Verified stock inputs extracted to {args.directory}")
    elif args.target_bytes is not None:
        print(json.dumps(flash_plan(args.image, args.target_bytes, args.sha256,
                                    require_universal=args.require_universal)))
    else:
        result = verify(args.image, args.sha256, require_universal=args.require_universal)
        print(f"{result}  {args.image.name}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, struct.error) as exc:
        sys.exit(f"Image validation failed: {exc}")
