"""Exercise the installed entry points under /bin/sh with no device access."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OVERLAY = REPO / "cfw/overlay"
ROOT_ROW = "11 0 0:1 / / ro - squashfs /dev/root ro\n"
P5 = "22 11 179:5 / {dest} rw,nosuid,nodev,noexec - ext2 /dev/mmcblk0p5 rw\n"
P6 = "33 11 179:6 / {dest} ro,nosuid,nodev,noexec - vfat /dev/mmcblk0p6 ro\n"


def put(path, data, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data)
    if executable:
        path.chmod(0o755)


EMULATOR = r"""#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
root = Path(os.environ["FIXTURE"])
def done(*args):
    with (root/"signals").open("a") as f:
        f.write("TERM\n")
    if not (root/"hang").exists():
        (root/"saved").touch()
        sys.exit(0)
if not (root/"unhandled").exists():
    signal.signal(signal.SIGTERM, done)
with (root/"launches").open("a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
if (root/"video-error").exists() and (
        Path(sys.argv[0]).name == "retroarch" or (root/"both-fail").exists()):
    print('[ERROR] [KMS]: Couldn\'t find a suitable DRM device.')
    print('[ERROR] [Video]: Cannot open threaded video driver.. Exiting..')
    print('[ERROR] Fatal error received in: "video_driver_init_internal()"')
    sys.exit(1)
if (root/"early").exists():
    sys.exit(7)
if (root/"fault").exists() and (not (root/"once").exists() or (root/"twice").exists()):
    if not (root/"no-core").exists():
        print('[INFO] [Core]: Loading dynamic libretro core from: "/usr/lib/libretro/gpsp_libretro.so"')
    (root/"once").touch()
    sys.exit(139)
print("x"*200000, flush=True)
print("[INFO] [Core]: Last core before exit", flush=True)
while not (root/"finish").exists():
    time.sleep(.01)
"""


@unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux /proc and POSIX tools")
class Runtime(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="retron-runtime-")
        self.addCleanup(folder.cleanup)
        self.r = r = Path(folder.name)
        self.run_dir = r / "run/retron"
        self.ui = r / "etc/init.d/S50retroarch"
        self.s21 = r / "etc/init.d/S21mountall.sh"
        self.data = r / "userdata"
        self.roms = r / "mnt/sdcard"
        self.cart = r / "media/usb0"
        self.info = r / "mountinfo"
        self.fd = r / "fdinfo"
        self.p5 = P5.format(dest=self.data)
        self.p6 = P6.format(dest=self.roms)
        self.env = dict(os.environ, FIXTURE=str(r), PATH=f"{r}/mock:/usr/bin:/bin")
        for path in (self.data, self.roms, self.cart, r / "run"):
            path.mkdir(parents=True)
        # Rewrite only absolute paths and the test for block nodes. All policy,
        # option parsing, locking, process handling and shell entry points are real.
        paths = {
            "etc/init.d/S50retroarch": "etc/init.d/S50retroarch",
            "etc/init.d/S21mountall.sh": "etc/init.d/S21mountall.sh",
            "etc/check_dumper.sh": "userdata/custom_check_dumper.sh",
            "etc/reset-btn.sh": "userdata/custom_reset-btn.sh",
            "etc/retron-storage.sh": "etc/retron-storage.sh",
            "usr/bin/cartridge_mount.sh": "usr/bin/cartridge_mount.sh",
            "usr/bin/sq-reader-watch": "usr/bin/sq-reader-watch",
        }
        for installed, source in paths.items():
            script = (OVERLAY / source).read_text()
            for name in (
                "/etc/",
                "/usr/bin/",
                "/usr/lib/",
                "/sys/",
                "/run/retron",
                "/mnt/sdcard",
                "/media/usb0",
            ):
                script = script.replace(name, str(r) + name)
            # Only redirect the mount path. A marker like
            # /run/retron/userdata.unmounted is already under the fixture.
            script = re.sub(r"/userdata(?=/|[\s\"']|$)", str(r / "userdata"), script)
            script = script.replace("DEV=/dev\n", f"DEV={r}/dev\n")
            script = script.replace("/proc/self/mountinfo", str(self.info))
            script = script.replace("/proc/self/fdinfo/3", str(self.fd))
            script = script.replace("[ -b ", "[ -f ")
            put(r / installed, script, True)
        put(r / "usr/bin/retroarch", EMULATOR, True)
        put(r / "usr/bin/drm-hotplug.sh", "#!/bin/sh\nexit 0\n", True)
        put(
            r / "mock/sync",
            '#!/bin/sh\n[ ! -e "$FIXTURE/fail-sync" ] || exit 1\ntouch "$FIXTURE/synced"\n',
            True,
        )
        put(
            r / "mock/stat",
            """#!/bin/sh
case "$3" in
    */media/usb0/*) exec /usr/bin/stat "$@" ;;
    */mmcblk0p5) echo 'b3 5' ;;
    */mmcblk0p6) echo 'b3 6' ;;
    */loop0) echo '7 0' ;;
    */sda) echo '8 0' ;;
    */sdb) echo '8 10' ;;
    */sda1) echo '8 1' ;;
    */sdb1) echo '8 11' ;;
    *) exit 1 ;;
esac
""",
            True,
        )
        put(
            r / "mock/mount",
            """#!/bin/sh
echo "$@" >> "$FIXTURE/mount.calls"
[ -f "$FIXTURE/new.table" ] || exit 1
cp "$FIXTURE/new.table" "$FIXTURE/mountinfo"
echo 'mnt_id: 22' > "$FIXTURE/fdinfo"
""",
            True,
        )
        put(self.info, ROOT_ROW + self.p5)
        put(self.fd, "mnt_id: 22\n")
        put(
            r / "mock/umount",
            """#!/bin/sh
[ "$#" = 1 ] && [ "$1" = "$FIXTURE/userdata" ] || exit 1
echo "$1" >> "$FIXTURE/umount.calls"
[ ! -f "$FIXTURE/busy" ] || exit 1
head -n 1 "$FIXTURE/mountinfo" > "$FIXTURE/bare"
mv "$FIXTURE/bare" "$FIXTURE/mountinfo"
echo 'mnt_id: 11' > "$FIXTURE/fdinfo"
""",
            True,
        )
        put(self.data / "retroarch/retroarch.cfg", 'menu_driver = "rgui"\n')
        self.kind = r / "sys/class/block/mmcblk0/device/type"
        put(self.kind, "SD\n")
        self.node = r / "sys/class/block/mmcblk0p5"
        put(self.node / "dev", "179:5\n")
        put(self.node / "uevent", "PARTNAME=userdata\n")
        put(r / "dev/mmcblk0p5", "")
        for core in ("vbam", "mgba", "gpsp"):
            put(r / f"usr/lib/libretro/{core}_libretro.so", "mock")
        self.addCleanup(self.finish)

    def finish(self):
        # Even the nonresponsive fixture exits via its own test flag.
        (self.r / "finish").touch()
        if (self.run_dir / "started").exists():
            for _ in range(200):
                if (self.run_dir / "exited").exists():
                    return
                time.sleep(0.01)
            self.fail("mock emulator did not exit")

    def invoke(self, *args, script=None, status=0, timeout=15):
        result = subprocess.run(
            [script or self.ui, *args],
            env=self.env,
            # The simulated console lives entirely on Linux. Keeping the working
            # directory there avoids a Windows bind-mount lookup on every fork.
            cwd=self.r,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        allowed = status if isinstance(status, tuple) else (status,)
        self.assertIn(result.returncode, allowed, (args, result.stdout, result.stderr))
        return result

    def launches(self):
        return [json.loads(line) for line in (self.r / "launches").read_text().splitlines()]

    def test_bad_mount_evidence_prevents_writes_and_launch(self):
        other = self.p5.replace("22 11", "28 11")
        cases = [
            "",
            "garbage\n",
            self.p5,
            ROOT_ROW + self.p5.replace("ext2", "vfat"),
            ROOT_ROW + self.p5.replace("179:5", "179:6"),
            ROOT_ROW + self.p5.replace(" rw,", " ro,"),
            ROOT_ROW + self.p5.replace(" rw,", " ro,rw,"),
            ROOT_ROW + self.p5.replace(" rw,", " rw,rw,"),
            ROOT_ROW + self.p5.replace(" rw,", " rw,,"),
            ROOT_ROW + self.p5.replace("22 11", "22 4"),
            ROOT_ROW + self.p5.replace(",nodev", ""),
            ROOT_ROW + self.p5.replace(",nosuid", ""),
            ROOT_ROW + self.p5.replace(",noexec", ""),
            ROOT_ROW + self.p5.replace(" rw\n", " ro\n"),
            ROOT_ROW + self.p5.replace(" / ", " /subdirectory "),
            ROOT_ROW + self.p5 + other,
            ROOT_ROW + other + self.p5,
            ROOT_ROW + self.p5 + other.replace(str(self.data), "/other"),
            ROOT_ROW + self.p5 + other.replace(str(self.data), str(self.data / "saves")),
            ROOT_ROW + self.p5 + "unreadable tail\n",
            ROOT_ROW + self.p5 + ROOT_ROW.replace("11 0", "10 0"),
        ]
        for table in cases:
            with self.subTest(table=table):
                put(self.info, table)
                self.invoke("start", script=self.s21, status=1)
                self.invoke("start", status=1)
                self.assertFalse((self.data / "saves").exists())
                self.assertFalse((self.r / "mount.calls").exists())
                self.assertFalse((self.r / "launches").exists())

    def test_identity_mismatch(self):
        for file, wrong in (
            (self.kind, "MMC"),
            (self.node / "dev", "179:6"),
            (self.node / "uevent", "PARTNAME=other"),
            (self.fd, "mnt_id: 11"),
            (self.fd, "mnt_id: 22\nmnt_id: 22"),
        ):
            with self.subTest(file=file):
                previous = file.read_text()
                put(file, wrong + "\n")
                self.invoke("start", script=self.s21, status=1)
                self.invoke("menu", status=1)
                put(file, previous)
        self.fd.unlink()
        self.invoke("start", script=self.s21, status=1)
        self.assertFalse((self.r / "mount.calls").exists())
        self.assertFalse((self.data / "saves").exists())

    def test_absent_and_post_mount_verification(self):
        put(self.info, ROOT_ROW)
        put(self.fd, "mnt_id: 11\n")
        self.invoke("start", script=self.s21, status=1)
        put(self.r / "new.table", ROOT_ROW + self.p5.replace("ext2", "ext4"))
        self.invoke("start", script=self.s21, status=1)
        self.assertFalse((self.data / "saves").exists())
        put(self.info, ROOT_ROW)
        put(self.fd, "mnt_id: 11\n")
        put(self.r / "new.table", ROOT_ROW + self.p5)
        self.invoke("start", script=self.s21)
        self.invoke("start", script=self.s21)
        self.assertTrue((self.data / "saves").is_dir())
        calls = (self.r / "mount.calls").read_text().splitlines()
        self.assertEqual(len(calls), 3)
        self.assertTrue(all("-t ext2 -o rw,noatime,nodev,nosuid,noexec" in s for s in calls))

    def test_save_symlinks_and_missing_config(self):
        (self.data / "saves").symlink_to(self.r / "run")
        self.invoke("start", script=self.s21, status=1)
        self.invoke("start", status=1)
        (self.data / "saves").unlink()
        (self.data / "retroarch/retroarch.cfg").unlink()
        self.invoke("start", status=1)
        self.assertFalse((self.r / "launches").exists())

    def test_menu_game_reset_and_save_isolation(self):
        self.invoke("start", script=self.s21)
        self.invoke("start")
        self.invoke("start")
        self.invoke("status")
        self.assertEqual(len(self.launches()), 1)
        self.assertIn("--menu", self.launches()[0])
        self.assertNotIn("auto_overrides_enable", (self.run_dir / "content.cfg").read_text())
        self.invoke("play", "menu", "wrong", status=2)
        self.invoke("play", "vbam", "busy", status=75)
        self.invoke("stop")
        self.assertTrue((self.r / "synced").exists() and (self.r / "saved").exists())
        self.assertEqual((self.run_dir / "retroarch.log").stat().st_size, 131072)
        last = (self.run_dir / "retroarch.last").read_bytes()
        self.assertEqual(len(last), 32768)
        self.assertTrue(last.endswith(b"Last core before exit\n"))
        self.invoke("play", "vbam", str(self.data / "other.gb"), status=1)
        for name in ("first", "second"):
            game = self.data / f"rom/{name}/A game.gbc"
            put(game, name)
            self.invoke("play", "vbam", str(game))
            self.assertEqual(self.launches()[-1][-1], str(game))
            digest = hashlib.sha256(name.encode()).hexdigest()
            self.assertIn(digest, (self.run_dir / "content.cfg").read_text())
            self.assertIn(
                'auto_overrides_enable = "false"', (self.run_dir / "content.cfg").read_text()
            )
            for directory in ("saves", "states"):
                self.assertTrue((self.data / directory / digest).is_dir())
            self.invoke("stop")
        self.invoke("menu")
        self.invoke(script=self.r / "etc/reset-btn.sh")
        self.assertEqual(len(self.launches()), 5)
        self.invoke("stop")
        self.assertEqual((self.r / "signals").read_text().splitlines(), ["TERM"] * 5)

    def test_reset_waits_for_exit_and_publishes_only_the_complete_probe(self):
        self.invoke("menu")
        put(self.run_dir / "cartridge.log", "old result\n")
        put(self.run_dir / "reader-late.log", "old archive\n")
        put(self.run_dir / "report.late", "")
        # The SQ 03 launcher let the new probe truncate cartridge.log while
        # the previous EXIT report read it, leaving CART CHECK on screen.
        put(self.r / "usr/bin/sq-report", """#!/bin/sh
live=$FIXTURE/run/retron
if [ "$1" = EXIT ]; then
    cat "$live/exit.code" > "$FIXTURE/exit-observed"
    sleep 0.4
fi
cp "$live/cartridge.log" "$FIXTURE/$1.log"
echo "$1" >> "$FIXTURE/reports"
""", True)
        put(self.r / "usr/bin/cartridge_mount.sh", """#!/bin/sh
echo 'Reader candidate sda1' >&2
cp "$FIXTURE/run/retron/cartridge.log" "$FIXTURE/during"
echo 'Verified cartridge loader backup. Menu only.' >&2
exit 1
""", True)
        self.invoke("reset")
        self.assertEqual((self.r / "reports").read_text(), "EXIT\nRESET\n")
        self.assertEqual((self.r / "exit-observed").read_text(), "0\n")
        for name in ("during", "EXIT.log"):
            self.assertEqual((self.r / name).read_text(), "old result\n")
        self.assertIn("Verified cartridge loader", (self.r / "RESET.log").read_text())
        self.assertFalse((self.run_dir / "reader-late.log").exists())
        self.assertFalse((self.r / "umount.calls").exists())
        self.assertEqual(self.launches()[-1][-1], "--menu")
        self.invoke("stop")

    def test_clean_quit_unmounts_only_userdata_and_reset_reopens_verified_card(self):
        self.invoke("menu")
        put(self.run_dir / "report.late", "")
        put(self.r / "new.table", ROOT_ROW + self.p5)
        self.finish()
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.data}\n")
        self.assertTrue((self.run_dir / "userdata.unmounted").is_file())
        (self.r / "finish").unlink()
        self.kind.write_text("MMC\n")
        self.invoke("reset", status=1)
        self.assertFalse((self.r / "mount.calls").exists())
        self.kind.write_text("SD\n")
        self.invoke("reset")
        self.assertFalse((self.run_dir / "userdata.unmounted").exists())
        self.assertIn("mmcblk0p5", (self.r / "mount.calls").read_text())
        self.assertEqual(len(self.launches()), 2)
        self.invoke("stop")
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.data}\n")

    def test_quit_never_forces_busy_media_or_unmounts_during_startup(self):
        self.invoke("menu")
        self.finish()
        self.assertFalse((self.r / "umount.calls").exists())
        (self.r / "finish").unlink()
        self.invoke("menu")
        put(self.run_dir / "report.late", "")
        put(self.r / "busy", "")
        self.finish()
        self.assertFalse((self.run_dir / "userdata.unmounted").exists())
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.data}\n")
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)

    def test_automatic_local_archive_shares_menu_progress_and_core_list(self):
        value = "homebrew"
        digest = hashlib.sha256(value.encode()).hexdigest()
        game = self.data / f"rom/Nintendo - Game Boy/Example [{digest[:12]}].gb"
        put(game, value)
        put(self.data / "gb.txt", "Example.gb\n")
        put(self.r / "usr/bin/cartridge_mount.sh", f"#!/bin/sh\necho '{game}'\n", True)
        self.invoke("start")
        self.assertEqual(self.launches()[-1][-1], str(game))
        self.assertIn("mgba_libretro.so", self.launches()[-1][-2])
        self.assertNotIn("savefile_directory", (self.run_dir / "content.cfg").read_text())
        self.invoke("stop")
        put(game, "different")
        self.invoke("start", status=1)
        self.assertEqual(len(self.launches()), 1)

    def test_hung_emulator_gets_one_term(self):
        (self.r / "hang").touch()
        self.invoke("start")
        # The service intentionally waits 100 times for 100 ms. Allow for the
        # time to spawn each sleep under a loaded host, then verify why it quit.
        result = self.invoke("reset", status=1, timeout=40)
        self.assertIn("Save flush or exit unconfirmed", result.stderr)
        self.assertTrue((self.run_dir / "stop.request").is_file())
        self.assertEqual((self.r / "signals").read_text(), "TERM\n")
        self.assertEqual(len(self.launches()), 1)
        (self.r / "finish").touch()
        self.invoke("stop")
        self.assertEqual((self.r / "signals").read_text(), "TERM\n")

    def test_no_signal_until_frontend_has_an_exit_handler(self):
        (self.r / "unhandled").touch()
        self.invoke("start")
        self.invoke("reset", status=1)
        self.invoke("status")
        self.assertFalse((self.run_dir / "stop.request").exists())
        self.assertEqual(len(self.launches()), 1)
        (self.r / "finish").touch()
        for _ in range(100):
            if (self.run_dir / "exited").is_file():
                break
            time.sleep(0.01)
        self.invoke("stop")

    def test_failed_exit_cannot_trigger_automatic_relaunch(self):
        (self.r / "early").touch()
        self.invoke("start", status=1)
        self.invoke("reset", status=1)
        self.assertEqual(len(self.launches()), 1)

    def prepare_core_fault(self):
        put(self.r / "usr/bin/sq-rescue", EMULATOR, True)
        put(self.r / "usr/bin/sq-report", """#!/bin/sh
echo "$1" >> "$FIXTURE/reports"
if [ "$1" = FAULT ]; then
    [ ! -f "$FIXTURE/no-report" ] || exit 1
    cp "$FIXTURE/run/retron/retroarch.log" "$FIXTURE/fault.log"
fi
""", True)
        (self.r / "fault").touch()

    def test_switch_fault_preserves_report_then_reopens_only_the_menu(self):
        self.prepare_core_fault()
        self.invoke("menu")
        for _ in range(200):
            if len(self.launches()) == 2:
                break
            time.sleep(.01)
        self.assertEqual(len(self.launches()), 2)
        self.assertEqual(self.launches()[1][-1], "--menu")
        self.assertIn("gpsp_libretro", (self.r / "fault.log").read_text())
        self.assertEqual((self.r / "reports").read_text(), "FAULT\n")
        self.invoke("stop")
        self.assertIn("139", (self.run_dir / "recovery.log").read_text())

    def test_second_core_fault_stops(self):
        self.prepare_core_fault()
        (self.r / "twice").touch()
        # The asynchronous service can acknowledge the first PID before
        # either simulated process exits. Check the final state independently.
        self.invoke("menu", status=(0, 1))
        for _ in range(300):
            if (self.run_dir / "exited").is_file():
                break
            time.sleep(.01)
        self.assertEqual(len(self.launches()), 2)
        self.assertEqual((self.run_dir / "exited").read_text(), "139\n")

    def test_fault_recovery_requires_confirmed_sync_and_capture(self):
        self.prepare_core_fault()
        for flag in ("fail-sync", "no-report", "no-core"):
            (self.r / flag).touch()
            self.invoke("menu", status=1)
            self.assertEqual(len(self.launches()), 1)
            (self.r / flag).unlink()
            self.invoke("stop", status=1)
            (self.r / "once").unlink()
            (self.r / "launches").unlink()

    def test_game_fault_never_reloads_a_game_or_a_menu(self):
        self.prepare_core_fault()
        game = self.data / "rom/Game.gba"
        put(game, "example")
        self.invoke("play", "gpsp", str(game), status=1)
        self.assertEqual(len(self.launches()), 1)

    def test_failed_sync_blocks_restart_and_can_be_retried(self):
        failure = self.r / "fail-sync"
        failure.touch()
        self.invoke("start")
        self.invoke("reset", status=1)
        self.assertTrue((self.run_dir / "sync.failed").is_file())
        self.invoke("start", status=1)
        self.assertEqual(len(self.launches()), 1)
        self.assertFalse((self.r / "synced").exists())
        failure.unlink()
        self.invoke("stop")
        self.assertTrue((self.r / "synced").exists())
        self.assertEqual((self.r / "signals").read_text(), "TERM\n")
        self.invoke("menu")
        self.invoke("stop")

    def test_audio_route_keeps_mixer_levels_and_propagates_errors(self):
        script = self.r / "usr/bin/drm-hotplug.sh"
        route = (OVERLAY / "usr/bin/drm-hotplug.sh").read_text()
        route = route.replace("/sys/", str(self.r) + "/sys/").replace(
            "/tmp/alsa_device.cfg", str(self.r / "audio-device")
        )
        put(script, route, True)
        mixer = self.r / "mock/amixer"
        put(mixer, '#!/bin/sh\necho "$@" >> "$FIXTURE/mixer"\n', True)
        hdmi = self.r / "sys/class/drm/card0-HDMI-A-1/status"
        for cable, expected in (("connected", "hdmi"), ("disconnected", "internal")):
            put(hdmi, cable + "\n")
            self.invoke(script=script)
            self.assertEqual((self.r / "audio-device").read_text().strip(), expected)
        self.assertEqual(
            (self.r / "mixer").read_text().splitlines(),
            ["cset name=Playback Path OFF", "cset name=Playback Path HP"],
        )
        put(mixer, "#!/bin/sh\nexit 3\n", True)
        self.invoke(script=script, status=3)

    def test_legacy_entry_point_uses_installed_library_only(self):
        library = self.r / "compat.sh"
        installed = self.r / "etc/check_dumper.sh"
        shim = (REPO / "scripts/device/custom_check_dumper.sh").read_text()
        put(library, shim.replace("/etc/check_dumper.sh", str(installed)))
        self.invoke("-c", '. "$FIXTURE/compat.sh" && RunGame menu', script="/bin/sh")
        self.invoke("-c", '. "$FIXTURE/compat.sh" && KillGame', script="/bin/sh")
        self.assertIn("--menu", self.launches()[0])
        put(installed, library.read_text())
        self.invoke("-c", '. "$FIXTURE/compat.sh"', script="/bin/sh", status=1)
        self.assertEqual(len(self.launches()), 1)

    def test_video_failure_opens_stock_menu_once_without_replaying_game(self):
        put(self.r / "usr/bin/sq-rescue", EMULATOR, True)
        (self.r / "video-error").touch()
        game = self.data / "rom/Fixture.gba"
        put(game, "sample")
        self.invoke("play", "mgba", str(game))
        for _ in range(100):
            if len(self.launches()) == 2:
                break
            time.sleep(0.02)
        self.assertEqual(len(self.launches()), 2)
        self.assertEqual(self.launches()[0][-1], str(game))
        self.assertEqual(self.launches()[1][-1], "--menu")
        self.assertNotIn("-L", self.launches()[1])
        self.assertNotIn("savefile_directory", (self.run_dir / "content.cfg").read_text())
        self.assertIn("1.7.4", (self.run_dir / "recovery.log").read_text())
        self.assertIn("video_driver_init", (self.run_dir / "video-failure.log").read_text())
        self.invoke("status")
        self.invoke("stop")
        self.assertTrue((self.r / "saved").exists())
        self.assertEqual(len(self.launches()), 2)

    def test_second_video_failure_does_not_loop(self):
        put(self.r / "usr/bin/sq-rescue", EMULATOR, True)
        (self.r / "video-error").touch()
        (self.r / "both-fail").touch()
        self.invoke("menu", status=1)
        self.assertEqual(len(self.launches()), 2)
        self.assertEqual((self.run_dir / "exited").read_text().strip(), "1")

    def test_no_menu_recovery_after_failed_sync(self):
        put(self.r / "usr/bin/sq-rescue", EMULATOR, True)
        (self.r / "fail-sync").touch()
        (self.r / "video-error").touch()
        self.invoke("menu", status=1)
        self.assertEqual(len(self.launches()), 1)
        self.assertTrue((self.run_dir / "sync.failed").exists())

    def test_early_exit_and_unconfirmed_pid(self):
        put(self.r / "usr/bin/sq-rescue", EMULATOR, True)
        (self.r / "early").touch()
        self.invoke("menu", status=1)
        self.assertEqual((self.run_dir / "exited").read_text().strip(), "7")
        (self.run_dir / "exited").unlink()
        put(self.run_dir / "game.pid", f"{os.getpid()} 999999999999999\n")
        self.invoke("status", status=1)
        self.invoke("start", status=1)
        self.assertEqual(len(self.launches()), 1)
        (self.run_dir / "started").unlink()

    def test_actual_fdinfo(self):
        # Exercise Linux descriptor inheritance independently of simulated mounts.
        text = (
            (self.r / "etc/retron-storage.sh")
            .read_text()
            .replace(str(self.fd), "/proc/self/fdinfo/3")
        )
        put(self.r / "storage", text)
        fd = os.open(self.data, os.O_RDONLY)
        try:
            rows = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
            mount = next(row.split()[1] for row in rows if row.startswith("mnt_id:"))
        finally:
            os.close(fd)
        put(self.info, ROOT_ROW + self.p5.replace("22 11", mount + " 11"))
        self.invoke("-c", '. "$FIXTURE/storage"; userdata_ready', script="/bin/sh")

    def test_optional_sd_and_internal_cartridge_are_read_only(self):
        # Change only the fixture fdinfo lookup to model multiple distinct mounts.
        lib = self.r / "etc/retron-storage.sh"
        put(lib, lib.read_text().replace('"$FDINFO" 3<', '"$dest/mount-id" 3<'))
        put(self.data / "mount-id", "mnt_id: 22\n")
        put(self.roms / "mount-id", "mnt_id: 33\n")
        put(self.cart / "mount-id", "mnt_id: 44\n")
        put(self.r / "dev/mmcblk0p6", "")
        put(self.r / "sys/class/block/mmcblk0p6/dev", "179:6\n")
        put(self.r / "sys/class/block/mmcblk0p6/uevent", "PARTNAME=ROMS\n")
        put(self.info, ROOT_ROW + self.p5 + self.p6)
        game = self.roms / "Roms/Game Boy/Test.gb"
        put(game, "game")
        self.invoke("start", script=self.s21)
        self.invoke("play", "mgba", str(game))
        self.invoke("stop")
        put(self.info, ROOT_ROW + self.p5 + self.p6.replace(" ro", " rw"))
        self.invoke("play", "mgba", str(game), status=1)
        self.invoke("menu")
        self.assertIn(str(self.data / "rom"), (self.run_dir / "content.cfg").read_text())
        self.invoke("stop")
        usb = self.r / "sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/block/sda"
        put(usb / "sda1/dev", "8:1\n")
        for node, target in (("sda", usb), ("sda1", usb / "sda1")):
            put(self.r / f"dev/{node}", "")
            (self.r / f"sys/class/block/{node}").symlink_to(target)
        cart_row = f"44 11 8:1 / {self.cart} ro,noexec,nodev,nosuid - vfat /dev/sda1 ro\n"
        put(self.info, ROOT_ROW + self.p5 + self.p6 + cart_row)
        put(self.cart / "sample.GBA", "game")
        put(self.cart / "save.srm", "existing")
        self.invoke("start")
        # Even a read-only raw mount must never be used by the probe.
        self.assertIn("--menu", self.launches()[-1])
        self.invoke("stop")
        self.assertEqual((self.cart / "save.srm").read_text(), "existing")
        put(self.cart / "second.gb", "ambiguous")
        self.invoke("start")
        self.assertIn("--menu", self.launches()[-1])
        self.invoke("stop")

    def test_init_continues_after_mount_failure(self):
        hooks = self.r / "isolated"
        put(hooks / "S21mountall.sh", "#!/bin/sh\nexit 1\n", True)
        put(hooks / "S99input", '#!/bin/sh\ntouch "$FIXTURE/input-started"\n', True)
        init = (OVERLAY / "etc/init.d/rcS").read_text().replace("/etc/init.d", str(hooks))
        put(self.r / "rcS", init, True)
        self.invoke(script=self.r / "rcS", status=1)
        self.assertTrue((self.r / "input-started").exists())

    def late_reader(self):
        # Keep the real UI and archive probe separate. Model partition 1
        # appearing only after S50 has returned a working menu.
        self.invoke("start")
        self.assertEqual(self.launches()[0][-1], "--menu")
        lib = self.r / "etc/retron-storage.sh"
        put(lib, lib.read_text().replace('"$FDINFO" 3<', '"$dest/mount-id" 3<'))
        put(self.data / "mount-id", "mnt_id: 22\n")
        put(self.cart / "mount-id", "mnt_id: 44\n")
        usb = self.r / "sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/block/sda"
        put(usb / "sda1/dev", "8:1\n")
        put(usb / "sda1/size", "161792\n")
        for node, target in (("sda", usb), ("sda1", usb / "sda1")):
            put(self.r / f"dev/{node}", "")
            (self.r / f"sys/class/block/{node}").symlink_to(target)
        self.usb = self.r / "sys/bus/usb/devices"
        put(self.usb / "3-1/idVendor", "2e24\n")
        put(self.usb / "3-1/idProduct", "888c\n")
        put(self.usb / "3-1:1.1/bInterfaceClass", "08\n")
        self.reader_mount = f"44 11 7:0 / {self.cart} ro,noexec,nodev,nosuid - vfat /dev/loop0 ro\n"
        put(self.cart / "Test.GBA", "synthetic")
        put(self.r / "usr/bin/sq-archive",
            '#!/bin/sh\n[ "$#" = 2 ] && [ "$1" = sda1 ] && '
            '[ "$2" = "$FIXTURE/media/usb0/Test.GBA" ] || exit 2\n'
            'echo ok >> "$FIXTURE/archives"\n', True)
        put(self.r / "usr/bin/sq-report",
            '#!/bin/sh\necho "$1" >> "$FIXTURE/reports"\n', True)
        self.watcher = self.r / "usr/bin/sq-reader-watch"
        put(self.watcher, self.watcher.read_text().replace("left=60", "left=2"), True)
        put(self.r / "mock/sleep", '#!/bin/sh\n[ "$1" = 5 ] || exec /bin/sleep "$@"\n', True)

        self.loop = self.r / "sys/class/block/loop0"
        self.raw = usb
        self.blank_mapping()
        self.disk_counters(usb)
        put(self.r / "dev/loop0", "")
        put(self.loop / "dev", "7:0\n")
        put(self.r / "mock/insmod", "#!/bin/sh\nexit 1\n", True)
        put(self.r / "mock/busybox", """#!/bin/sh
set -eu
loop="$FIXTURE/sys/class/block/loop0"
echo "$@" >> "$FIXTURE/loop.calls"
[ "$1" = losetup ] && [ "$3" = "$FIXTURE/dev/loop0" ] || exit 1
case "$2" in
    -r)
        [ "$#" = 4 ] && [ -f "$4" ] && [ ! -e "$loop/loop/backing_file" ] || exit 1
        mkdir -p "$loop/loop"
        echo "$4" > "$loop/loop/backing_file"
        echo 1 > "$loop/ro"
        echo 0 > "$loop/loop/offset"
        echo 0 > "$loop/loop/sizelimit"
        echo 161792 > "$loop/size"
        if [ -e "$FIXTURE/mapping-error" ]; then
            field=$(cat "$FIXTURE/mapping-error")
            echo 0 > "$loop/$field"
        fi ;;
    -d)
        [ "$#" = 3 ] && [ -f "$loop/loop/backing_file" ] || exit 1
        rm "$loop/loop/backing_file"
        echo 0 > "$loop/size" ;;
    *) exit 1 ;;
esac
""", True)
        self.probe = self.r / "usr/bin/cartridge_mount.sh"
        put(self.info, ROOT_ROW + self.p5)
        put(self.cart / "mount-id", "mnt_id: 11\n")
        put(self.r / "new.table", ROOT_ROW + self.p5 + self.reader_mount)
        put(self.r / "mock/mount", """#!/bin/sh
[ "$#" = 6 ] && [ "$1 $2 $3 $4" = "-t vfat -o ro,noatime,nodev,nosuid,noexec" ] &&
    [ "$5" = "$FIXTURE/dev/loop0" ] && [ "$6" = "$FIXTURE/media/usb0" ] || exit 1
echo "$5" >> "$FIXTURE/mount.calls"
[ ! -f "$FIXTURE/fail-mount" ] || exit 1
cp "$FIXTURE/new.table" "$FIXTURE/mountinfo"
echo 'mnt_id: 44' > "$6/mount-id"
""", True)
        put(self.r / "mock/umount", """#!/bin/sh
echo "$@" >> "$FIXTURE/umount.calls"
[ "$#" = 1 ] && [ "$1" = "$FIXTURE/media/usb0" ] && [ ! -f "$FIXTURE/busy" ] || exit 1
head -n 2 "$FIXTURE/mountinfo" > "$FIXTURE/bare"
mv "$FIXTURE/bare" "$FIXTURE/mountinfo"
echo 'mnt_id: 11' > "$1/mount-id"
""", True)

    def blank_mapping(self):
        put(self.loop / "size", "0\n")
        (self.loop / "loop/backing_file").unlink(missing_ok=True)

    def disk_counters(self, disk):
        part = disk / (disk.name + "1")
        put(disk / "dev", "8:0\n" if disk.name == "sda" else "8:16\n")
        put(part / "partition", "1\n")
        for node in (disk, part):
            put(node / "stat", "100 0 256 10 0 0 0 0 0 0 0\n")

    def test_reader_requires_known_idle_device_and_clean_counters(self):
        self.late_reader()
        part = self.raw / "sda1"
        for path, value in (
            (self.usb / "3-1/idVendor", "9999"),
            (self.usb / "3-1/idProduct", "888d"),
            (self.usb / "3-1:1.1/bInterfaceClass", "03"),
            (part / "partition", "2"),
            (part / "stat", "100 0 256 10 2 0 2 0 0 0 0"),
            (self.raw / "stat", "100 0 256 10 0 0 2 0 0 0 0"),
            (part / "stat", ""),
            (part / "stat", "1 2 3"),
            (part / "stat", "100 0 256 10 bad 0 0 0 0 0 0"),
            (self.loop / "size", "42"),
            (self.loop / "dev", "8:1"),
            (self.info, ROOT_ROW + self.p5 + self.reader_mount.replace("7:0", "8:1")
             .replace(str(self.cart), "/another").replace("loop0", "sda1")),
            (self.info, ROOT_ROW + self.p5 + self.reader_mount.replace("7:0", "8:0")
             .replace(str(self.cart), "/elsewhere").replace("loop0", "sda")),
        ):
            with self.subTest(path=path, value=value):
                previous = path.read_text()
                put(path, value + "\n")
                result = self.invoke("archive", script=self.probe, status=1)
                if path.name == "stat":
                    self.assertIn("Reader zero-write check failed", result.stderr)
                put(path, previous)
        put(self.loop / "loop/backing_file", "/dev/other\n")
        self.invoke("archive", script=self.probe, status=1)
        self.assertEqual((self.loop / "loop/backing_file").read_text(), "/dev/other\n")
        self.loop.rename(self.loop.with_name("unavailable"))
        self.invoke("archive", script=self.probe, status=1)
        for name in ("archives", "loop.calls", "mount.calls", "umount.calls"):
            self.assertFalse((self.r / name).exists())

    def test_failed_mapping_and_failed_mount_cannot_retry_directly(self):
        self.late_reader()
        for field in ("ro", "size"):
            put(self.r / "mapping-error", field)
            self.invoke("archive", script=self.probe, status=1)
            self.assertFalse((self.loop / "loop/backing_file").exists())
        self.assertFalse((self.r / "mount.calls").exists())
        (self.r / "mapping-error").unlink()
        put(self.r / "fail-mount", "")
        self.invoke("archive", script=self.probe, status=1)
        self.assertFalse((self.loop / "loop/backing_file").exists())
        self.assertEqual((self.r / "mount.calls").read_text(), f"{self.r}/dev/loop0\n")
        self.assertFalse((self.r / "archives").exists())
        self.assertFalse((self.r / "umount.calls").exists())

    def test_reader_detects_new_writes_even_after_a_successful_copy(self):
        self.late_reader()
        put(self.r / "usr/bin/sq-archive", '''#!/bin/sh
echo '10 0 70 0 2 0 2 0 0 0 0' > "$FIXTURE/sys/class/block/sda1/stat"
''', True)
        result = self.invoke("archive", script=self.probe, status=1)
        self.assertIn("Reader zero-write check failed", result.stderr)
        self.assertIn("Reader release unconfirmed", result.stderr)
        self.assertNotIn("Reader writes zero after release", result.stderr)
        self.assertFalse((self.loop / "loop/backing_file").exists())
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)

    def test_reader_revalidates_the_mapping_before_detaching(self):
        self.late_reader()
        put(self.r / "usr/bin/sq-archive", '''#!/bin/sh
echo '/dev/another' > "$FIXTURE/sys/class/block/loop0/loop/backing_file"
''', True)
        result = self.invoke("archive", script=self.probe, status=1)
        self.assertIn("Reader release unconfirmed", result.stderr)
        self.assertNotIn("losetup -d", (self.r / "loop.calls").read_text())
        self.assertFalse((self.r / "umount.calls").exists())

    def test_loader_releases_after_late_archive_and_reset_on_new_disk(self):
        self.late_reader()
        with (self.cart / "Test.GBA").open("wb") as f:
            f.truncate(33554432)
        put(self.r / "mock/sha256sum",
            "#!/bin/sh\necho '9b04f600f6336c0f35f07757c2da45f32016d3bb8c64f83d284a5c6862afa435  -'\n", True)
        put(self.r / "usr/bin/sq-archive", '#!/bin/sh\necho "$1" >> "$FIXTURE/archives"\n', True)
        self.invoke(script=self.watcher)
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)
        # The same internal port can re-enumerate with a different disk number.
        block = self.r / "sys/class/block"
        new = (block / "sda").resolve().with_name("sdb")
        put(new / "sdb1/dev", "8:17\n")
        put(new / "sdb1/size", "161792\n")
        self.disk_counters(new)
        for suffix, target in (("", new), ("1", new / "sdb1")):
            (block / ("sda" + suffix)).unlink()
            (self.r / ("dev/sda" + suffix)).unlink()
            (block / ("sdb" + suffix)).symlink_to(target)
            put(self.r / ("dev/sdb" + suffix), "")
        put(self.r / "new.table", ROOT_ROW + self.p5 + self.reader_mount)
        self.invoke("reset")
        self.assertEqual(self.launches()[-1][-1], "--menu")
        self.assertEqual((self.r / "archives").read_text(), "sda1\nsdb1\n")
        self.assertIn(f"losetup -r {self.r}/dev/loop0 {self.r}/dev/sdb1", (self.r / "loop.calls").read_text())
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.cart}\n" * 2)
        self.assertIn("Read-only reader mount released", (self.run_dir / "cartridge.log").read_text())
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)
        self.invoke("stop")

    def test_empty_rejected_and_copied_reads_release_only_owned_mounts(self):
        self.late_reader()
        game = self.cart / "Test.GBA"
        game.unlink()
        self.invoke("archive", script=self.probe, status=1)
        put(game, "synthetic")
        put(self.r / "usr/bin/sq-archive", "#!/bin/sh\nexit 2\n", True)
        self.invoke("probe", script=self.probe, status=1)
        put(self.r / "usr/bin/sq-archive", '#!/bin/sh\necho "$FIXTURE/userdata/rom/copied.gba"\n', True)
        result = self.invoke("probe", script=self.probe)
        self.assertEqual(result.stdout.strip(), str(self.data / "rom/copied.gba"))
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)
        put(self.info, ROOT_ROW + self.p5 + self.reader_mount)
        put(self.cart / "mount-id", "mnt_id: 44\n")
        self.invoke("archive", script=self.probe, status=1)
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.cart}\n" * 3)
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5 + self.reader_mount)

    def test_changed_hidden_or_conflicting_reader_is_never_detached(self):
        self.late_reader()
        original = ROOT_ROW + self.p5 + self.reader_mount
        put(self.r / "usr/bin/sq-archive", """#!/bin/sh
cp "$FIXTURE/changed" "$FIXTURE/mountinfo"
cp "$FIXTURE/new-id" "$FIXTURE/media/usb0/mount-id"
""", True)
        for table, after in (
            (original.replace("44 11", "46 11"), 46),
            (original, 63),
            (original.replace("7:0 ", "8:17 "), 44),
            (original.replace(" ro", " rw"), 44),
            (original + self.reader_mount.replace("44 11", "46 44"), 46),
            (original + self.reader_mount.replace("44 11", "46 44").replace("usb0 ", "usb0/sub "), 44),
        ):
            self.blank_mapping()
            put(self.info, ROOT_ROW + self.p5)
            put(self.cart / "mount-id", "mnt_id: 11\n")
            put(self.r / "changed", table)
            put(self.r / "new-id", f"mnt_id: {after}\n")
            result = self.invoke("archive", script=self.probe, status=1)
            self.assertIn("Reader release unconfirmed", result.stderr)
        self.assertFalse((self.r / "umount.calls").exists())
        put(self.info, original.replace("7:0 ", "8:17 "))
        result = self.invoke("archive", script=self.probe, status=1)
        self.assertIn("mount or identity check failed", result.stderr)
        self.assertFalse((self.r / "umount.calls").exists())

    def test_busy_reader_is_never_forced(self):
        self.late_reader()
        put(self.r / "busy", "")
        result = self.invoke("archive", script=self.probe, status=1)
        self.assertIn("Reader release unconfirmed", result.stderr)
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.cart}\n")
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5 + self.reader_mount)

    def test_direct_reader_released_only_after_exit_or_failed_launch(self):
        self.late_reader()
        self.invoke("stop")
        put(self.r / "usr/bin/sq-archive", "#!/bin/sh\nexit 1\n", True)
        self.invoke("start")
        self.assertEqual(self.launches()[-1][-1], str(self.cart / "Test.GBA"))
        self.assertFalse((self.r / "umount.calls").exists())
        self.invoke("stop")
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)
        (self.r / "usr/lib/libretro/mgba_libretro.so").unlink()
        self.invoke("start", status=1)
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.cart}\n" * 2)
        self.assertEqual(self.info.read_text(), ROOT_ROW + self.p5)

    def test_late_reader_is_backed_up_once_without_interrupting_ui(self):
        self.late_reader()
        (self.r / "dev/sda1").unlink()
        put(self.r / "mock/sleep",
            '#!/bin/sh\n[ "$1" = 5 ] || exec /bin/sleep "$@"\ntouch "$FIXTURE/dev/sda1"\n', True)
        self.invoke(script=self.watcher)
        self.invoke(script=self.watcher)
        self.assertEqual((self.r / "archives").read_text(), "ok\n")
        self.assertEqual((self.r / "umount.calls").read_text(), f"{self.cart}\n")
        self.assertEqual((self.r / "reports").read_text(), "CART\n")
        self.assertIn("Verified late cartridge backup", (self.run_dir / "reader-late.log").read_text())
        self.assertEqual((self.cart / "Test.GBA").read_text(), "synthetic")
        self.assertEqual(len(self.launches()), 1)
        self.assertFalse((self.r / "signals").exists())
        self.invoke("status")
        self.invoke("stop")

    def test_untitled_reader_entries_are_backup_only(self):
        self.late_reader()
        self.invoke("stop")
        archive = self.r / "usr/bin/sq-archive"
        probe = self.r / "usr/bin/cartridge_mount.sh"
        template = archive.read_text()
        title = self.cart / "Test.GBA"
        put(self.cart / ".ignored.gba", "hidden")
        put(self.cart / ".hidden/.gba", "hidden")
        for name in (".gba", "nested/.Gb", ".gBC"):
            game = self.cart / name
            game.parent.mkdir(exist_ok=True)
            title.rename(game)
            put(archive, template.replace("Test.GBA", name), True)
            for mode, status in (("archive", 0), ("probe", 1)):
                result = self.invoke(mode, script=probe, status=status)
                self.assertEqual(result.stdout, "")
                self.assertIn("Verified untitled cartridge backup. Menu only.", result.stderr)
                self.assertIn("9 bytes", result.stderr)
            put(archive, "#!/bin/sh\nexit 2\n", True)
            result = self.invoke("probe", script=probe, status=1)
            self.assertIn("Untitled cartridge backup declined", result.stderr)
            self.assertEqual(result.stdout, "")
            game.rename(title)
        self.assertEqual((self.r / "archives").read_text(), "ok\n" * 6)

    def test_empty_ambiguous_and_linked_untitled_sources(self):
        self.late_reader()
        self.invoke("stop")
        probe = self.r / "usr/bin/cartridge_mount.sh"
        game = self.cart / ".gba"
        put(game, "second")
        result = self.invoke("probe", script=probe, status=1)
        self.assertIn("Multiple games", result.stderr)
        (self.cart / "Test.GBA").unlink()
        put(game, "")
        put(self.r / "external/.gb", "external")
        (self.cart / "link").symlink_to(self.r / "external")
        (self.cart / ".gbc").symlink_to(self.r / "external/.gb")
        result = self.invoke("archive", script=probe, status=1)
        self.assertIn("Empty untitled cartridge entry", result.stderr)
        self.assertIn("No supported nonempty", result.stderr)
        self.assertFalse((self.r / "archives").exists())

    def test_known_loader_is_archived_without_automatic_launch(self):
        self.late_reader()
        self.invoke("stop")
        # Synthetic placeholder and a fixed digest fixture. No cartridge bytes.
        game = self.cart / "Test.GBA"
        with game.open("wb") as handle:
            handle.truncate(33554432)
        hash_cmd = self.r / "mock/sha256sum"
        put(hash_cmd, "#!/bin/sh\necho '9b04f600f6336c0f35f07757c2da45f32016d3bb8c64f83d284a5c6862afa435  -'\n", True)
        self.invoke(script=self.watcher)
        self.assertIn("Verified cartridge loader backup", (self.run_dir / "reader-late.log").read_text())
        self.invoke("start")
        self.assertEqual(self.launches()[-1][-1], "--menu")
        self.assertIn("Verified cartridge loader backup", (self.run_dir / "cartridge.log").read_text())
        self.assertEqual((self.r / "archives").read_text(), "ok\nok\n")
        self.invoke("stop")
        # A different 32 MiB game with the same name still follows normal selection.
        hash_cmd.unlink()
        (self.r / "usr/bin/sq-archive").unlink()
        self.invoke("start")
        self.assertEqual(self.launches()[-1][-1], str(game))
        self.assertIn("mgba_libretro", self.launches()[-1][-2])
        self.invoke("stop")

    def test_late_probe_requires_known_device_path_and_partition(self):
        self.late_reader()
        for node, wrong in (
            ("3-1/idVendor", "1209"),
            ("3-1/idProduct", "000c"),
            ("3-1:1.1/bInterfaceClass", "03"),
        ):
            path = self.usb / node
            expected = path.read_text()
            put(path, wrong)
            self.invoke(script=self.watcher)
            put(path, expected)
        part = self.r / "sys/class/block/sda1"
        part.unlink()
        part.symlink_to(self.r / "sys/devices/front/usb1/sda1")
        self.invoke(script=self.watcher)
        part.unlink()
        self.invoke(script=self.watcher)
        self.assertFalse((self.r / "archives").exists())
        self.assertFalse((self.r / "reports").exists())
        self.assertFalse((self.r / "mount.calls").exists())
        self.invoke("stop")

    def test_late_probe_respects_reset_and_never_uses_rw_or_ambiguous_media(self):
        import fcntl

        self.late_reader()
        with (self.run_dir / "action.lock").open("r") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.invoke(script=self.watcher)
            self.assertFalse((self.run_dir / "reader-late.log").exists())
        put(self.info, ROOT_ROW + self.p5 + self.reader_mount.replace(" ro", " rw"))
        self.invoke(script=self.watcher)
        report = self.run_dir / "reader-late.log"
        self.assertIn("Read-only FAT mount or identity check failed", report.read_text())
        report.unlink()
        put(self.info, ROOT_ROW + self.p5)
        put(self.cart / "another.gb", "another")
        self.invoke(script=self.watcher)
        self.assertIn("Multiple games", report.read_text())
        self.assertFalse((self.r / "archives").exists())
        self.assertEqual(len(self.launches()), 1)
        self.invoke("stop")


if __name__ == "__main__":
    unittest.main()
