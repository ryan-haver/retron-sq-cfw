"""Offline regression tests for the original two-port input cartridges."""

import contextlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from input_carts import make_cartridge, verify_cartridge


class JoypadPorts(unittest.TestCase):
    def test_nrom(self):
        with tempfile.TemporaryDirectory() as d:
            make_cartridge(Path(d), "nes")
            data = Path(d, "ports.nes").read_bytes()
        self.assertEqual(len(data), 16 + 16384 + 8192)
        self.assertEqual(data[:9], b"NES\x1a\x01\x01\x02\x00\x01")
        self.assertEqual(struct.unpack_from("<3H", data, 16+16384-6), (0x8000,) * 3)

    def test_lorom(self):
        with tempfile.TemporaryDirectory() as d:
            make_cartridge(Path(d), "snes")
            data = Path(d, "ports.sfc").read_bytes()
        self.assertEqual(len(data), 1024 << data[0x7FD7])
        self.assertEqual(data[0x7FD5:0x7FD7], b"\x20\x02")
        inverse, checksum = struct.unpack_from("<2H", data, 0x7FDC)
        self.assertEqual(sum(data) & 65535, checksum)
        self.assertEqual(inverse ^ checksum, 65535)
        self.assertEqual(struct.unpack_from("<3H", data, 0x7FFA), (0x8000,) * 3)

    def test_port_order_and_releases(self):
        a = " 0080 0000 0040 0000 0020 0000 0010 0000"
        b = " 0008 0000 0004 0000 0002 0000 0001 0000 0089 0000"
        with contextlib.redirect_stdout(io.StringIO()):
            for p1, p2 in ((a+b, b+a), (b+a, a+b)):
                verify_cartridge(["SQ CART 1"+p1, "SQ CART 2"+p2], "nes")
        for p2 in (a+b, "", (b+a)[:-5], (b+a).replace("0089", "0088")):
            with self.subTest(port2=p2), self.assertRaises(ValueError):
                verify_cartridge(["SQ CART 1"+a+b, "SQ CART 2"+p2], "nes")


if __name__ == "__main__":
    unittest.main()
