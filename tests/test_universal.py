"""Exercise the same FAT/GPT writer on sparse private files, never on a card."""

import errno
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/build"))
import release_image as image
import sq_field
sys.path.insert(0, str(REPO / "scripts/device"))
from read_sq_reports import check_expanded_roms

GIB = 1024**3
START = image.offset("ROMS")
TOOLS = ("cc", "mcopy", "mdir", "fsck.fat", "sgdisk")
PROGRAM = REPO / "cfw/hardware/sq_provision.c"


def run(*command):
    result = subprocess.run(command, capture_output=True, timeout=45)
    if result.returncode:
        raise AssertionError(
            (command, result.returncode, result.stdout[-800:], result.stderr[-800:])
        )
    return result.stdout


@unittest.skipUnless(
    sys.platform.startswith("linux") and all(map(shutil.which, TOOLS)),
    "needs a Linux compiler, mtools, dosfstools and gdisk",
)
class Universal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory(prefix="sq-table-tests-")
        cls.addClassCleanup(folder.cleanup)
        cls.work = Path(folder.name)
        cls.rom = (
            sq_field.build_game(cls.work)
            if shutil.which("arm-linux-gnueabihf-gcc")
            and shutil.which("arm-linux-gnueabihf-objcopy")
            else bytes(range(256)) * 16
        )
        sq_field.layout_header(cls.work, cls.rom)
        args = ("-DSQ_FILE_TEST", "-I", cls.work, "-O2", "-Wall", "-Wextra", "-Werror")
        cls.exe = cls.work / "provision-file"
        run("cc", *args, "-o", cls.exe, PROGRAM)
        cls.arm = cls.work / "arm-provision-file"
        if shutil.which("arm-linux-gnueabihf-gcc") and shutil.which("qemu-arm"):
            run("arm-linux-gnueabihf-gcc", *args, "-static", "-o", cls.arm, PROGRAM)

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=self.work)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.card = self.root / "card.raw"

    def create(self, size):
        first, last, _ = image.layout()
        with self.card.open("wb") as f:
            f.write(first)
            for key in image.STOCK:
                f.seek(image.offset(key))
                f.write(key.encode().ljust(512, b"7"))
            f.seek(image.SIZE - len(last))
            f.write(last)
            f.truncate(size)
            self.assertLess(
                os.fstat(f.fileno()).st_blocks * 512, 1024**2, "needs sparse files"
            )

    def inspect(self, size):
        first, last, parts = image.layout(size)
        with self.card.open("rb") as f:
            self.assertEqual(check_expanded_roms(f, size)[0] * 512, parts[5]["size"])
            f.seek(0)
            self.assertEqual(f.read(len(first)), first)
            for key in image.STOCK:
                f.seek(image.offset(key))
                self.assertEqual(f.read(512), key.encode().ljust(512, b"7"))
            f.seek(-len(last), 2)
            self.assertEqual(f.read(), last)
            f.seek(START)
            header = f.read(512)
            self.assertEqual(header[82:90], b"FAT32   ")
            count = struct.unpack_from("<I", header, 32)[0]
            self.assertEqual(count * 512, parts[5]["size"])
            fat = struct.unpack_from("<I", header, 36)[0]
            n = (32 + fat * 2 + 10 * header[13]) * 512
            volume = self.root / "part.fat"
            with volume.open("wb") as out:
                out.truncate(count * 512)
                f.seek(START)
                while n:
                    data = f.read(min(n, 65536))
                    self.assertTrue(data)
                    if data.count(0) == len(data):
                        out.seek(len(data), 1)
                    else:
                        out.write(data)
                    n -= len(data)
        self.assertIn(b"No problems found", run("sgdisk", "-v", self.card))
        run("fsck.fat", "-n", volume)
        files = run("mdir", "-i", volume, "::/Roms")
        self.assertIn(b"Nintendo - Game Boy Advance", files)
        self.assertIn(b"SQ Hardware Check.sqtest", files)
        test = self.root / "input.sqtest"
        run("mcopy", "-i", volume, "::/Roms/SQ Hardware Check.sqtest", test)
        self.assertEqual(test.read_bytes(), b"SQ self-test v1\n")
        rom = self.root / "input.gba"
        run(
            "mcopy",
            "-i",
            volume,
            "::/Roms/Nintendo - Game Boy Advance/SQ Path.gba",
            rom,
        )
        self.assertEqual(rom.read_bytes(), self.rom)
        rom.unlink()
        dest = "::/Roms/Nintendo - Game Boy/Sample title.gb"
        run("mcopy", "-i", volume, test, dest)
        copied = self.root / "result"
        run("mcopy", "-i", volume, dest, copied)
        self.assertEqual(test.read_bytes(), copied.read_bytes())
        run("fsck.fat", "-n", volume)
        test.unlink()
        copied.unlink()
        volume.unlink()

    def test_capacity_and_readback(self):
        for size in (
            GIB,
            4 * GIB,
            8 * GIB,
            32 * 10**9,
            64 * GIB,
            128 * GIB,
            256 * GIB,
            512 * GIB,
        ):
            with self.subTest(size=size):
                self.create(size)
                run(self.exe, self.card)
                self.inspect(size)
                self.refuse()

    def test_readback_refuses_wrong_size_stale_gpt_and_damaged_fat(self):
        size = 15634268160
        self.create(size)
        with self.card.open("rb") as stream:
            with self.assertRaisesRegex(ValueError, "GPT"):
                check_expanded_roms(stream, size)
        run(self.exe, self.card)
        with self.card.open("r+b") as stream:
            _, spc, data = check_expanded_roms(stream, size)
            self.assertEqual(spc, 16)
            with self.assertRaisesRegex(ValueError, "GPT"):
                check_expanded_roms(stream, size + 512)
            for location in (0, size - 512, START + 32, START + 512,
                             START + 6 * 512, START + 7 * 512,
                             START + 32 * 512 + 40, (START + 32 * 512 + data) // 2 + 40):
                stream.seek(location)
                old = stream.read(1)
                stream.seek(location)
                stream.write(bytes((old[0] ^ 1,)))
                with self.subTest(location=location), self.assertRaises(ValueError):
                    check_expanded_roms(stream, size)
                stream.seek(location)
                stream.write(old)
            check_expanded_roms(stream, size)

    def test_arm_build_at_large_offsets(self):
        if not self.arm.exists():
            self.skipTest("optional qemu-arm and cross compiler missing")
        self.create(64 * GIB)
        run("qemu-arm", "-cpu", "cortex-a7", self.arm, self.card)
        self.inspect(64 * GIB)

    def test_observed_sq_headers_only_relocation(self):
        # Both digests were read from the SQ 01 card after two physical boots.
        size = 15634268160
        self.create(size)
        first, last, parts = image.layout(size, relocated_compact=True)
        self.assertEqual(
            hashlib.sha256(first).hexdigest(),
            "2b6ea6e5ccb161047f81162d6995ec0c531aad23cc2b97acb6bcf95efa0aee70",
        )
        self.assertEqual(
            hashlib.sha256(last).hexdigest(),
            "188797719ebd286fa35787db02adb7f3e0152837403497d726a8bff21f382fe4",
        )
        self.assertEqual(parts, image.layout()[2])
        with self.card.open("r+b") as f:
            f.write(first)
            f.seek(size - len(last))
            f.write(last)
        run(self.exe, self.card)
        self.inspect(size)
        self.refuse()

    def test_relocated_card_must_be_exact_and_unused(self):
        size = 4 * GIB
        first, last, _ = image.layout(size, relocated_compact=True)
        # PMBR, GPT header, ROMS entry, compact backup, blank area, new
        # backup table and backup header must all still be as expected.
        for pos in (
            458,
            544,
            1704,
            image.SIZE - 1024,
            START + 1024,
            size - len(last),
            size - 512,
            size - 1,
        ):
            with self.subTest(offset=pos):
                self.create(size)
                with self.card.open("r+b") as f:
                    f.write(first)
                    f.seek(size - len(last))
                    f.write(last)
                    f.seek(pos)
                    changed = f.read(1)[0] ^ 1
                    f.seek(pos)
                    f.write(bytes([changed]))
                self.refuse()

    def fingerprint(self):
        digest = hashlib.sha256()
        with self.card.open("rb") as f:
            end = os.fstat(f.fileno()).st_size
            digest.update(struct.pack("<Q", end))
            pos = 0
            while pos < end:
                try:
                    pos = f.seek(pos, os.SEEK_DATA)
                except OSError as exc:
                    if exc.errno == errno.ENXIO:
                        break
                    raise
                stop = f.seek(pos, os.SEEK_HOLE)
                self.assertGreater(stop, pos)
                self.assertLess(stop - pos, 400 * 1024**2)
                digest.update(struct.pack("<QQ", pos, stop))
                f.seek(pos)
                while pos < stop:
                    chunk = f.read(min(65536, stop - pos))
                    self.assertTrue(chunk)
                    digest.update(chunk)
                    pos += len(chunk)
        return digest.digest()

    def refuse(self, path=None):
        before = self.fingerprint()
        result = subprocess.run(
            (self.exe, path or self.card), capture_output=True, timeout=15
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"SQ card setup stopped", result.stderr)
        self.assertEqual(self.fingerprint(), before, "rejected card was modified")

    def test_refuse_bad_or_used_card(self):
        for size, pos in (
            (GIB // 2, None),
            (4 * GIB + 1, None),
            (1024 * GIB, None),
            (4 * GIB, 0),
            (4 * GIB, 512),
            (4 * GIB, 2 * 512 + 128 * 5),
            (4 * GIB, image.SIZE - 512),
            (4 * GIB, image.SIZE - 33 * 512),
            (64 * GIB, START + 1),
            (64 * GIB, START + 15 * 1024**2),
            (64 * GIB, image.SIZE - 33 * 512 - 1),
            (64 * GIB, 64 * GIB - 1),
            (512 * GIB, image.SIZE + 1024**2),
        ):
            with self.subTest(size=size, pos=pos):
                self.create(size)
                if pos is not None:
                    with self.card.open("r+b") as f:
                        f.seek(pos)
                        byte = f.read(1)[0]
                        f.seek(pos)
                        f.write(bytes([byte ^ 0x5A]))
                self.refuse()

    def test_test_tool_rejects_links(self):
        self.create(4 * GIB)
        link = self.root / "link"
        link.symlink_to(self.card)
        self.refuse(link)
        os.link(self.card, self.root / "other-name")
        self.refuse()


if __name__ == "__main__":
    unittest.main()
