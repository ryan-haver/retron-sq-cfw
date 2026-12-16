"""Round-trip reports through real ext2 files on compact and expanded test cards."""

import gzip
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/device"))
import read_sq_reports as reader
import sq_bench_roms


class ClockTest(unittest.TestCase):
    def test_clock_warning_is_independent_of_clean_flag(self):
        sb = bytearray(reader.BLOCK)
        for mount, write in ((4, 1573), (0, 1), (31535999, 1800000000), (1800000000, 3)):
            struct.pack_into("<II", sb, 44, mount, write)
            for state in (0, 1, 2):
                struct.pack_into("<H", sb, 58, state)
                warning = reader.clock_warning(sb)
                self.assertIn("1970", warning)
                self.assertIn("uptime", warning)

    def test_unused_and_later_timestamps(self):
        sb = bytearray(reader.BLOCK)
        for mount, write in ((0, 0), (0, 1800000000), (31536000, 0xffffffff)):
            struct.pack_into("<II", sb, 44, mount, write)
            self.assertIsNone(reader.clock_warning(sb))


@unittest.skipUnless(
    sys.platform.startswith("linux") and shutil.which("mke2fs"), "needs e2fsprogs"
)
class CardReader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-read-test-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.part = self.base / "ext2"
        self.card = self.base / "card.img"
        self.reports = self.base / "tree/SQREPORT"
        self.reports.mkdir(parents=True)
        (self.reports / "FORMAT.TXT").write_bytes(b"RetroN SQ reports v1\n")
        self.data = (
            reader.HEADER + b"boot=9\nphase=READY\n" + b"usb\n" * 30000 + b"\n[end]\n"
        )
        self.log = self.reports / "B1READY.TXT"
        self.log.write_bytes(self.data)
        (self.reports / "NOTES.TXT").write_bytes(b"do not export")

    def image(self, size=reader.SIZE):
        subprocess.run(
            [
                "mke2fs",
                "-q",
                "-F",
                "-t",
                "ext2",
                "-O",
                "^metadata_csum,^64bit",
                "-b",
                "1024",
                "-L",
                "userdata",
                "-d",
                self.base / "tree",
                self.part,
                str(reader.USERDATA_KIB),
            ],
            check=True,
            capture_output=True,
        )
        first, last, _ = reader.layout(size)
        with self.card.open("wb") as out:
            out.write(first)
            out.seek(reader.offset("userdata"))
            # Skip sparse blocks to keep tests inexpensive.
            with self.part.open("rb") as part:
                while True:
                    block = part.read(65536)
                    if not block:
                        break
                    if not block.strip(b"\0"):
                        out.seek(len(block), 1)
                    else:
                        out.write(block)
            out.seek(size - len(last))
            out.write(last)

    def add_test_files(self):
        folder = self.reports.parent / "rom"
        folder.mkdir()
        game = b"SQ test fixture".ljust(4096, b"\0")
        check = b"SQ self-test v1\n"
        (folder / "SQ Path.gba").write_bytes(game)
        (folder / "SQ Hardware Check.sqtest").write_bytes(check)
        return game, check

    def test_bench_extract_checks_game_and_never_replaces_roms(self):
        game, check = self.add_test_files()
        self.image()
        with self.assertRaisesRegex(ValueError, "original SQ Path"):
            sq_bench_roms.originals(self.card)
        # Only the fixture digest is substituted. Read through real sparse ext2.
        with patch.object(sq_bench_roms, "GAME_SHA", hashlib.sha256(game).hexdigest()):
            self.assertEqual(sq_bench_roms.originals(self.card), (game, check))
            dest = self.base / "Roms"
            with patch.object(sq_bench_roms, "verify") as verify:
                sq_bench_roms.extract(self.card, dest)
                verify.assert_called_once_with(self.card)
                self.assertEqual(len(list((dest / "SQ Panels").iterdir())), 4)
                test = dest / "SQ Hardware Check.sqtest"
                self.assertEqual(test.read_bytes(), check)
                test.write_bytes(b"preserve")
                with self.assertRaises(FileExistsError):
                    sq_bench_roms.extract(self.card, dest)
                self.assertEqual(test.read_bytes(), b"preserve")

    def test_pc_card_cannot_claim_a_console_setup(self):
        size = 2**30
        self.image(size)
        with self.card.open("rb") as stream:
            with self.assertRaisesRegex(ValueError, "no Universal setup attempt"):
                reader.Reports(stream).verify_expansion(size)

    def test_setup_must_agree_with_userdata(self):
        size = 2**30
        game, check = self.add_test_files()
        attempt = self.reports.parent / ".sq-attempt"
        attempt.mkdir()
        sectors = reader.layout(size)[2][5]["size"] // 512
        line = f"Expanded ROMS to {sectors} sectors with 8 sectors/cluster."
        (attempt / "result.txt").write_text(line + "\n", encoding="ascii")
        self.image(size)
        # Geometry is independently checked against the C writer in test_universal.
        first = reader.offset("ROMS") + 2**20
        with self.card.open("r+b") as stream:
            device = reader.Reports(stream)
            with patch.object(reader, "check_expanded_roms", return_value=(sectors, 16, first)):
                with self.assertRaisesRegex(ValueError, "first-boot result"):
                    device.verify_expansion(size)
            with patch.object(reader, "check_expanded_roms", return_value=(sectors, 8, first)):
                with self.assertRaisesRegex(ValueError, "SQ Hardware Check"):
                    device.verify_expansion(size)
                stream.seek(first + 7 * 4096)
                stream.write(check)
                with self.assertRaisesRegex(ValueError, "SQ Path"):
                    device.verify_expansion(size)
                stream.seek(first + 9 * 4096)
                stream.write(game)
                self.assertEqual(device.verify_expansion(size), line)

    def test_logical_userdata_copy_round_trip_and_no_overwrite(self):
        self.image()
        out = self.base / "userdata"
        with self.card.open("rb", buffering=0) as stream:
            device = reader.Reports(stream)
            self.assertEqual(device.state_description(), "marked clean")
            reader.export_userdata(device, out)
            with self.assertRaises(FileExistsError):
                reader.export_userdata(device, out)
        meta = json.loads((out / "manifest.json").read_bytes())
        copy = out / "userdata.ext2.gz"
        self.assertEqual(meta["compressed_sha256"], hashlib.sha256(copy.read_bytes()).hexdigest())
        self.assertEqual(meta["userdata_bytes"], 150 * 1024 * 1024)
        expected = hashlib.sha256()
        with self.part.open("rb") as original, gzip.open(copy, "rb") as check:
            for chunk in iter(lambda: original.read(1024 * 1024), b""):
                self.assertEqual(check.read(len(chunk)), chunk)
                expected.update(chunk)
            self.assertEqual(check.read(1), b"")
        self.assertEqual(meta["userdata_sha256"], expected.hexdigest())

    def test_unclean_status_and_superblock_change(self):
        self.image()
        out = self.base / "userdata"
        with self.card.open("r+b", buffering=0) as stream:
            device = reader.Reports(stream)
            for state, words in ((0, "unconfirmed"), (2, "error flag"), (3, "error flag")):
                stream.seek(reader.offset("userdata") + reader.BLOCK + 58)
                stream.write(struct.pack("<H", state))
                self.assertIn(words, reader.Reports(stream).state_description())
            with self.assertRaisesRegex(ValueError, "userdata changed"):
                reader.export_userdata(device, out)
        self.assertFalse((out / "manifest.json").exists())

    def test_reader_only_exports_reports_and_protects_existing_output(self):
        self.image(8 * 1024**3)
        with self.card.open("rb") as stream:
            rows = reader.Reports(stream).collect()
        self.assertEqual(rows, [(9, "READY", self.data)])
        out = self.base / "exports"
        reader.export(rows, out)
        self.assertEqual((out / "boot-0009-ready.txt").read_bytes(), self.data)
        self.assertIn(
            hashlib.sha256(self.data).hexdigest(), (out / "SHA256SUMS.txt").read_text()
        )
        self.assertFalse((out / "NOTES.TXT").exists())
        with self.assertRaises(FileExistsError):
            reader.export(rows, out)

    def test_boot_copy_must_match_the_pinned_kernel(self):
        stock = Path(__file__).resolve().parents[1] / "firmware/boot-stock.img"
        if not stock.exists():
            self.skipTest("optional local firmware unavailable")
        raw = stock.read_bytes()
        (self.reports / "SQBOOT.IMG").write_bytes(raw)
        self.image()
        with self.card.open("rb") as stream:
            data = reader.Reports(stream).boot_copy()
        self.assertEqual(data, raw)
        kernel = reader.sq_boot.extract(data)
        self.assertIn(b"Linux version 4.4.159 ", kernel["Image"])
        self.assertIn(b"CONFIG_RK_SFC_NOR=y", kernel["kernel.config"])
        self.assertIn(b"rockchip,rk3128-gamesim", kernel["rk-kernel.dtb"])
        with self.assertRaises(ValueError):
            reader.sq_boot.extract(raw[:-1])
        with self.assertRaises(ValueError):
            reader.sq_boot.extract(raw[:-1] + bytes([raw[-1] ^ 1]))
        (self.reports / "SQBOOT.IMG").write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
        self.image()
        with self.card.open("rb") as stream:
            with self.assertRaises(ValueError):
                reader.Reports(stream).boot_copy()

    def test_reader_accepts_only_the_exact_intermediate_gpts(self):
        size = 15634268160
        self.image()
        front, end, _ = reader.layout(size, relocated_compact=True)
        with self.card.open("r+b") as f:
            f.write(front)
            f.seek(size - len(end))
            f.write(end)
        with self.card.open("rb") as f:
            self.assertEqual(reader.Reports(f).collect(), [(9, "READY", self.data)])
        for pos in (458, 528, 1704, reader.SIZE - 512, size - len(end), size - 1):
            with self.subTest(offset=pos), self.card.open("r+b") as f:
                f.seek(pos)
                byte = f.read(1)
                f.seek(pos)
                f.write(bytes([byte[0] ^ 1]))
                with self.assertRaises(ValueError):
                    reader.Reports(f)
                f.seek(pos)
                f.write(byte)

    def test_library_keeps_the_game_save_and_backup_separate(self):
        user = self.reports.parent
        game = b"fixture" * 65536
        digest = hashlib.sha256(game).hexdigest()
        rom = user / "rom/Nintendo - Game Boy" / f"Original [{digest[:12]}].gb"
        battery = b"archive" * 1024
        snapshot = (
            user
            / "cart-saves"
            / digest
            / (hashlib.sha256(battery).hexdigest() + ".SAV")
        )
        files = {
            rom: game,
            snapshot: battery,
            user / "saves/Original.srm": b"new data",
            user / "states" / digest / "Original.state1": b"state" * 72800,
        }
        for path, data in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (user / "saves/notes.txt").write_bytes(b"unrelated")
        (user / "saves/COM1.srm").write_bytes(b"reserved name")
        (user / "saves/file:bad.srm").write_bytes(b"invalid name")
        self.image()
        out = self.base / "library"
        with self.card.open("rb") as stream:
            reader.export_library(reader.Reports(stream), out)
        for path, data in files.items():
            self.assertEqual((out / path.relative_to(user)).read_bytes(), data)
        self.assertFalse((out / "saves/notes.txt").exists())
        self.assertEqual(len(list((out / "saves").glob("file-*.srm"))), 2)
        rom.write_bytes(game + b"changed")
        self.image()
        with self.card.open("rb") as stream:
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                list(reader.Reports(stream).library())

    def test_invalid_table_or_pointer(self):
        self.image()
        with self.card.open("r+b") as stream:
            reports = reader.Reports(stream)
            self.assertEqual(reports.collect(), [(9, "READY", self.data)])
            with self.assertRaises(ValueError):
                reports.block(reader.USERDATA_KIB)
            self.assertEqual(stream.seek(512 + 32), 544)
            stream.write(struct.pack("<Q", 2**63))
            with self.assertRaises(ValueError):
                reader.Reports(stream)

    def test_reject_symlink_or_truncated_report(self):
        self.log.unlink()
        self.log.symlink_to("/userdata/retroarch/retroarch.cfg")
        self.image()
        with self.card.open("rb") as stream, self.assertRaisesRegex(
            ValueError, "links"
        ):
            reader.Reports(stream).collect()
        self.log.unlink()
        self.log.write_bytes(self.data[:-10])
        self.part.unlink()
        self.image()
        with self.card.open("rb") as stream, self.assertRaisesRegex(
            ValueError, "incomplete"
        ):
            reader.Reports(stream).collect()
