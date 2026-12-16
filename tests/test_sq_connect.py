"""Local tests for PC pairing and checked SSH reports. SSH is stubbed here."""
import base64
import contextlib
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/device"))
import sq_connect as client

PUBLIC = b"ssh-ed25519 " + base64.b64encode(
    b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + bytes(range(32))) + b"\n"


class BenchClient(unittest.TestCase):
    def test_no_record_reports_only_a_fixed_hint_and_preserves_pairing(self):
        cases = [
            (b"ssh: connect to host: Connection refused", "refused"),
            (b"Connection timed out during banner exchange", "timed out"),
            (b"Connection closed by remote host", "connection closed"),
            (b"Failed to add the host to the list", "bench folder"),
            (b"Bad configuration option", "OpenSSH"),
            (b"Unable to negotiate", "connection settings"),
            (b"unspecified", "Check the displayed IP"),
        ]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            old = {"known_hosts": b"existing", "address": b"old"}
            for name, data in old.items():
                (folder / name).write_bytes(data)
            for detail, hint in cases:
                failure = subprocess.CompletedProcess([], 255, b"", detail + b"\x1b[2Jprivate")
                with self.subTest(detail=detail), patch.object(client.subprocess, "run",
                                                              return_value=failure) as run:
                    with self.assertRaisesRegex(ValueError, hint) as err:
                        client.verify_host(folder, "10.0.2.15", "0000000000000000")
                    self.assertNotIn("private", str(err.exception))
                    self.assertNotIn("\x1b", str(err.exception))
                    run.assert_called_once()
                    self.assertNotIn("-i", run.call_args[0][0])
                    self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, old)

    def test_pair_requires_matching_display_code_before_identity(self):
        def handshake(args, **options):
            self.assertNotIn("-i", args)
            for option in ("PubkeyAuthentication=no", "IdentityAgent=none",
                           "ClearAllForwardings=yes", "PasswordAuthentication=no"):
                self.assertIn(option, args)
            config = next(arg for arg in args if arg.startswith("UserKnownHostsFile="))
            key = Path(config.split('"')[1])
            key.write_bytes(client.ALIAS.encode() + b" " + PUBLIC)
            return subprocess.CompletedProcess(args, 255, b"", b"")

        with tempfile.TemporaryDirectory(prefix="sq bench ") as work, \
                patch.object(client.subprocess, "run", side_effect=handshake):
            directory = Path(work)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                client.verify_host(directory, "10.0.2.15", "0000000000000000")
            self.assertFalse(list(directory.iterdir()))
            code = hashlib.sha256(PUBLIC).hexdigest()[:16].upper()
            client.verify_host(directory, "10.0.2.15", code)
            self.assertEqual((directory / "known_hosts").read_bytes(), client.ALIAS.encode() + b" " + PUBLIC)
            args = client.ssh_args("10.0.2.15", 2222, directory / "known_hosts", directory / "key")
            self.assertIn("StrictHostKeyChecking=yes", args)
            self.assertIn("PreferredAuthentications=publickey", args)
            self.assertNotIn("StrictHostKeyChecking=accept-new", args)
            self.assertNotIn("ForwardAgent=yes", args)

    def test_commands_and_key_types(self):
        with patch.object(client.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                client.request(Path("."), "unknown-action")
            run.assert_not_called()
        self.assertEqual(client.canonical_key(PUBLIC.rstrip() + b" comment\n"), PUBLIC)
        for bad in (b"", b"ssh-ed25519 abc", b"unknown " + PUBLIC, b"ssh-ed25519 " + b"a" * 68):
            with self.assertRaises(ValueError):
                client.canonical_key(bad)

    def test_reject_changed_index_before_publishing(self):
        report = b"RetroN SQ report v1\nboot=2\nphase=START\n\n[end]\n"
        before = hashlib.sha256(report).hexdigest().encode() + b"  START\n"
        after = before + b"a"*64 + b"  RESET\n"
        for invalid in (before*2, b"b"*63 + b"  EXIT\n", b"", b"x"*1025):
            with self.assertRaises(ValueError):
                client.parse_report_index(invalid)
        answers = iter((before, report, after))
        with tempfile.TemporaryDirectory() as work:
            out = Path(work) / "out"
            with self.assertRaisesRegex(ValueError, "list changed"):
                client.export_reports(None, out, lambda *_: next(answers))
            self.assertFalse(out.exists())

    def test_export_only_checked_one_boot_data(self):
        data = {n: f"RetroN SQ report v1\nboot=5\nphase={n}\n\n[end]\n".encode()
                for n in ("START", "READY", "EXIT")}

        def index():
            return b"".join(hashlib.sha256(value).hexdigest().encode() + b"  " +
                            name.encode() + b"\n" for name, value in data.items())

        def fetch(_, command):
            return listing if command == "reports" else data[command.split("-")[1].upper()]

        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()):
            directory = Path(work) / "out"
            listing = index()
            client.export_reports(None, directory, fetch)
            self.assertEqual(client.read_export(directory)[5], data)
            with self.assertRaises(FileExistsError):
                client.export_reports(None, directory, fetch)
            bad = Path(work) / "bad"
            data["EXIT"] = data["EXIT"].replace(b"boot=5", b"boot=6")
            with self.assertRaisesRegex(ValueError, "report changed"):
                client.export_reports(None, bad, fetch)
            listing = index()
            with self.assertRaisesRegex(ValueError, "number changed"):
                client.export_reports(None, bad, fetch)
            listing = b"not a phase\n"
            with self.assertRaises(ValueError):
                client.export_reports(None, bad, fetch)
            self.assertFalse(bad.exists())
