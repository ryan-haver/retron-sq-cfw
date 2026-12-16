"""Exercise the SQ boot artwork and viewer without a display or a card."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/build"))
import prepare_release


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux init and file modes")
class SplashTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-splash-")
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        prepare_release.install_splash(root)
        self.hook = root / "etc/init.d/S12splash"
        self.logo = root / "etc/sq-unleashed.png"
        self.log = root / "run/retron/splash.log"
        self.marker = root / "run/retron/splash.time"
        self.clock = root / "uptime"
        self.clock.write_text("3.40 7.40\n")
        self.fb = root / "sys/class/graphics/fb0"
        self.hdmi = root / "sys/class/drm/card0-HDMI-A-1"
        self.viewer = root / "usr/bin/fbv"
        for folder in self.fb, self.hdmi, self.viewer.parent, root / "dev":
            folder.mkdir(parents=True)
        (root / "dev/fb0").symlink_to("/dev/null")
        (self.fb / "bits_per_pixel").write_text("32\n")
        (self.fb / "pan").write_text("0,0")  # A commit adds a newline.
        (self.hdmi / "status").write_text("connected\n")
        (self.hdmi / "enabled").write_text("disabled\n")
        self.viewer.write_text(
            '#!/bin/sh\nread -r key && exit 1\n'
            'echo "$FRAMEBUFFER $*" > "$BOX/call"\n'
            'case "$MODE" in error) exit 1 ;; warning) echo "mmap failed" >&2 ;; esac\n'
        )
        self.viewer.chmod(0o755)
        sleeper = root / "usr/bin/sleep"
        sleeper.write_text('#!/bin/sh\necho "$1" >> "$BOX/pauses"\n')
        sleeper.chmod(0o755)

    def invoke(self, action="start", mode=""):
        hook = self.hook.read_text()
        hook = hook.replace("/proc/uptime", str(self.clock))
        for path in ("/sys/", "/dev/fb0", "/usr/bin/fbv", "/run/retron", "/etc/"):
            hook = hook.replace(path, str(self.root) + path)
        result = subprocess.run(
            ["sh", "-c", hook, "S12splash", action],
            env=dict(os.environ, BOX=str(self.root), MODE=mode,
                     PATH=f"{self.viewer.parent}:/usr/bin:/bin"),
            input=b"no interactive viewer\n", capture_output=True, timeout=3,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_installed_720p_png_and_early_one_shot(self):
        self.assertTrue(os.access(self.hook, os.X_OK))
        self.assertEqual(self.logo.stat().st_mode & 0o777, 0o644)
        self.assertEqual(
            self.logo.read_bytes()[:29],
            b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR\0\0\x05\0\0\0\x02\xd0\x08\x02\0\0\0",
        )
        self.assertTrue("S10udev" < self.hook.name < "S21mountall.sh")
        self.invoke("stop")
        self.assertFalse(self.log.exists())
        self.invoke()
        self.assertEqual(
            (self.root / "call").read_text(),
            f"{self.root}/dev/fb0 -c -u -i -f -s 1 {self.logo}\n",
        )
        self.assertEqual((self.fb / "pan").read_text(), "0,0\n")
        self.assertIn("SQ Unleashed drawn", self.log.read_text())

    def test_active_output_keeps_its_mode(self):
        (self.hdmi / "enabled").write_text("enabled\n")
        self.invoke()
        self.assertIn("drawn", self.log.read_text())
        self.assertEqual((self.fb / "pan").read_text(), "0,0")

    def test_cold_start_counts_setup_and_holds_once(self):
        self.invoke()
        self.assertEqual(self.marker.read_text(), "3.40 2.50\n")
        self.clock.write_text("6.20 8.30\n")
        self.invoke("handoff")
        self.invoke("handoff")
        self.invoke("stop")
        self.assertFalse(self.marker.exists())
        self.assertEqual((self.root / "pauses").read_text(), "2.70\n")
        self.assertIn("SQ splash hold 2.70 seconds", self.log.read_text())

    def test_active_monitor_has_three_second_target_and_delay_is_bounded(self):
        self.invoke()
        self.invoke("handoff")
        (self.hdmi / "enabled").write_text("enabled\n")
        self.invoke()
        self.clock.write_text("4.65 9.80\n")
        self.invoke("handoff")
        self.assertEqual((self.root / "pauses").read_text(), "3.00\n1.75\n")

    def test_no_wait_on_slow_setup_failed_draw_unplug_or_bad_clock(self):
        for now in ("9.01 9.40", "2.00 7.40", "unexpected"):
            self.clock.write_text("3.40 7.40\n")
            self.invoke()
            self.clock.write_text(now + "\n")
            self.invoke("handoff")
            self.assertFalse(self.marker.exists())
        self.clock.write_text("4.40 7.40\n")
        self.invoke(mode="error")
        self.invoke("handoff")
        self.invoke()
        (self.hdmi / "status").write_text("disconnected\n")
        self.invoke("handoff")
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.root / "pauses").exists())

    def test_no_display_or_wrong_depth_skips_viewer(self):
        for status, depth in (("disconnected", "32"), ("connected", "16")):
            (self.hdmi / "status").write_text(status)
            (self.fb / "bits_per_pixel").write_text(depth)
            self.invoke()
            self.assertIn("skipped", self.log.read_text())
            self.assertFalse((self.root / "call").exists())

    def test_viewer_or_activation_failure_does_not_fail_boot(self):
        for mode in ("error", "warning"):
            self.invoke(mode=mode)
            self.assertIn("viewer failed", self.log.read_text())
            self.assertEqual((self.fb / "pan").read_text(), "0,0")
        (self.fb / "pan").write_text("0,720\n")
        self.invoke()
        self.assertIn("activation unavailable", self.log.read_text())
        self.assertEqual((self.fb / "pan").read_text(), "0,720\n")

    def test_modified_artwork_rejected_before_install(self):
        self.logo.write_bytes(b"bad data")
        target = self.root / "other"
        with patch.object(prepare_release, "OVERLAY", self.root):
            with self.assertRaisesRegex(ValueError, "boot artwork"):
                prepare_release.install_splash(target)
        self.assertFalse(target.exists())

    def test_audit_requires_exact_packed_logo_and_executable_hook(self):
        prepare_release.audit_splash(self.root)
        self.hook.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "splash hook"):
            prepare_release.audit_splash(self.root)
        self.hook.chmod(0o755)
        self.logo.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "boot artwork"):
            prepare_release.audit_splash(self.root)
