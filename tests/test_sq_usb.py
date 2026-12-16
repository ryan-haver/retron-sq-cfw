"""Offline tests for the Windows USB inventory. No API or physical device required."""
import contextlib
import io
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/device"))
import sq_usb as usb


def descriptor(power, interfaces=b""):
    return struct.pack("<BBH5B", 9, 2, 9 + len(interfaces), 1, 1, 0, 0xA0, power) + interfaces


class UsbView(unittest.TestCase):
    def test_interface_list_and_units(self):
        data = descriptor(225, bytes.fromhex("090400000102060000 09040100020a000000"))
        self.assertIn("450 mA interfaces=0.0=02/06/00 1.0=0a/00/00", usb.parse_config(data, 2))
        self.assertIn("496 mA", usb.parse_config(descriptor(62), 3))
        self.assertIn("unknown (raw 62)", usb.parse_config(descriptor(62), None))

    def test_speed_distinguishes_capability_from_operation(self):
        self.assertEqual(usb.link_speed(2, 2), 2)
        self.assertEqual(usb.link_speed(2, 1), 3)
        self.assertEqual(usb.link_speed(2, 4), 3)
        self.assertIsNone(usb.link_speed(2, None))
        self.assertEqual(usb.link_speed(1, None), 1)

    def test_invalid_lengths(self):
        for data in [b"", descriptor(1)[:-1], descriptor(1, b"\x00\x04"),
                     descriptor(1, b"\x02\x04"), descriptor(1, b"\x08\x05")]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                usb.parse_config(data, 2)

    @patch.object(usb, "hub_paths", return_value=["USB#VID_05E3&PID_0610#PRIVATE"])
    @patch.object(usb, "Hub")
    def test_only_new_ports_and_no_instance_strings(self, hub, _paths):
        info = bytearray(76)
        info[6] = 2
        attached = False

        def respond(request, payload, _size):
            if request == usb.NODE_INFO:
                return info
            self.assertEqual(request, usb.CONNECTION)
            port, = struct.unpack("<I", payload)
            entry = bytearray(35)
            if port == 1 or attached:
                entry[4:6] = b"\x12\x01"
                struct.pack_into("<3H", entry, 12, 0x0B95, 0x1790 if port == 1 else 0x1780, 1)
                entry[21] = 1
                entry[23] = 2
            return entry

        api = hub.return_value
        api.get.side_effect = respond
        api.speed.return_value = 2
        api.config.return_value = descriptor(225)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            baseline, shown, errors = usb.scan(set())
            self.assertEqual((shown, errors), (0, 0))
            self.assertEqual(usb.scan(set(), baseline)[1:], (0, 0))
            attached = True
            self.assertEqual(usb.scan(set(), baseline)[1:], (1, 0))
        self.assertIn("parent=05e3:0610 port=2 id=0b95:1780", out.getvalue())
        self.assertIn("450 mA", out.getvalue())
        self.assertNotIn("1790", out.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue())
        api.config.assert_called_once_with(2, 0)
        self.assertEqual(api.close.call_count, 3)


if __name__ == "__main__":
    unittest.main()
