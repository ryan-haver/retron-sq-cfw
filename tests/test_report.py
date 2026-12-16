"""Emulate the SQ report sink on private directories without host diagnostics."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "cfw/overlay/usr/bin/sq-report"


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux shell fixtures")
class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-report-")
        self.addCleanup(tmp.cleanup)
        self.base = b = Path(tmp.name)
        self.dest = b / "user/SQREPORT"
        for folder in ["user", "run", "proc", "sys", "bin", "etc", "lib"]:
            (b / folder).mkdir()
        (b / "etc/retron-storage.sh").write_text(
            "USERDATA=$BOX/user\nSYS_BLOCK=$BOX/sys/class/block\n"
            'MOUNTINFO=$BOX/proc/mountinfo\nuserdata_ready() { [ ! -e "$BOX/wrong" ]; }\n'
        )
        self.script = b / "report"
        text = SOURCE.read_text()
        for orig, local in [
            ("/etc/", "/etc/"),
            ("/run/retron", "/run"),
            ("/run/sq-ethernet", "/net"),
            ("SYS=/sys", "SYS=/sys"),
            ("PROC=/proc", "PROC=/proc"),
            ("/usr/lib/libretro", "/lib"),
            ("/tmp/alsa_device.cfg", "/etc/alsa_device.cfg"),
        ]:
            if "=" in orig:
                text = text.replace(
                    orig, orig.split("=")[0] + "=" + str(b) + local.split("=")[1]
                )
            else:
                text = text.replace(orig, str(b) + local)
        self.script.write_text(text)
        self.env = dict(os.environ, BOX=str(b), PATH=f"{b}/bin:/usr/bin:/bin")
        self.stub("df", 'echo "dev 200000 150000 50000 75% user"')
        self.stub("sync", "exit 0")
        self.stub("dmesg", "echo 'USB: test reader'; echo 'USB serial=HIDDEN'")
        (b / "proc/cpuinfo").write_text("processor : 0\nSerial : HIDDEN\n")
        (b / "run/retroarch.log").write_text("ALSA: ready\nerror token=HIDDEN\n")
        (b / "run/cartridge.log").write_text("no readable cartridge\n")

    def stub(self, name, content):
        file = self.base / "bin" / name
        file.write_text("#!/bin/sh\n" + content + "\n")
        file.chmod(0o755)

    def report(self, phase="START", expected=0):
        result = subprocess.run(
            ["sh", self.script, phase], env=self.env, capture_output=True, timeout=10
        )
        self.assertEqual(result.returncode, expected, result.stderr)

    def test_clock_source_and_status_are_bounded(self):
        (self.base / "run/clock.log").write_text(
            "clock_boot_unix=3\nclock_source=build\nclock_resumed_from=1797000000\n"
            "rtc0=present\nrtc0_driver=rk808-rtc\nrtc0_hctosys=0\n"
            "rtc0_driver=HIDDEN serial\nclock_source=HIDDEN\nclock_resume_failed=HIDDEN\n"
        )
        self.report()
        text = (self.dest / "B1START.TXT").read_text()
        self.assertIn("clock_resumed_from=1797000000", text)
        self.assertIn("rtc0_driver=rk808-rtc", text)
        self.assertRegex(text, r"clock_now_unix=\d{10}\n")
        self.assertNotIn("HIDDEN", text)

    def test_network_summary_does_not_publish_addresses(self):
        net = self.base / "net"
        net.mkdir()
        (net / "driver").write_text("cdc_ether\n")
        (net / "status").write_text("TCP OK\n")
        (net / "lease").write_text("LAN READY\n")
        (net / "failed").write_text("mii\nprivate\n")
        self.stub("dmesg", "echo 'usb0: 01:23:45:67:89:ab'; echo 'usb0: 192.0.2.1'")
        self.report("LATE")
        body = (self.dest / "B1LATE.TXT").read_text()
        self.assertIn("[USB Ethernet]\ndriver=cdc_ether\nlease=LAN READY\nstatus=TCP OK", body)
        self.assertIn("load_failed=mii", body)
        for value in ("01:23:45:67:89:ab", "192.0.2.1", "load_failed=private"):
            self.assertNotIn(value, body)

    def test_rotation_privacy_and_size(self):
        (self.base / "run/splash.log").write_text("SQ Unleashed drawn on fb0\n")
        for _ in range(6):
            self.report()
            (self.base / "run/report.number").unlink()
        self.assertEqual(len(list(self.dest.glob("B*TXT"))), 4)
        self.assertEqual((self.dest / "COUNT.TXT").read_text(), "6\n")
        body = (self.dest / "B2START.TXT").read_text()
        self.assertIn("boot=6", body)
        self.assertIn("SQ Unleashed drawn on fb0", body)
        self.assertIn("USB: test reader", body)
        self.assertIn("ALSA: ready", body)
        self.assertIn("no readable cartridge", body)
        self.assertNotIn("HIDDEN", body)
        self.stub(
            "dmesg",
            """awk 'BEGIN {for (i=0;i<10000;i++) print "usb storage kernel event"}'""",
        )
        self.report("READY")
        self.report("LATE")
        self.report("EXIT")
        self.assertEqual((self.dest / "COUNT.TXT").read_text(), "7\n")
        for name in ("READY", "LATE", "EXIT"):
            path = self.dest / f"B3{name}.TXT"
            self.assertLess(path.stat().st_size, 128 * 1024)
            self.assertTrue(path.read_text().endswith("[end]\n"))

    def test_exit_overflow_is_bounded_filtered_and_never_follows_links(self):
        overflow = self.base / "run/retroarch.last"
        overflow.write_text(
            "partial error HIDDEN\n"
            "error token=HIDDEN\n"
            + "video event\n" * 2100
            + "[INFO] [Core]: Loading dynamic libretro core from: gpsp_libretro.so\n"
        )
        self.report("EXIT")
        path = self.dest / "B1EXIT.TXT"
        body = path.read_text()
        self.assertNotIn("HIDDEN", body)
        self.assertIn("gpsp_libretro.so", body)
        self.assertLessEqual(body.count("video event"), 20480 // len("video event\n"))
        original = overflow.rename(self.base / "other")
        overflow.symlink_to(original)
        self.report("EXIT")
        self.assertNotIn("gpsp_libretro.so", path.read_text())

    def test_reset_replaces_previous_reader_status_and_preserves_exit(self):
        live = self.base / "run"
        (live / "cartridge.log").write_text("Reader candidate sda1\n")
        (live / "exit.code").write_text("0\n")
        self.report("EXIT")
        self.assertIn("\nexited\n0\n", (self.dest / "B1EXIT.TXT").read_text())
        self.assertIn("CART CHECK", (live / "status").read_text())
        (live / "exit.code").unlink()
        (live / "cartridge.log").write_text("Verified cartridge loader backup. Menu only.\n")
        self.report("RESET")
        self.assertIn("CART LOADER", (live / "status").read_text())
        self.assertIn("phase=RESET", (self.dest / "B1RESET.TXT").read_text())
        self.assertNotIn("\nexited\n", (self.dest / "B1RESET.TXT").read_text())

    def test_late_reader_status_distinguishes_copy_and_empty_media(self):
        live = self.base / "run"
        (live / "cartridge.log").write_text("No disk at the internal reader path\n")
        self.report("LATE")
        self.assertIn("CART NONE", (live / "status").read_text())
        for message, flag in (
            ("No supported nonempty cartridge ROM visible", "EMPTY"),
            ("Multiple games found.", "MULTI"),
            ("Late archive declined", "CHECK"),
            ("Untitled cartridge backup declined", "CHECK"),
            ("Verified untitled cartridge backup. Menu only.", "COPIED"),
            ("Verified late cartridge backup", "COPIED"),
            ("Verified cartridge loader backup. Menu only.", "LOADER"),
            ("Verified cartridge loader backup. Menu only.\nReader release unconfirmed", "CHECK"),
            ("Verified late cartridge backup\nReader zero-write check failed", "CHECK"),
            ("Archive skipped. Using read-only reader.\nReader isolation lost", "CHECK"),
            ("Reader partition unavailable", "CHECK"),
            ("Reader reports no media", "EMPTY"),
            ("Verified late cartridge backup\nRead-only reader mount released", "COPIED"),
        ):
            (live / "reader-late.log").write_text("Reader candidate sda1\n" + message + "\n")
            self.report("CART")
            self.assertIn(message, (self.dest / "B1CART.TXT").read_text())
            self.assertIn("CART " + flag, (live / "status").read_text())
        (live / "cartridge.log").write_text("Reader candidate sda1\nMultiple games found.\n")
        self.report("EXIT")
        self.assertIn("CART MULTI", (live / "status").read_text())

    def test_full_or_wrong_storage_and_unowned_directory(self):
        self.report("BAD", 2)
        (self.base / "wrong").touch()
        self.report(expected=1)
        (self.base / "wrong").unlink()
        self.stub("df", 'echo "dev 9999 9998 1 99% user"')
        self.report(expected=1)
        self.assertFalse(self.dest.exists())
        self.stub("df", 'echo "dev 10000 1 9999 1% user"')
        self.dest.mkdir()
        self.report(expected=1)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_old_report_survives_failure_and_links(self):
        self.report()
        old = self.dest / "B1START.TXT"
        data = old.read_bytes()
        self.stub("mv", "exit 1")
        self.report(expected=1)
        self.assertEqual(old.read_bytes(), data)
        self.assertFalse(list(self.dest.glob(".report-*")))
        (self.base / "bin/mv").unlink()
        (self.dest / "B1EXIT.TXT").symlink_to(old)
        self.report("EXIT", 1)
        self.assertEqual(old.read_bytes(), data)

    def test_on_screen_capture_status_uses_only_fixed_words(self):
        live = self.base / "run"
        (live / "storage.log").write_text("ROMS: verified read-only FAT\n")
        (live / "cartridge.log").write_text(
            "Reader candidate sda1\nUnsupported private title\n"
        )
        self.report("READY")
        self.assertEqual(
            (live / "status").read_text(),
            "ROMS OK  LOG WAIT  KERNEL WAIT  CART CHECK\n",
        )
        (live / "boot-copy.log").write_text("Saved SQBOOT.IMG 8388608 bytes\n")
        (live / "cartridge.log").write_text("Launching verified local copy\n")
        self.report("LATE")
        self.assertEqual(
            (live / "status").read_text(), "ROMS OK  LOG OK  KERNEL OK  CART COPIED\n"
        )

    def test_report_parent_cannot_be_redirected(self):
        self.dest.symlink_to(self.base / "etc", target_is_directory=True)
        self.report(expected=1)
        self.assertFalse((self.base / "etc/FORMAT.TXT").exists())

    def test_saved_video_failure_and_live_fallback_are_distinct(self):
        live = self.base / "run"
        (live / "video-failure.log").write_text(
            "[WARN] [DRM]: Couldn't find DRM encoder.\nerror token=HIDDEN\n"
        )
        (live / "recovery.log").write_text("Opening the stock 1.7.4 menu once.\n")
        self.report("LATE")
        text = (self.dest / "B1LATE.TXT").read_text()
        self.assertIn("Opening the stock 1.7.4 menu once.", text)
        self.assertIn("[Primary frontend video failure]", text)
        self.assertLess(
            text.index("Couldn't find DRM encoder."), text.index("[Stock menu]")
        )
        self.assertLess(text.index("[Stock menu]"), text.index("ALSA: ready"))
        self.assertNotIn("HIDDEN", text)
