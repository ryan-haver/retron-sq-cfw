"""The optional SDK compiler view must leave the Linux toolchain unchanged."""
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import with_sq_compiler as compiler


class SdkView(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="SQ SDK test ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.sdk = self.work / "SDK"
        self.root = self.sdk / compiler.TARGET / "libc"
        self.lib = self.root / "lib"
        self.lib.mkdir(parents=True)
        (self.root / "usr/lib").mkdir(parents=True)
        (self.root / "usr/include").mkdir()
        self.real = self.lib / "libm-2.23.so"
        self.real.write_bytes(b"\x7fELF" + bytes(100))
        self.input = self.root / "usr/lib/libm.so"
        self.input.write_bytes(b"../../lib/libm.so.6")
        (self.lib / "libm.so.6").write_bytes(b"libm-2.23.so")

    def test_links_as_text_and_ld_scripts(self):
        script = self.root / "usr/lib/libc.so"
        script.write_bytes(b"/* GNU ld script */\r\nGROUP ( /lib/libc.so.6 )\r\n")
        (self.lib / "libstdc++.so.6.0.22-gdb.py").write_bytes(b"ignore this")
        archive = self.root / "usr/lib/libc.a"
        archive.write_bytes(b"!<arch>\n" + bytes(32))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        targets = {}

        def link(dst, src, **kwargs):
            targets[dst] = src

        with patch.object(Path, "symlink_to", link):
            launcher, view = compiler.setup(self.work, self.sdk)
        self.assertEqual(targets[view / "usr/lib/libm.so"], self.real)
        self.assertEqual(targets[view / "usr/lib/libc.a"], archive)
        self.assertEqual(targets[view / "usr/include"], self.root / "usr/include")
        self.assertEqual((view / "usr/lib/libc.so").read_bytes(),
                         script.read_bytes().replace(b"\r\n", b"\n"))
        self.assertFalse(any(p.name.endswith(".py") for p in targets))
        self.assertEqual(shlex.split(launcher.read_text().splitlines()[1]), [
            "exec", str(self.sdk / "bin/arm-linux-gnueabihf-gcc"), "--sysroot=" + str(view),
            "-fno-use-linker-plugin", "$@"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_real_symlink_and_text_alias_have_the_same_target(self):
        alias = self.lib / "libdl.so.1"
        try:
            alias.symlink_to(self.real.name)
        except OSError as exc:
            self.skipTest(f"symlink creation unavailable: {exc.errno}")
        self.assertEqual(compiler.resolve_library(self.input, self.root),
                         compiler.resolve_library(alias, self.root))

    def test_unresolved_and_looping_names(self):
        for name in ("", "libm.so", "../libc.so", "/lib/libm.so", "libmissing.so.1",
                     "../../../../lib/libm.so.6", "libm.so\nother", "x" * 512):
            self.input.write_bytes(name.encode("ascii"))
            with self.subTest(name=name), self.assertRaises(ValueError):
                compiler.resolve_library(self.input, self.root)


if __name__ == "__main__":
    unittest.main()
