"""Check the SQ Snes9x 2005 cleanup patch against the exact SDK source."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
REVISION = "878f1ce501f6977e666c7a43bfd1199e228bde60"
ARCHIVE = ROOT / f"buildroot/dl/libretro-snes9x2005-{REVISION}.tar.gz"
PATCH = (ROOT / "buildroot/board/hyperkin/retron_sq/bench-patches" /
         "libretro-snes9x2005/0001-release-all-sq-tile-caches.patch")
TEST = ROOT / "tests/arm/sq_snes_memory_test.c"


@unittest.skipUnless(ARCHIVE.is_file(), "requires the pinned Snes9x 2005 SDK archive")
class SnesMemory(unittest.TestCase):
    def unpack(self, folder):
        self.assertEqual(hashlib.sha256(ARCHIVE.read_bytes()).hexdigest(),
                         "f9bc54aefe2854e5f09a231470ba5af9f0d148fc8f90791c8f9c9a394f396a57")
        (folder / "source").mkdir()
        with tarfile.open(ARCHIVE, "r:gz") as stream:
            for filename in ("memmap.c", "ppu.h"):
                member = stream.extractfile(f"snes9x2005-{REVISION}/source/{filename}")
                (folder / "source" / filename).write_bytes(member.read())

    @staticmethod
    def apply(folder):
        if shutil.which("patch"):
            command = ["patch", "--batch", "--fuzz=0", "-p1", "-i", PATCH]
        elif shutil.which("git"):
            command = ["git", "apply", "--no-index", PATCH]
        else:
            raise unittest.SkipTest("requires patch or git")
        subprocess.run(command, cwd=folder, check=True, timeout=20, stdout=subprocess.PIPE)

    def fixture(self, folder):
        ppu = (folder / "source/ppu.h").read_text(encoding="latin1")
        defines = re.findall(r"^#define (?:TILE_[248]BIT|MAX_[248]BIT_TILES) \d+$", ppu, re.M)
        self.assertEqual(len(defines), 6)
        source = (folder / "source/memmap.c").read_text(encoding="latin1")
        start = source.index("static char* Safe(")
        end = source.index("\n#ifndef LOAD_FROM_MEMORY_TEST", source.index("void S9xDeinitMemory(", start))
        (folder / "sq_snes_memory.inc").write_text(
            "\n".join(defines) + "\n" + source[start:end], encoding="latin1")

    def test_lifecycle(self):
        windows = sys.platform == "win32"
        if windows and not shutil.which("cl"):
            self.skipTest("run in an x64 Visual Studio developer shell")
        if not windows and not shutil.which("cc"):
            self.skipTest("requires cc")
        with tempfile.TemporaryDirectory(prefix="sq-snes-cleanup-") as tmp:
            folder = Path(tmp)
            self.unpack(folder)
            exe = folder / ("case.exe" if windows else "case")
            args = ["-std=c99", "-Wall", "-Wextra", "-Werror", "-I", folder, TEST, "-o", exe]
            # The pinned Safe function assigns strlen to int32_t.
            native = (["cl", "/nologo", "/std:c11", "/W4", "/WX", "/wd4267",
                       f"/I{folder}", TEST, f"/Fe{exe}"] if windows else ["cc", *args])
            self.fixture(folder)
            subprocess.run(native, cwd=folder, check=True, timeout=30)
            before = subprocess.run([exe], cwd=folder, capture_output=True, timeout=10)
            self.assertEqual(before.returncode, 42, before.stderr)
            self.assertIn(b"8-bit cache retained 132096 bytes", before.stderr)
            self.apply(folder)
            self.fixture(folder)
            subprocess.run(native, cwd=folder, check=True, timeout=30)
            subprocess.run([exe], cwd=folder, check=True, timeout=10)
            if not windows and shutil.which("arm-linux-gnueabihf-gcc") and shutil.which("qemu-arm"):
                subprocess.run(["arm-linux-gnueabihf-gcc", "-static", "-mcpu=cortex-a7", *args],
                               cwd=folder, check=True, timeout=30)
                subprocess.run(["qemu-arm", "-cpu", "cortex-a7", exe],
                               cwd=folder, check=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
