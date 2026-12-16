#!/usr/bin/env python3
"""Exercise the real verifier on a private, disposable copy of a local build."""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/build"))
import release_image as image


def reject(path, message):
    try:
        image.verify(path)
    except ValueError as exc:
        image.require(message in str(exc), f"unexpected failure: {exc}")
        print("Rejected", message)
        return
    raise ValueError("unexpectedly accepted damaged fixture")


def check(original, folder):
    checksum = image.verify(original)
    path = folder / original.name
    shutil.copyfile(original, path)
    sidecar = Path(str(path) + ".sha256")
    sidecar.write_text(f"{checksum}  {path.name}\n", encoding="ascii")
    metadata = Path(str(path) + ".json")
    record = json.loads(image.regular(str(original) + ".json").read_text(encoding="utf-8"))
    # Verify structural checks even without the optional JSON component manifest.
    for location, message in (
        (512, "primary GPT"),
        (image.SIZE - 512, "backup GPT"),
        (image.offset("idbloader"), "stock idbloader"),
        (image.offset("boot") + 1024, "stock boot"),
        (image.offset("rootfs"), "gzip SquashFS"),
        (image.offset("userdata") + 1024 + 4, "invalid ext2 size"),
        (image.offset("userdata") + 1024 + 58, "unclean ext2"),
        (image.offset("userdata") + 1024 + 56, "expected labelled ext2"),
        (image.offset("ROMS") + 512, "ROMS placeholder"),
        (image.offset("rootfs") + 8192, "image SHA256"),
    ):
        with path.open("r+b") as stream:
            stream.seek(location)
            byte = stream.read(1)
            stream.seek(location)
            stream.write(bytes([byte[0] ^ 1]))
        reject(path, message)
        with path.open("r+b") as stream:
            stream.seek(location)
            stream.write(byte)
    metadata.write_text(json.dumps(record))
    image.require(image.verify(path) == checksum, "copy no longer matches")
    record["components"]["userdata"]["sha256"] = "0" * 64
    metadata.write_text(json.dumps(record))
    reject(path, "packed userdata")
    record["components"]["userdata"]["bytes"] = -1
    metadata.write_text(json.dumps(record))
    reject(path, "invalid userdata extent")
    record["components"].pop("rootfs")
    metadata.write_text(json.dumps(record))
    reject(path, "incomplete component")
    image.require(image.verify(original) == checksum, "source changed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="retron-corruption-") as directory:
        check(arguments.image, Path(directory))
    print("13 damaged fixtures rejected. Original checksum unchanged.")
