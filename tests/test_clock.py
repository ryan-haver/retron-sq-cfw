"""Exercise the cold-boot time fallback without reading or changing the host clock."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "cfw/overlay/usr/bin/sq-clock"
STAMP = 1797290000


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux shell fixture")
class Clock(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-clock-")
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name)
        self.run_dir = root / "run"
        self.log = self.run_dir / "clock.log"
        self.report = root / "user/SQREPORT"
        self.report.mkdir(parents=True)
        self.run_dir.mkdir()
        self.time = root / "now"
        self.time.write_text("3\n")
        self.build = root / "build"
        self.build.write_text("SQ test\n")
        os.utime(self.build, (STAMP, STAMP))
        self.script = root / "clock"
        (root / "storage").write_text(
            'USERDATA="$BOX/user"\nuserdata_ready() { [ ! -e "$BOX/wrong" ]; }\n'
        )
        # Bind every date call to the fake binary, even if PATH is reset.
        self.script.write_text(
            SOURCE.read_text().replace("/etc/retron-storage.sh", str(root / "storage"))
            .replace("/sys/class/rtc/rtc0", str(root / "rtc"))
            .replace("/run/retron", str(self.run_dir))
            .replace("/etc/sq-build", str(self.build))
            .replace("date -u", '"$BOX/date" -u')
        )
        fake = root / "date"
        fake.write_text("""#!/bin/sh
            case "$2" in
                +%s) cat "$BOX/now" ;;
                -s)
                    echo "$3" >> "$BOX/changes"
                    if [ -f "$BOX/no-set" ]; then exit 0; fi
                    echo "${3#@}" > "$BOX/now" ;;
                *) exit 2 ;;
            esac
        """)
        fake.chmod(0o755)

    def call(self, action):
        subprocess.run(["sh", self.script, action], check=True, timeout=5,
                       env={"BOX": str(self.root), "PATH": "/usr/bin:/bin"})

    def prior(self, stamp=STAMP + 900, phase="EXIT", boot=5):
        (self.report / "FORMAT.TXT").write_text("RetroN SQ reports v1\n")
        (self.report / "COUNT.TXT").write_text("5\n")
        f = self.report / ("B1" + phase + ".TXT")
        f.write_text(f"RetroN SQ report v1\nboot={boot}\nphase={phase}\n\n[end]\n")
        os.utime(f, (stamp, stamp))
        return f

    def test_missing_rtc_uses_build_then_last_verified_report(self):
        self.prior()
        self.prior(STAMP + 1100, "LATE")
        self.prior(STAMP + 2000, "READY", boot=1)
        self.call("start")
        self.assertEqual(int(self.time.read_text()), STAMP)
        self.call("resume")
        self.assertEqual(int(self.time.read_text()), STAMP + 1101)
        self.assertIn("clock_boot_unix=3\n", self.log.read_text())
        self.assertIn("rtc0=absent\n", self.log.read_text())
        self.assertIn("clock_resumed_from=" + str(STAMP + 1100), self.log.read_text())
        self.call("start")
        self.call("resume")
        self.assertEqual(len((self.root / "changes").read_text().splitlines()), 2)

    def test_kernel_time_and_rtc_are_preserved(self):
        self.prior()
        rtc = self.root / "rtc"
        rtc.mkdir()
        (rtc / "name").write_text("rk808-rtc private-id\n")
        (rtc / "hctosys").write_text("1\n")
        self.time.write_text(str(STAMP - 1))
        self.call("start")
        self.call("resume")
        self.assertFalse((self.root / "changes").exists())
        text = self.log.read_text()
        self.assertIn("clock_source=kernel", text)
        self.assertIn("rtc0_driver=rk808-rtc", text)
        self.assertIn("rtc0_hctosys=1", text)
        self.assertNotIn("private", text)

    def test_reject_invalid_times_and_incomplete_reports(self):
        self.prior(123)
        self.prior(STAMP - 100, "READY")
        self.prior(2147483647, "LATE")
        self.prior(STAMP + 1000, "START").write_text("partial\n")
        self.call("start")
        self.call("resume")
        self.assertEqual(int(self.time.read_text()), STAMP)
        self.assertNotIn("resumed", self.log.read_text())

    def test_no_report_access_on_wrong_mount_or_restart(self):
        self.prior()
        self.call("start")
        (self.root / "wrong").touch()
        self.call("resume")
        (self.root / "wrong").unlink()
        (self.run_dir / "report.number").touch()
        self.call("resume")
        self.assertEqual(int(self.time.read_text()), STAMP)

    def test_reject_links_and_unrecognized_format(self):
        file = self.prior()
        real = self.root / "external"
        file.rename(real)
        file.symlink_to(real)
        self.call("start")
        self.call("resume")
        file.unlink()
        os.link(real, file)
        self.call("resume")
        file.unlink()
        real.rename(file)
        (self.report / "FORMAT.TXT").write_text("foreign\n")
        self.call("resume")
        self.assertEqual(int(self.time.read_text()), STAMP)

    def test_success_exit_does_not_prove_time_was_set(self):
        (self.root / "no-set").touch()
        self.prior()
        self.call("start")
        self.call("resume")
        self.assertIn("clock_source=unset", self.log.read_text())
        self.assertEqual(int(self.time.read_text()), 3)

    def test_invalid_build_date_is_nonfatal(self):
        os.utime(self.build, (100, 100))
        self.call("start")
        self.assertIn("clock_source=unset", self.log.read_text())
        self.assertFalse((self.root / "changes").exists())


if __name__ == "__main__":
    unittest.main()
