"""Extract the verified SQ kernel, kernel configuration and board device tree."""

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "build"))
from release_image import STOCK, require

_, BOOT_BYTES, BOOT_SHA = STOCK["boot"]
KERNEL_PARTS = {
    "zImage": "ef7a4ce8608b6b355207c7ce2c7195581a63cdf4f4381d9437b445ddb8998b90",
    "Image": "17a6fceba05bb3faa9e260150d338dcad386e017a4de591c430ec7a1db4ea9f9",
    "kernel.config": "920c3f787e57bf1449b59d7f595973e1ba1d15088aa9855d61f5a2f4cb654bd3",
    "rk-kernel.dtb": "bd2622d5cc70cc13c622654bc83a77f6573f15a7000507155eb7b70ebccb6c32",
}


def checked_boot(data):
    require(
        len(data) == BOOT_BYTES and hashlib.sha256(data).hexdigest() == BOOT_SHA,
        "boot partition differs from the pinned SQ release",
    )
    return data


def extract(data):
    """Read the legacy Android container and its Rockchip RSCE directory."""
    checked_boot(data)
    require(data[:8] == b"ANDROID!", "missing boot header")
    kernel_size, _, ramdisk_size, _, resource_size, _, _, page = struct.unpack_from(
        "<8I", data, 8
    )
    require(page == 2048 and not ramdisk_size, "unexpected boot layout")
    zimage = data[page : page + kernel_size]
    require(
        struct.unpack_from("<3I", zimage, 36) == (0x016F2818, 0, kernel_size),
        "invalid 32-bit ARM zImage",
    )
    image = zlib.decompress(zimage[zimage.index(b"\x1f\x8b\x08") :], 31)
    config_start = image.index(b"IKCFG_ST") + 8
    config = zlib.decompress(
        image[config_start : image.index(b"IKCFG_ED", config_start)], 31
    )
    resources = page + (kernel_size + page - 1) // page * page
    raw = data[resources : resources + resource_size]
    require(raw[:4] == b"RSCE" and raw[8:11] == b"\1\1\1", "unexpected Rockchip header")
    count = struct.unpack_from("<I", raw, 12)[0]
    require(1 <= count <= 32, "invalid resource count")
    dtb = None
    for index in range(1, count + 1):
        entry = raw[index * 512 : (index + 1) * 512]
        require(entry[:4] == b"ENTR", "bad resource record")
        if entry[4:260].split(b"\0", 1)[0] == b"rk-kernel.dtb":
            sector, length = struct.unpack_from("<2I", entry, 260)
            require(
                dtb is None and sector > count and sector * 512 + length <= len(raw),
                "invalid board resource",
            )
            dtb = raw[sector * 512 : sector * 512 + length]
    require(
        dtb and struct.unpack_from(">2I", dtb) == (0xD00DFEED, len(dtb)),
        "invalid device tree",
    )
    parts = {
        "zImage": zimage,
        "Image": image,
        "kernel.config": config,
        "rk-kernel.dtb": dtb,
    }
    for key, body in parts.items():
        require(
            hashlib.sha256(body).hexdigest() == KERNEL_PARTS[key], "unexpected " + key
        )
    return parts


def save_parts(raw, folder, *, source, include_boot=False):
    parts = extract(raw)
    if include_boot:
        parts["boot.img"] = raw
    release = re.search(rb"Linux version ([^ ]+) ", parts["Image"])
    require(release, "missing Linux version")
    manifest = {
        "source": source,
        "boot_sha256": BOOT_SHA,
        "linux": release[1].decode("ascii"),
        "files": {
            name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for name, data in parts.items()
        },
    }
    folder.mkdir(exist_ok=False, parents=True)
    for name, data in parts.items():
        with (folder / name).open("xb") as out:
            out.write(data)
    with (folder / "manifest.json").open("x", encoding="ascii", newline="\n") as out:
        json.dump(manifest, out, indent=2, sort_keys=True)
        out.write("\n")
    print("Verified Linux", manifest["linux"], "and board tree in", folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("boot", type=Path, help="8 MiB SQ boot partition file")
    parser.add_argument(
        "--output", type=Path, required=True, help="new private output folder"
    )
    args = parser.parse_args()
    try:
        require(
            args.boot.is_file()
            and not args.boot.is_symlink()
            and args.boot.stat().st_size == BOOT_BYTES,
            "expected a regular SQ boot image",
        )
        save_parts(args.boot.read_bytes(), args.output, source=args.boot.name)
    except (ValueError, OSError, struct.error, zlib.error) as exc:
        parser.exit(1, f"Extraction failed. {exc}\n")
