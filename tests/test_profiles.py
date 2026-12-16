"""Check the optional profile installers against the shipped core profiles."""

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEVICE = REPO / "scripts/device"
OVERLAY = REPO / "cfw/overlay/userdata"
sys.path.insert(0, str(REPO / "scripts/build"))
from prepare_release import check_handheld_remaps


@unittest.skipUnless(sys.platform.startswith("linux"), "POSIX shell and permission tests")
class ProfileTests(unittest.TestCase):
    def setUp(self):
        staging = tempfile.TemporaryDirectory(prefix="retron-profiles-")
        self.addCleanup(staging.cleanup)
        self.directory = Path(staging.name)
        self.config = self.directory / "test folder" / "config"

    def deploy(self, which="audio", source=DEVICE, success=True):
        result = subprocess.run(
            ["sh", source / f"deploy_{which}_fixes.sh", self.config],
            text=True,
            capture_output=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_matches_overlay_and_repeated_install_preserves_other_files(self):
        for which in ("audio", "gpsp"):
            self.deploy(which)
            self.deploy(which, OVERLAY)
        for core in ("Gambatte", "Snes9x 2005", "gpSP"):
            for extension in ("cfg", "opt"):
                file = Path(core) / f"{core}.{extension}"
                actual = self.config / file
                self.assertEqual(
                    actual.read_bytes(), (OVERLAY / "retroarch/config" / file).read_bytes()
                )
                self.assertEqual(stat.S_IMODE(actual.stat().st_mode), 0o644)
        unrelated = self.config / "Gambatte/notes"
        unrelated.write_text("user file")
        os.chmod(unrelated, 0o600)
        self.deploy()
        self.assertEqual(stat.S_IMODE(unrelated.stat().st_mode), 0o600)

    def test_handheld_buttons_match_the_sq_pad_for_both_players(self):
        shutil.copytree(OVERLAY / "retroarch/config/remaps", self.config / "remaps")
        check_handheld_remaps(self.config)
        for core in ("gpSP", "Gambatte"):
            path = self.config / "remaps" / core / f"{core}.rmp"
            original = path.read_text()
            for player in (1, 2):
                for button, source, swapped in (("a", "8", "0"), ("b", "0", "8")):
                    key = f"input_player{player}_btn_{button}"
                    for replacement in (f'{key} = "{swapped}"', "", f'{key} = "{source}"\n' * 2):
                        path.write_text(original.replace(f'{key} = "{source}"', replacement))
                        with self.assertRaisesRegex(ValueError, f"{core} remap: {key}"):
                            check_handheld_remaps(self.config)
                    path.write_text(original)

    def test_conflict_stops_before_partial_install(self):
        older = self.config / "Gambatte/Gambatte.opt"
        older.parent.mkdir(parents=True)
        older.write_text("keep this")
        self.deploy(success=False)
        self.assertEqual(older.read_text(), "keep this")
        self.assertFalse((self.config / "Snes9x 2005").exists())

    def test_refuses_linked_parent_directory_or_profile(self):
        elsewhere = self.directory / "personal"
        elsewhere.mkdir()
        self.config.parent.symlink_to(elsewhere)
        self.deploy("gpsp", success=False)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.config.parent.unlink()
        self.config.mkdir(parents=True)
        core = self.config / "gpSP"
        core.symlink_to(elsewhere)
        self.deploy("gpsp", success=False)
        core.unlink()
        core.mkdir()
        (core / "gpSP.opt").symlink_to(elsewhere / "nonexistent")
        self.deploy("gpsp", success=False)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertFalse((core / "gpSP.cfg").exists())


if __name__ == "__main__":
    unittest.main()
