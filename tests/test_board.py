"""Check how the SDK packages and older board overlay interact at finalization."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SDK = REPO / "buildroot"
BOARD = SDK / "board/rockchip/rk3128/fs-overlay"


@unittest.skipUnless(
    sys.platform.startswith("linux"), "legacy Board post-build hook requires Linux"
)
class BoardTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory(prefix="retron-sdk-")
        self.addCleanup(staging.cleanup)
        out = Path(staging.name)
        self.target = out / "target"
        self.cfg = out / ".config"
        shutil.copyfile(SDK / "configs/rockchip_rk3128_brk01_defconfig", self.cfg)
        self.env = dict(
            os.environ, BASE_DIR=str(out), TARGET_DIR=str(self.target), BR2_CONFIG=str(self.cfg)
        )
        inputs = {
            "etc/inittab": "board/rockchip/common/base/etc/inittab",
            "etc/init.d/rcK": "package/initscripts/init.d/rcK",
            "etc/init.d/S21mountall.sh": "package/rockchip/partinit/S21mountall.sh",
            "etc/init.d/S50ui": "package/hyperkin-loading/src/S50ui",
            "etc/init.d/S50usbdevice": "package/rockchip/usbdevice/S50usbdevice",
            "etc/init.d/S99input-event-daemon": "package/input-event-daemon/S99input-event-daemon",
            "lib/udev/rules.d/61-sd-cards-auto-mount.rules": "package/rockchip/partinit/61-sd-cards-auto-mount.rules",
        }
        for name in (
            "etc/init.d/S50retroarch",
            "etc/input-event-daemon.conf",
            "etc/reset-btn.sh",
            "etc/init.d/S22mountroms",
            "etc/init.d/S99debuglog",
            "etc/check_dumper.sh",
            "usr/bin/drm-hotplug.sh",
            "lib/udev/rules.d/usbmount.rules",
        ):
            inputs[name] = BOARD / name
        for dest, source in inputs.items():
            path = self.target / dest
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SDK / source, path)
        self.hook = ["bash", "build/post.sh", self.target, "--retron-sq"]

    def post(self, success=True):
        result = subprocess.run(
            self.hook, cwd=SDK, env=self.env, check=False, text=True, capture_output=True
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertEqual((self.target / "timestamp").is_file(), success)

    def test_replaces_competing_package_hooks_and_is_repeatable(self):
        self.post()
        self.post()
        for name in (
            "etc/init.d/S12splash",
            "etc/sq-unleashed.png",
            "etc/init.d/S21mountall.sh",
            "etc/init.d/S50retroarch",
            "usr/bin/drm-hotplug.sh",
        ):
            self.assertEqual(
                (self.target / name).read_bytes(), (REPO / "cfw/overlay" / name).read_bytes()
            )
        for name in ("S50ui", "S50usbdevice", "S22mountroms", "S99debuglog"):
            self.assertIn("exit 0", (self.target / "etc/init.d" / name).read_text())
        self.assertIn("mount -o remount,ro /", (self.target / "etc/inittab").read_text())
        self.assertNotIn(b"\r", (self.target / "etc/init.d/rcK").read_bytes())

    def test_refuses_unrelated_board_before_installing(self):
        self.cfg.write_text('BR2_ROOTFS_OVERLAY="board/unrelated"\n')
        self.post(False)
        self.assertFalse((self.target / "etc/retron-storage.sh").exists())

    def test_refuses_linked_target_before_installing(self):
        outside = self.target.parent / "elsewhere"
        outside.mkdir()
        (self.target / "etc/default").symlink_to(outside)
        self.post(False)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.target / "etc/retron-storage.sh").exists())


if __name__ == "__main__":
    unittest.main()
