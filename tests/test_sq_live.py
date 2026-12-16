"""No physical devices, network connections or SD writes."""
import contextlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/device"))
import sq_live as live

TAG = "0123456789abcdef"


def message(up=44, boot=2, state="STARTED", code=-1):
    return (f"SQ1|{TAG}|{up}|{boot}|cdc_ether|LAN READY|OK|OK|OK|LOADER|"
            f"{state}|{code}").encode("ascii")


class StatusReceiver(unittest.TestCase):
    def test_private_unicast_file_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "SQ-LIVE.TXT"
            for ip in ("127.0.0.1", "1.1.1.1", "::1", "localhost", "192.168.0.1\n",
                       "224.0.0.1", "0.0.0.0", "172.32.0.1", "10.0.0.01"):
                with self.subTest(ip=ip), self.assertRaises(ValueError):
                    live.prepare(ip, file)
            self.assertFalse(file.exists())
            with contextlib.redirect_stdout(io.StringIO()):
                live.prepare("192.168.12.9", file)
            ip, label = live.config(file)
            self.assertEqual(ip, "192.168.12.9")
            self.assertRegex(label, "^[0-9a-f]{16}$")
            with self.assertRaises(FileExistsError):
                live.prepare("10.0.0.7", file)
            self.assertEqual(live.config(file), (ip, label))
            with file.open("ab") as out:
                out.write(b"extra\n")
            with self.assertRaises(ValueError):
                live.config(file)

    def test_strict_decoder(self):
        self.assertTrue(live.decode(message(), TAG).matches("started"))
        self.assertTrue(live.decode(message(), TAG).matches("loader"))
        self.assertTrue(live.decode(message(state="RELEASED", code=0), TAG).matches("released"))
        self.assertIn("exit 139", live.decode(message(state="EXIT", code=139), TAG).display())
        self.assertIsNone(live.decode(message(), "a" * 16))
        early = message(boot=-1, state="WAIT").replace(b"OK|OK|OK|LOADER", b"?|?|?|?")
        self.assertIn("CART ?", live.decode(early, TAG).display())
        for invalid in (b"", b"\xff", message(-1), message(boot=0), message(code=139),
                        message(state="SHELL"), message(state="RELEASED", code=1),
                        message(state="EXIT"), message(state="EXIT", code=256),
                        message().replace(b"LOADER", b"LOADER\n"),
                        message().replace(b"cdc_ether", b"other"), message() + b"\x00",
                        message() + b"|" + b"x" * 200):
            with self.subTest(invalid=invalid):
                self.assertIsNone(live.decode(invalid, TAG))

    def test_watch_drops_repeats_and_requires_two_matching_samples(self):
        local = ("192.168.2.100", 30120)
        class Receiver:
            queued = [
                (b"junk", local), (message(), ("203.0.113.1", 1)),
                (message(), local), (message(), local), (message(43), local),
                (message(45), ("192.168.2.10", 1234)),
                (message(46, boot=3), local), (message(48, boot=3), local),
            ]

            def settimeout(self, value):
                self.timeout = value

            def recvfrom(self, n):
                return self.queued.pop(0)

        sock = Receiver()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(live.watch(sock, TAG, 10, "loader"), 0)
        self.assertFalse(sock.queued)
        self.assertIn("Observed loader twice", out.getvalue())
        self.assertNotIn("203.0.113", out.getvalue())

    def test_timeout_is_not_success(self):
        class Drop:
            def settimeout(self, value):
                pass

            def recvfrom(self, n):
                raise live.socket.timeout()

        out = io.StringIO()
        with patch.object(live.time, "monotonic", side_effect=range(0, 100, 3)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            self.assertEqual(live.watch(Drop(), TAG, 16, "released"), 1)
        self.assertIn("No fresh SQ status", out.getvalue())
        self.assertIn("Timed out", out.getvalue())

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("gcc"), "Linux gcc")
    def test_sender_restricts_target_and_discards_free_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "live-test"
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                            "-o", binary, ROOT / "tests/arm/sq_live_test.c"], check=True)
            results = subprocess.check_output([binary], cwd=tmp, timeout=10).splitlines()
            self.assertEqual(len(results), 2)
            first = live.decode(results[0], TAG)
            self.assertTrue(first.matches("released") and first.matches("loader"))
            self.assertIn("CART ?", live.decode(results[1], TAG).display())
            self.assertNotIn(b"private", b"".join(results))
