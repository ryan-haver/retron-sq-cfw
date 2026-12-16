"""Recover a small SQ ext2 fixture from gzip without opening any drive."""
import gzip
import hashlib
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/device"))
import read_sq_reports as reader
import review_sq_reports as review

BLOCK = reader.BLOCK
BLOCKS = 33
READY = reader.HEADER + b"boot=1\nphase=READY\n\n[end]\n"
SAVE = b"original saved progress"


def volume():
    """One allocation group with SQREPORT and one ordinary local save."""
    image = bytearray(BLOCKS * BLOCK)

    def node(ino, block, content, directory=False):
        pos = 5 * BLOCK + (ino - 1) * 128
        struct.pack_into("<HHI", image, pos, 0o40755 if directory else 0o100644, 0, len(content))
        struct.pack_into("<I", image, pos + 40, block)
        image[block * BLOCK:block * BLOCK + len(content)] = content

    def folder(ino, block, entries):
        data = bytearray(BLOCK)
        pos = 0
        for n, (child, name) in enumerate(entries):
            size = (8 + len(name) + 3) & ~3 if n + 1 < len(entries) else BLOCK - pos
            struct.pack_into("<IHB", data, pos, child, size, len(name))
            data[pos + 8:pos + 8 + len(name)] = name
            pos += size
        node(ino, block, data, True)

    struct.pack_into("<11I", image, BLOCK, 16, BLOCKS, 0, 20, 1, 1, 0, 0, 32, 32, 16)
    struct.pack_into("<HH", image, BLOCK + 56, 0xef53, 1)
    struct.pack_into("<H", image, BLOCK + 88, 128)
    struct.pack_into("<I", image, BLOCK + 96, 2)
    image[BLOCK + 120:BLOCK + 128] = b"userdata"
    struct.pack_into("<IIIHH", image, 2 * BLOCK, 3, 4, 5, 20, 1)
    struct.pack_into("<I", image, 3 * BLOCK, 0xfff)
    struct.pack_into("<H", image, 4 * BLOCK, 0x7fff)
    folder(2, 7, [(11, b"SQREPORT"), (14, b"saves")])
    folder(11, 8, [(12, b"FORMAT.TXT"), (13, b"B1READY.TXT")])
    node(12, 9, b"RetroN SQ reports v1\n")
    node(13, 10, READY)
    folder(14, 11, [(15, b"sample.srm")])
    node(15, 12, SAVE)
    return image


class UserdataBackup(unittest.TestCase):
    def setUp(self):
        for module in (review, reader):
            override = patch.object(module, "USERDATA_KIB", BLOCKS)
            override.start()
            self.addCleanup(override.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.backup = self.root / "userdata"
        self.backup.mkdir()
        self.library = self.root / "library"
        self.raw = volume()
        self.boots = {1: {"READY": READY}}
        self.prepare(self.raw)

    def prepare(self, unpacked, packed=None, **overrides):
        if packed is None:
            packed = gzip.compress(unpacked)
        meta = dict(file="userdata.ext2.gz", userdata_bytes=len(self.raw),
                    userdata_sha256=hashlib.sha256(unpacked).hexdigest(),
                    compressed_bytes=len(packed), compressed_sha256=hashlib.sha256(packed).hexdigest(),
                    ext2_state=1)
        meta.update(overrides)
        (self.backup / "userdata.ext2.gz").write_bytes(packed)
        (self.backup / "manifest.json").write_text(json.dumps(meta))

    def verify(self):
        return review.userdata_evidence(self.root, self.boots)

    def test_card_to_backup_round_trip_without_a_drive(self):
        """Exercise both GPT checks and the complete export path on Windows too."""
        class Media:
            def __init__(self, size, raw):
                primary, backup, _ = reader.layout(size)
                self.parts = {0: primary, reader.offset("userdata"): raw, size - len(backup): backup}

            def seek(self, pos):
                self.pos = pos

            def read(self, size):
                for start, data in self.parts.items():
                    if start <= self.pos and self.pos + size <= start + len(data):
                        pos = self.pos - start
                        self.pos += size
                        return data[pos:pos + size]
                raise AssertionError("unexpected read outside GPTs and userdata")

        for size in (reader.SIZE, 15634268160):
            medium = Media(size, self.raw)
            device = reader.Reports(medium)
            out = self.root / str(size)
            with redirect_stdout(io.StringIO()):
                reader.export(device.collect(), out)
                reader.export_userdata(device, out / "userdata")
                reader.export_library(device, out / "library")
            self.assertEqual(review.read_export(out), self.boots)
            self.assertIn("matching library files 1", review.userdata_evidence(out, self.boots))
            last = max(medium.parts)
            medium.parts[last] = bytes(len(medium.parts[last]))
            with self.assertRaisesRegex(ValueError, "backup SQ partition"):
                reader.Reports(medium)

    def test_restore_with_and_without_library(self):
        self.assertIn("no separate library", self.verify())
        reader.export_library(reader.Reports.from_backup(io.BytesIO(self.raw)), self.library)
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertIn("matching library files 1", self.verify())
        self.assertEqual(files, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        # The physical card reader must still insist on the real disk headers.
        with self.assertRaisesRegex(ValueError, "disk length"):
            reader.Reports(io.BytesIO(self.raw))
        with self.assertRaisesRegex(ValueError, "backup size"):
            reader.Reports.from_backup(io.BytesIO(self.raw + b"x"))

    def test_reject_foreign_reports_and_modified_library(self):
        self.boots[1]["EXIT"] = READY.replace(b"READY", b"EXIT")
        with self.assertRaisesRegex(ValueError, "reports disagree"):
            self.verify()
        del self.boots[1]["EXIT"]
        reader.export_library(reader.Reports.from_backup(io.BytesIO(self.raw)), self.library)
        (self.library / "saves/sample.srm").write_bytes(b"x" * len(SAVE))
        with self.assertRaisesRegex(ValueError, "library file disagree"):
            self.verify()
        meta = self.library / "manifest.json"
        record = json.loads(meta.read_text())[0]
        for entries in ([], [record, record], [dict(record, path="../other.srm")],
                        [dict(record, sha256="0"*64)], [dict(record, bytes=True)]):
            meta.write_text(json.dumps(entries))
            with self.assertRaisesRegex(ValueError, "library"):
                self.verify()

    def test_reject_wrong_manifest_and_gzip(self):
        for key, value in (("file", "../other.gz"), ("compressed_bytes", -1),
                           ("userdata_bytes", True), ("compressed_sha256", "0"*64),
                           ("userdata_sha256", "0"*64), ("ext2_state", 2)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.prepare(self.raw, **{key: value})
                self.verify()
        for data in (b"bad", gzip.compress(self.raw)[:-1], gzip.compress(self.raw[:-1]),
                     gzip.compress(self.raw) + gzip.compress(b"extra")):
            self.prepare(self.raw, packed=data)
            with self.assertRaises(ValueError):
                self.verify()

    def test_earlier_backups_use_explicit_folder_and_exact_offset(self):
        path = self.backup / "manifest.json"
        meta = json.loads(path.read_text())
        meta["userdata.ext2.gz"] = meta.pop("compressed_sha256")
        meta.pop("ext2_state")
        meta.pop("file")
        meta["userdata_offset"] = reader.offset("userdata")
        path.write_text(json.dumps(meta))
        with self.assertRaises(ValueError):
            self.verify()
        self.assertIn("marked clean", review.userdata_evidence(self.root, self.boots, self.backup))
        for key, value in (("userdata_offset", 0), ("compressed_sha256", "0"*64),
                           ("userdata.ext2.gz", "0"*64), ("ext2_state", 1)):
            path.write_text(json.dumps({**meta, key: value}))
            with self.subTest(key=key), self.assertRaises(ValueError):
                review.userdata_evidence(self.root, self.boots, self.backup)

    def test_reject_mismatched_ext2_counts_even_with_new_hashes(self):
        for pos in (BLOCK + 12, BLOCK + 16, BLOCK + 32, BLOCK + 56, 2 * BLOCK,
                    2 * BLOCK + 12, 2 * BLOCK + 14, 3 * BLOCK, 4 * BLOCK):
            changed = self.raw[:]
            changed[pos] ^= 1
            self.prepare(changed)
            with self.subTest(offset=pos), self.assertRaises(ValueError):
                self.verify()

    def test_unfinished_shutdown_preserves_evidence_but_fails_counts(self):
        struct.pack_into("<H", self.raw, BLOCK + 58, 0)
        self.raw[BLOCK + 12] ^= 1
        self.prepare(self.raw, ext2_state=0)
        with self.assertRaisesRegex(ValueError, "clean unmount unconfirmed, matching reports 1"
                                    ".*allocation totals.*Preserve the original"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
