"""Local test media. These checks never open a physical device."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ARCHIVE = REPO / "cfw/overlay/usr/bin/sq-archive"


def cartridge(ext, seed=0):
    data = bytearray(32768)
    data[8192] = seed
    if ext == "gba":
        data[178] = 150
        data[189] = (-sum(data[160:189]) - 25) & 255
    else:
        data[323] = 128 if ext == "gbc" else 0
        data[333] = (-sum(data[308:333]) - 25) & 255
    return data


@unittest.skipUnless(sys.platform.startswith("linux"), "needs Linux shell")
class HardwareChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-device-test-")
        self.addCleanup(tmp.cleanup)
        self.base = root = Path(tmp.name)
        self.cart = root / "cart"
        self.user = root / "user"
        self.cart.mkdir()
        self.user.mkdir()
        self.lib = root / "storage"
        self.lib.write_text(
            "CART=$BOX/cart\nUSERDATA=$BOX/user\n"
            'check_media() { [ "$*" = "sda1 $CART vfat ro check" ] && [ ! -f "$BOX/off" ]; }\n'
            'userdata_ready() { [ ! -f "$BOX/missing" ]; }\n'
            'df() { echo "data 90000 2000 ${SPACE:-88000} 3% userdata"; }\nsync() { :; }\n'
        )
        self.script = root / "sq-archive"
        self.script.write_text(
            ARCHIVE.read_text().replace("/etc/retron-storage.sh", str(self.lib))
        )
        if not shutil.which("hexdump"):
            exe = root / "hexdump"
            exe.write_text(
                "#!/usr/bin/env python3\nimport sys\n"
                "a=sys.argv\nstart=int(a[a.index('-s')+1]); size=int(a[a.index('-n')+1])\n"
                "with open(a[-1],'rb') as f:\n    f.seek(start)\n    print(*f.read(size),sep='\\n')\n"
            )
            exe.chmod(0o755)

    def run_archive(self, path, status=0, space=88000, launch=False):
        env = dict(
            os.environ,
            BOX=str(self.base),
            SPACE=str(space),
            PATH=f"{self.base}:{os.environ['PATH']}",
        )
        result = subprocess.run(
            ["sh", self.script, "sda1", path] + (["--launch"] if launch else []),
            capture_output=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        if launch and status == 0:
            self.assertEqual(result.stdout.count(b"\n"), 1)
            copy = Path(result.stdout.decode().rstrip("\n"))
            self.assertEqual(copy.read_bytes(), path.read_bytes())
            self.assertIn(self.user / "rom", copy.parents)
            return copy
        self.assertEqual(result.stdout, b"")

    def test_untitled_rom_must_pass_validation_and_never_imports_saves(self):
        for ext in ("gb", "gbc", "gba"):
            game = self.cart / ("." + ext.upper())
            game.write_bytes(bytes(32768))
            self.run_archive(game, status=2)
            data = cartridge(ext)
            game.write_bytes(data)
            (self.cart / ".sav").write_bytes(b"s" * 8192)
            self.run_archive(game, status=2, launch=True)
            self.run_archive(game)
            self.run_archive(game)
            name = "Game [" + hashlib.sha256(data).hexdigest()[:12] + "]." + ext
            self.assertEqual([p.read_bytes() for p in (self.user / "rom").glob("*/*")
                              if p.name == name], [data])
        self.assertEqual(len(list((self.user / "rom").glob("*/*"))), 3)
        self.assertFalse((self.user / "cart-saves").exists())
        self.assertFalse((self.user / "saves").exists())

    def test_fresh_save_is_independent_of_the_cartridge_and_snapshot(self):
        rom = self.cart / "Example.gb"
        data = cartridge("gb")
        data[327:330] = bytes((3, 0, 2))
        data[333] = (-sum(data[308:333]) - 25) & 255
        rom.write_bytes(data)
        battery = rom.with_suffix(".SAV")
        battery.write_bytes(b"a" * 8192)
        local = self.run_archive(rom, launch=True)
        active = self.user / "saves" / (local.stem + ".srm")
        self.assertEqual(active.read_bytes(), battery.read_bytes())
        active.write_bytes(b"b" * 8192)
        self.assertEqual(battery.read_bytes(), b"a" * 8192)
        battery.write_bytes(b"c" * 8192)
        self.assertEqual(self.run_archive(rom, launch=True), local)
        self.assertEqual(active.read_bytes(), b"b" * 8192)
        backups = list((self.user / "cart-saves").glob("*/*.SAV"))
        self.assertEqual(
            sorted(x.read_bytes() for x in backups), [b"a" * 8192, b"c" * 8192]
        )
        active.unlink()
        rom.with_suffix(".srm").write_bytes(b"d" * 8192)
        self.run_archive(rom, launch=True)
        self.assertFalse(active.exists(), "ambiguous battery files were imported")

    def test_unknown_or_incompatible_battery_is_archived_only(self):
        for kind, length in ((0x10, 8192), (3, 8191), (3, 32768)):
            rom = self.cart / f"Example{length}.gbc"
            data = cartridge("gbc")
            data[327:330] = bytes((kind, 0, 2))
            data[333] = (-sum(data[308:333]) - 25) & 255
            rom.write_bytes(data)
            rom.with_suffix(".sav").write_bytes(b"z" * length)
            self.run_archive(rom, launch=True)
        self.assertFalse(list((self.user / "saves").iterdir()))
        self.assertEqual(len(list((self.user / "cart-saves").glob("*/*.sav"))), 3)
        rom.write_bytes(data + data)
        self.run_archive(rom, status=2, launch=True)

    def test_all_three_systems_and_battery_snapshots(self):
        for ext, suffix in (("gb", ""), ("gbc", " Color"), ("gba", " Advance")):
            content = cartridge(ext)
            path = self.cart / f"Test One.{ext.upper()}"
            path.write_bytes(content)
            save = self.cart / "Test One.SAV"
            save.write_bytes(b"first")
            self.run_archive(path)
            digest = hashlib.sha256(content).hexdigest()
            target = self.user / "rom" / ("Nintendo - Game Boy" + suffix)
            output = target / f"Test One [{digest[:12]}].{ext}"
            self.assertEqual(output.read_bytes(), content)
            save.write_bytes(b"next")
            self.run_archive(path)
            self.run_archive(path)
            backups = self.user / "cart-saves" / digest
            self.assertEqual(
                sorted(p.read_bytes() for p in backups.iterdir()), [b"first", b"next"]
            )
            self.assertEqual(save.read_bytes(), b"next")
            self.assertEqual(path.read_bytes(), content)
            output.write_bytes(b"previous")
            self.run_archive(path, 1)
            self.assertEqual(output.read_bytes(), b"previous")
            path.write_bytes(cartridge(ext, 1))
            self.run_archive(path)
            self.assertEqual(len(list(target.iterdir())), 2)

    def test_reject_bad_media_and_preserve_space(self):
        game = self.cart / "fault.gba"
        game.write_bytes(b"short")
        self.run_archive(game, 2)
        malformed = cartridge("gba")
        malformed[167] += 1
        game.write_bytes(malformed)
        self.run_archive(game, 2)
        game.write_bytes(cartridge("gba"))
        self.run_archive(game, 1, 1000)
        (self.base / "off").touch()
        self.run_archive(game, 2)
        self.assertFalse(list(self.user.rglob("*.gba")))

    def test_never_follow_links(self):
        cart = self.cart / "link.gb"
        outside = self.base / "original"
        outside.write_bytes(cartridge("gb"))
        cart.symlink_to(outside)
        self.run_archive(cart, 2)
        cart.unlink()
        cart.write_bytes(cartridge("gb"))
        (self.user / "rom").symlink_to(self.cart, target_is_directory=True)
        self.run_archive(cart, 1)
        self.assertEqual(list(self.cart.iterdir()), [cart])

    @unittest.skipUnless(shutil.which("cc"), "needs cc")
    def test_real_check_core_callbacks(self):
        exe = self.base / "sq-check-test"
        subprocess.run(
            [
                "cc",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-std=c11",
                "-O2",
                REPO / "tests/sq_check_test.c",
                "-o",
                exe,
            ],
            check=True,
        )
        subprocess.run([exe], check=True, capture_output=True)
