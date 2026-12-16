"""Exercise the private boot report viewer using the real export format."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/device"))
import read_sq_reports as reader
import review_sq_reports as review


def row(number, phase, body):
    header = reader.HEADER + f"boot={number}\nphase={phase}\n".encode()
    return number, phase, header + body + b"\n[end]\n"


class ReportVideo(unittest.TestCase):
    start = b"[INFO] [Video]: Starting threaded video driver..\n"
    runtime = (b'[INFO] [Runtime]: Saving runtime log file: "/userdata/retroarch/'
               b'playlists/logs/FCEUmm/SQ Panel NES.lrtl".\n')
    stats = b"[INFO] Threaded video stats: Frames pushed: 300, Frames dropped: 100.\n"

    @staticmethod
    def block(lines):
        return b"header\n[Media and emulator]\n" + lines + b"\n[Kernel device messages]\n"

    def test_use_two_disjoint_counters_and_skip_unlabelled_menu(self):
        motion = self.runtime.replace(b"Panel", b"Motion")
        record = self.block(self.runtime + self.stats + self.start + self.stats + self.start
                            + motion + self.stats.replace(b"100.", b"0."))
        self.assertEqual(list(review.video_runs(record)), [
            ("FCEUmm / SQ Panel NES", 300, 100), ("FCEUmm / SQ Motion NES", 300, 0)])
        rows = list(review.video_evidence({"EXIT": record}))
        self.assertIn("25.00% of submissions", rows[0])
        self.assertIn("0.00% of submissions", rows[1])
        self.assertIn("EXIT test 2", rows[1])

    def test_keep_snapshots_separate_and_never_add_counts(self):
        record = self.block(self.runtime + self.stats)
        rows = list(review.video_evidence({"CART": record, "EXIT": record}, record))
        self.assertEqual(len(rows), 3)
        for phase, line in zip(("EXIT before RESET", "CART", "EXIT"), rows):
            self.assertIn(phase + " test 1", line)
            self.assertIn("pushed 300, dropped 100", line)

    def test_skip_private_ambiguous_or_partial_intervals(self):
        for gap in (self.runtime, self.start, b"[Stock menu]\n",
                    b"[INFO] [Core]: Loading dynamic libretro core from: private\n",
                    self.runtime.replace(b"SQ Panel NES", b"Private game"),
                    self.stats[:-5] + b"\n"):
            self.assertEqual(list(review.video_runs(self.block(self.runtime + gap + self.stats))), [])
        pair = self.runtime + self.stats
        for data in (self.block(pair.replace(b"SQ Panel NES", b"Private game")),
                     self.block(pair.replace(b"FCEUmm", b"mGBA")), self.block(self.stats),
                     self.block(self.runtime) + pair, pair, self.block(pair)*2,
                     self.block(pair.replace(b"300,", b"4294967296,")),
                     self.block(pair.replace(b"300,", b"0,").replace(b"100.", b"0.")),
                     self.block(pair.replace(b"100.", b"100. trailing"))):
            self.assertEqual(list(review.video_runs(data)), [])


class ReportMemory(unittest.TestCase):
    def test_phase_order_overlaps_and_earlier_exit(self):
        def snapshot(t, shared):
            return (f"/proc/uptime={t}.03 2.00\n[Memory]\nMemAvailable:   115600 kB\n"
                    f"Shmem: {shared} kB\nCmaFree: 0 kB\n[Storage]\n"
                    "Shmem: 77777 kB\n[Media and emulator]\n"
                    "[INFO] [KMS]: SQ front buffers released.\n"
                    "[INFO] [KMS]: SQ front buffers released. hidden\n"
                    "[Kernel device messages]\n"
                    "[INFO] [KMS]: SQ front buffers released.\n").encode()
        logs = {"EXIT": snapshot(905, 4576), "RESET": snapshot(901, 8072)}
        rows = list(review.memory_evidence(logs, snapshot(899, 7111)))
        self.assertEqual(len(rows), 3)
        self.assertIn("EXIT before RESET at 899.03 s", rows[0])
        self.assertIn("RESET at 901.03 s", rows[1])
        self.assertIn("EXIT at 905.03 s", rows[2])
        for i, value in enumerate((7111, 8072, 4576)):
            self.assertIn(f"MemAvailable 115600, Shmem {value}, CmaFree 0", rows[i])
            self.assertNotIn("77777", rows[i])
            self.assertNotIn("hidden", rows[i])
            self.assertTrue(rows[i].endswith("messages in this snapshot 1"))

    def test_omit_ambiguous_and_invalid_metrics(self):
        header = b"/proc/uptime=1.03 1.23\n[Memory]\n"
        invalid = (b"Shmem: 12 kB\nShmem: 22 kB\nSwapFree: -8 kB\nCached: 245 MB\n"
                   b"CmaFree: 12345678901 kB\nSUnreclaim: 1 kB private\n"
                   b"MemAvailable: invalid kB\n[Storage]\nAnonPages: 42 kB\n")
        for log in (header + invalid, b"[Memory]\nShmem: 12 kB\n",
                    header + b"Shmem: 11 kB\n[Memory]\nShmem: 12 kB\n"):
            self.assertEqual(list(review.memory_evidence({"EXIT": log})), [])


class ReportClock(unittest.TestCase):
    def test_label_distinguishes_boot_from_report_time(self):
        for source, extra, text in [
            (b"build", b"", "estimated from firmware build"),
            (b"build", b"clock_resumed_from=1797000000\n", "estimated from last boot report"),
            (b"build", b"clock_resume_failed=1\n", "prior time restore failed"),
            (b"kernel", b"", "kernel time left unchanged"),
            (b"unset", b"", "clock unset"),
        ]:
            block = row(1, "START", b"[Platform]\nrtc0=absent\nclock_source=" + source +
                        b"\n" + extra + b"rtc0_driver=PRIVATE\n[Memory]\nclock_source=kernel")[2]
            summary = "\n".join(review.summarize(1, {"START": block}))
            self.assertIn("rtc0 absent", summary)
            self.assertIn(text, summary)
            self.assertNotIn("PRIVATE", summary)

    def test_omit_missing_or_ambiguous_clock(self):
        self.assertIsNone(review.clock_summary(b"old report\nclock_source=build\n"))
        self.assertIsNone(review.clock_summary(b"\n[Platform]\nclock_source=kernel\nclock_source=build\n"))


class CartridgeCopies(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-copies-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.library = self.root / "library"
        self.manifest = self.library / "manifest.json"
        rom = b"test" * 8192
        save = b"battery!"
        self.game = hashlib.sha256(rom).hexdigest()
        self.battery = hashlib.sha256(save).hexdigest()
        self.parts = ("rom", "Nintendo - Game Boy", f"Private [{self.game[:12]}].gb")
        self.snapshot = ("cart-saves", self.game, self.battery + ".Sav")
        with redirect_stdout(io.StringIO()):
            reader.export_library(Mock(library=lambda: [
                (self.parts, rom), (self.snapshot, save), (("saves", "Private.srm"), b"other")
            ]), self.library)
        self.entries = json.loads(self.manifest.read_bytes())
        self.media = (f"[Media and emulator]\nArchived 32768 bytes {self.game}\n"
                      f"Already archived 8 bytes {self.battery}\n[Kernel device messages]\n"
                      f"Archived 1 bytes {'f'*64}").encode()

    def inspect(self, media=None):
        block = row(1, "CART", self.media if media is None else media)[2]
        return review.archive_evidence(self.root, {1: {"CART": block, "EXIT": block}})

    def test_check_only_archive_copies_and_deduplicate_receipts(self):
        (self.library / "saves" / "Private.srm").unlink()
        result = self.inspect()
        self.assertIn("2 archive files, 1 distinct ROM.", result)
        self.assertIn("confirm 2 of 2", result)
        self.assertNotIn("Private", result)
        self.assertNotIn(self.game, result)
        self.assertIn("remain unconfirmed", result)
        self.assertIn("confirm 0 of 2", self.inspect(b"no retained archive messages"))

    def test_decline_changed_copy_missing_file_and_bad_receipt(self):
        for media in (self.media.replace(b"32768", b"32769"),
                      self.media.replace(self.battery.encode(), b"0"*64)):
            with self.assertRaisesRegex(ValueError, "reported archive"):
                self.inspect(media)
        local = self.library.joinpath(*self.parts)
        local.write_bytes(bytes(32768))
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.inspect()
        local.unlink()
        with self.assertRaisesRegex(ValueError, "unreadable archive") as exc:
            self.inspect()
        self.assertNotIn("Private", str(exc.exception))

    def test_decline_duplicate_or_unexpected_archive_paths(self):
        for entries in (self.entries[1:], self.entries * 2, [], [None],
                        [{**self.entries[0], "path": "../other"}],
                        [{**self.entries[0], "source": "rom/../other"}],
                        [{**self.entries[0], "bytes": True}],
                        [{**self.entries[0], "sha256": self.battery}]):
            self.manifest.write_text(json.dumps(entries))
            with self.assertRaises(ValueError):
                self.inspect()

    def test_battery_parent_must_match_exported_rom(self):
        current = self.library / "cart-saves" / self.game
        current.rename(current.with_name("0"*64))
        self.manifest.write_text(json.dumps(self.entries).replace("cart-saves/" + self.game,
                                                                  "cart-saves/" + "0"*64))
        with self.assertRaisesRegex(ValueError, "no matching ROM"):
            self.inspect()


class DiagnosticSaves(unittest.TestCase):
    raw = (b"RASTATE\x01MEM (\0\0\0SQC1\x01" + bytes(27)
           + (4095).to_bytes(4, "little") + bytes(4) + b"END \0\0\0\0")
    marker = "SQ Hardware Check.srm"
    state = "SQ Hardware Check.state"
    score = "SQ Path.srm"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-saves-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "export"

    def library(self, files, label="card"):
        lib = self.root / label / "library"
        with redirect_stdout(io.StringIO()):
            reader.export_library(Mock(library=lambda: [
                (("states" if name.endswith(".state") else "saves", name), data)
                for name, data in files.items()
            ]), lib)
        return lib.parent

    @staticmethod
    def rzip(raw, trailing=b""):
        block = zlib.compress(raw) + trailing
        return (b"#RZIPv\x01#" + (131072).to_bytes(4, "little")
                + (64).to_bytes(8, "little") + len(block).to_bytes(4, "little") + block)

    def test_readback_matches_battery_state_and_panel_counters(self):
        export = self.library({
            self.marker: b"SQC1\x02" + bytes(27),
            self.state: self.rzip(self.raw),
            self.score: b"SQP\x01\x06\xf9" + bytes(8192 - 6),
            "SQ Panel GB.srm": b"B\x01" + bytes(8190),
            "SQ Panel GBC.srm": b"C\x02" + bytes(8190),
            "SQ Panel NES.srm": b"N\x01" + bytes(8190),
            "SQ Panel SNES.srm": b"S\x02" + bytes(8190),
            "other.srm": b"private",
        })
        (export / "library/saves/other.srm").unlink()
        self.assertEqual(review.diagnostic_saves(export), [
            "SQ Check marker 002", "SQ Check slot 0 marker 001, 12/12 controls at save",
            "SQ Path score 06", "SQ Panel GB FIRST", "SQ Panel GBC SAVED",
            "SQ Panel NES FIRST", "SQ Panel SNES SAVED",
        ])
        self.assertEqual(review.diagnostic_saves(self.library(
            {self.score: b"SQP\x01\x63\x9c" + bytes(32768 - 6)}, "larger"
        )), ["SQ Path score 99"])

    def test_motion_positions_remain_separate_from_panels(self):
        export = self.library({
            "SQ Panel GB.srm": b"B\x02" + bytes(8190),
            "SQ Motion GB.srm": b"\xc2\x01\x00\xff" + bytes(8188),
            "SQ Motion GBC.srm": b"\xc3\x02\x07\xf8" + bytes(8188),
            "SQ Motion NES.srm": b"\xce\x01\x05\xfa" + bytes(8188),
            "SQ Motion SNES.srm": b"\xd3\x02\x0e\xf1" + bytes(8188),
        })
        self.assertEqual(review.diagnostic_saves(export), [
            "SQ Panel GB SAVED", "SQ Motion GB FIRST position 0",
            "SQ Motion GBC AGAIN position 7", "SQ Motion NES FIRST position 5",
            "SQ Motion SNES AGAIN position 14",
        ])

    def test_raw_and_bounded_rzip_state(self):
        self.assertIn("12/12", review.check_state(self.raw))
        self.assertIn("2/12", review.check_state(self.raw[:48] + b"\x81\0" + self.raw[50:]))
        packed = self.rzip(self.raw)
        for invalid in (self.raw[:49] + b"\x10" + self.raw[50:], self.raw[:-1],
                        self.raw.replace(b"SQC1", b"BAD!"), packed[:-1], packed + b"x",
                        self.rzip(self.raw, b"x"), self.rzip(bytes(200000)),
                        packed[:8] + bytes(4) + packed[12:],
                        packed[:24] + bytes(len(packed) - 24), packed[:12] + bytes(8) + packed[20:]):
            with self.assertRaises(ValueError):
                review.check_state(invalid)

    def test_reject_invalid_diagnostic_saves_even_with_correct_hash(self):
        for i, (name, data) in enumerate((
            (self.marker, bytes(32)), (self.marker, b"SQC1"),
            (self.score, b"SQP\x01\x05\xf9" + bytes(8192 - 6)),
            (self.score, b"SQP\x01\x64\x9b" + bytes(8192 - 6)),
            ("SQ Panel GB.srm", b"C\x01" + bytes(8190)),
            ("SQ Panel NES.srm", b"N\x03" + bytes(8190)),
            ("SQ Panel SNES.srm", b"S\x02" + bytes(8189)),
            ("SQ Motion GB.srm", b"B\x01\x02\xfd" + bytes(8188)),
            ("SQ Motion GB.srm", b"\xc2\x03\x02\xfd" + bytes(8188)),
            ("SQ Motion GBC.srm", b"\xc3\x02\x02\xfe" + bytes(8188)),
            ("SQ Motion NES.srm", b"\xce\x02\x0f\xf0" + bytes(8188)),
            ("SQ Motion SNES.srm", b"\xd3\x02\x03\xfc" + bytes(8187)),
            (self.state, bytes(32769)),
        )):
            with self.subTest(i=i), self.assertRaises(ValueError):
                review.diagnostic_saves(self.library({name: data}, str(i)))

    def test_wrong_manifest_entries_and_changed_files(self):
        export = self.library({self.state: self.raw})
        path = export / "library/manifest.json"
        item, = json.loads(path.read_bytes())
        for invalid in ([], {}, [1], [item, item], [dict(item, bytes=63)], [dict(item, bytes=64.0)],
                        [dict(item, source="states/other.state")],
                        [dict(item, path="../outside")], [dict(item, path=[])],
                        [dict(item, sha256="0" * 64)]):
            path.write_text(json.dumps(invalid))
            with self.assertRaises(ValueError):
                review.diagnostic_saves(export)
        path.write_text(json.dumps([item]))
        (export / "library/states" / self.state).write_bytes(self.raw.replace(b"1", b"2"))
        with self.assertRaisesRegex(ValueError, "checksum"):
            review.diagnostic_saves(export)

    def test_skip_non_diagnostic_files_and_refuse_symlink_parents(self):
        private = self.library({"unrelated.srm": b"private"})
        with self.assertRaisesRegex(ValueError, "no diagnostic saves"):
            review.diagnostic_saves(private)
        export = self.library({self.state: self.raw}, "linked")
        folder = export / "library/states"
        saved = folder.rename(folder.with_name("original"))
        try:
            folder.symlink_to(saved, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("creating directory symlinks is unavailable")
        with self.assertRaisesRegex(ValueError, "directory"):
            review.diagnostic_saves(export)


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sq-review-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "export"

    def test_match_only_the_requested_ssh_boots_in_any_order(self):
        a, b = self.root.parent / "ssh1", self.root.parent / "ssh2"
        first = [row(1, "START", b"cold"), row(1, "EXIT", b"closed")]
        second = [row(2, "START", b"ready")]
        reader.export(first, a)
        reader.export(second, b)
        reader.export(first + second + [row(3, "START", b"other")], self.root)
        card = review.read_export(self.root)
        self.assertEqual(review.compare_ssh(card, [b, a]), {1: 2, 2: 1})
        self.assertEqual(review.compare_ssh(card, [b]), {2: 1})
        with self.assertRaisesRegex(ValueError, "multiple SSH exports"):
            review.compare_ssh(card, [a, a])
        with self.assertRaisesRegex(ValueError, "exactly one boot"):
            review.compare_ssh(card, [self.root])
        with self.assertRaisesRegex(ValueError, "four boots"):
            review.compare_ssh(card, [a] * 5)

    def test_compare_rejects_older_exit_missing_phases_and_bad_checksums(self):
        start = row(1, "START", b"cold")
        final = row(1, "EXIT", b"private final status")
        reader.export([start, final], self.root)
        card = review.read_export(self.root)
        for label, rows, message in (
            ("partial", [start], "EXIT missing from SSH"),
            ("extra", [start, final, row(1, "RESET", b"reset")], "RESET missing from card"),
            ("old", [start, row(1, "EXIT", b"private early exit")], "EXIT differs"),
            ("wrong", [row(2, "START", b"other")], "boot 2 is absent"),
        ):
            path = self.root.parent / label
            reader.export(rows, path)
            with self.assertRaisesRegex(ValueError, message) as error:
                review.compare_ssh(card, [path])
            self.assertNotIn("private", str(error.exception))
        (path / "boot-0002-start.txt").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            review.compare_ssh(card, [path])

    def test_pre_reset_video_result_stays_separate_from_final_exit(self):
        common = [row(1, phase, b"ok") for phase in ("START", "READY", "LATE")]
        reset = row(1, "RESET", b"/proc/uptime=101.00 200.00")
        old = row(1, "EXIT", b"/proc/uptime=99.00 196.00\nprivate\n"
                  b"[INFO] [DRM]: SQ HDMI retry: ready after 9 waits.")
        last = row(1, "EXIT", b"/proc/uptime=110.00 212.00\nexited\n0")
        snapshot = self.root.parent / "interim"
        reader.export(common + [reset, old], snapshot)
        reader.export(common + [reset, last], self.root)
        card = review.read_export(self.root)
        previous = review.reset_evidence(card, [snapshot])
        self.assertEqual(list(review.display_events(previous[1])),
                         ["HDMI modes returned after 9 x 100 ms"])
        self.assertEqual(card[1]["EXIT"], last[2])
        with self.assertRaisesRegex(ValueError, "EXIT differs"):
            review.compare_ssh(card, [snapshot])
        with self.assertRaisesRegex(ValueError, "duplicate RESET"):
            review.reset_evidence(card, [snapshot, snapshot])
        with self.assertRaisesRegex(ValueError, "four RESET"):
            review.reset_evidence(card, [snapshot] * 5)

    def test_reset_snapshots_need_matching_phases_and_strict_time_order(self):
        def stamp(phase, seconds):
            return row(1, phase, f"/proc/uptime={seconds}.00 120.00".encode())

        common = [stamp("START", 1), stamp("READY", 6), stamp("LATE", 38), stamp("RESET", 60)]
        reader.export(common + [stamp("EXIT", 70)], self.root)
        final = review.read_export(self.root)
        for i, invalid in enumerate((
            common + [stamp("EXIT", 70)], common + [stamp("EXIT", 60)],
            common + [row(1, "EXIT", b"missing time")],
            common[:-1] + [stamp("EXIT", 50)],
            common + [stamp("EXIT", 50), stamp("FAULT", 45)],
            common[1:] + [stamp("START", 2), stamp("EXIT", 50)],
            common + [stamp("EXIT", 50), row(2, "START", b"new session")],
        )):
            path = self.root.parent / str(i)
            reader.export(invalid, path)
            with self.subTest(i=i), self.assertRaises(ValueError):
                review.reset_evidence(final, [path])

    def test_sd_findings_exclude_usb_and_unrelated_messages(self):
        body = (
            b"Buffer I/O error on dev mmcblk0p5, not in the kernel section\n"
            b"[Kernel device messages]\n"
            b"[    2.02] mmc0: new high speed SDHC card at address 0001\n"
            b"[    3.55] FAT-fs (mmcblk0p6): utf8 is not a recommended IO charset\n"
            b"[    5.11] EXT2-fs (sda1): warning: mounting unchecked fs\n"
            b"mmc1: data error -84\nblk_update_request: I/O error, dev sda, sector 0\n"
            b"Buffer I/O error on dev mmcblk01, logical block 0\n"
        )
        self.assertEqual(review.sd_warnings({"START": body}), [])

    def test_sd_findings_are_scoped_and_do_not_print_paths(self):
        data = (
            b"\n[Kernel device messages]\n"
            b"[   18.01] blk_update_request: I/O error, dev mmcblk0, sector 9\n"
            b"Buffer I/O error on dev mmcblk0p5, logical block 1\n"
            b"[   45.01] mmcblk0: error -110 sending status command, retrying\n"
            b"EXT2-fs (mmcblk0p5): warning: mounting unchecked fs\n"
            b"FAT-fs (mmcblk0p6): Volume was not properly unmounted. /private/title\n"
        )
        text = "\n".join(review.summarize(2, {"START": data, "READY": data}))
        for label in ("I/O error", "controller error", "filesystem warning"):
            self.assertEqual(text.count("system SD " + label), 1)
        self.assertNotIn("private", text)
        self.assertNotIn("system SD", "\n".join(review.summarize(3, {"START": b"\n"})))

    def test_ethernet_id_even_without_driver(self):
        report = (b"/etc/sq-build=SQ universal 05 RetroArch 1.16.0 USB Ethernet \n"
                  b"[USB Ethernet]\nstatus=NO ADAPTER\ndriver=unexpected-name\n"
                  b"[USB topology]\n1-1.2 /sys/devices/platform/10180000.usb/usb1/1-1/1-1.2\n"
                  b"/sys/bus/usb/devices/1-1.2/idVendor=0bda \n"
                  b"/sys/bus/usb/devices/1-1.2/idProduct=8153 \n"
                  b"/sys/bus/usb/devices/1-1.2/bcdDevice=3100 \n"
                  b"/sys/bus/usb/devices/1-1.2/product=private\n")
        text = "\n".join(review.summarize(5, {"LATE": report}))
        self.assertIn("SQ universal 05 ships RetroArch 1.16.0", text)
        self.assertIn("USB Ethernet (LATE) NO ADAPTER, 0bda:8153 rev 3100", text)
        self.assertNotIn("private", text)
        self.assertNotIn("unexpected-name", text)
        self.assertNotIn("8153", review.ethernet_summary(report.replace(b"10180000", b"101e0000")))

    def test_rotation_and_privacy(self):
        reader.export(
            [
                row(
                    3,
                    "LATE",
                    b"ROMS unavailable. Using local userdata.\nNo disk at the internal reader path",
                ),
                row(
                    7,
                    "START",
                    b"/etc/sq-build=SQ universal 02 RetroArch 1.16.0 \n/private/title\x1b[0m",
                ),
                row(
                    7,
                    "READY",
                    b"/sys/class/drm/card0-HDMI-A-1/status=connected \n[DRM]: SQ HDMI route: connector 9\nROMS: verified read-only FAT\nI: Bus=0003 Vendor=1209 Product=000c Version=0111",
                ),
            ],
            self.root,
        )
        boots = review.read_export(self.root)
        self.assertEqual(set(boots), {3, 7})
        summary = "\n".join(review.summarize(7, boots[7]))
        for label in (
            "missing LATE, EXIT",
            "SQ universal 02",
            "HDMI connected",
            "route selected",
            "ROMS mounted read-only",
            "1209:000c",
        ):
            self.assertIn(label, summary)
        for label in (
            "private",
            "title",
            "\x1b",
            "local storage",
            "no internal",
            "exit code",
            "recovery",
        ):
            self.assertNotIn(label, summary)

    def test_failure_and_recovery(self):
        repeated = b"[ 7.1] failed to get edid\n" * 6
        summary = "\n".join(
            review.summarize(
                2,
                {
                    "READY": repeated,
                    "LATE": repeated
                    + b"Earlier first-boot result. No new setup attempted.\nSQ card setup stopped: unexpected GPT or readback mismatch\nExisting SQBOOT.IMG verified "
                    + reader.sq_boot.BOOT_SHA.encode(),
                    "EXIT": b'exited\n1\n[Primary frontend video failure]\n[WARN] [DRM]: Couldn\'t find DRM encoder.\n[ERROR] Fatal error received in: "video_driver_init_internal()"\n[Stock menu]\n',
                },
            )
        )
        for label in (
            "6 EDID",
            "previous setup stopped",
            "setup skipped",
            "no matching DRM encoder",
            "GPT or readback mismatch",
            "video startup failed",
            "recovery attempted",
            "exit code 1",
            "kernel backup verified",
        ):
            self.assertIn(label, summary)
        self.assertNotIn("12 EDID", summary)

    def test_zero_modes_only_within_one_failed_video_start(self):
        start = b"[INFO] [Video]: Starting threaded video driver..\n"
        empty = b"[INFO] [DRM]: Connector 0 has 0 modes.\n"
        kms = b"[ERROR] [KMS]: Couldn't find a suitable DRM device.\n"
        fatal = b'[ERROR] Fatal error received in: "video_driver_init_internal()"\n'
        fault = start + empty * 3 + kms + fatal
        text = "\n".join(review.summarize(1, {"FAULT": fault, "EXIT": b"failed to get edid\n"}))
        self.assertIn("Display (FAULT) 3 DRM probes reported zero modes", text)
        self.assertIn("1 EDID error in one snapshot", text)
        self.assertNotIn("Display (EXIT)", text)
        for isolated in (
            {"FAULT": start + empty, "EXIT": kms + fatal},
            {"EXIT": start + empty + start + kms + fatal},
            {"FAULT": start + empty + fatal},
            {"FAULT": start + empty + kms},
        ):
            self.assertNotIn("zero modes", "\n".join(review.summarize(1, isolated)))

    def test_retry_result_is_bounded_and_omits_private_lines(self):
        data = (
            b"[INFO] [DRM]: SQ HDMI retry: ready after 3 waits.\n" * 2
            + b"[INFO] [DRM]: SQ HDMI retry: ready after 11 waits.\n"
            + b"[INFO] [DRM]: SQ HDMI retry: ready after 5 waits. private\n"
            + b"[WARN] [DRM]: SQ HDMI retry: still unavailable after 10 waits.\n"
        )
        text = "\n".join(review.summarize(1, {"RESET": data}))
        self.assertIn("Display (RESET)", text)
        self.assertIn("HDMI modes unavailable after 10 waits", text)
        self.assertEqual(text.count("HDMI modes returned"), 1)
        self.assertIn("3 x 100 ms", text)
        self.assertNotIn("private", text)

    def test_internal_reader_appears_after_initial_probe(self):
        part = b"/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/host0/target0:0:0/0:0:0:0/block/sda/sda1"
        early = b"No disk at the internal reader path\n"
        for wrong in (part.replace(b"3-1:1.1", b"1-1:1.1"), part[:-1], part[:-2] + b"b1"):
            result = " ".join(review.summarize(1, {"EXIT": early + wrong}))
            self.assertNotIn("partition detected", result)
            self.assertNotIn("missing START, READY, LATE, CART", result)
        reader.export([
            row(1, "READY", early),
            row(1, "CART", part + b"\nRead-only reader mount verified\nVerified late cartridge backup"),
        ], self.root)
        self.assertIsNotNone(reader.PATTERN.fullmatch("B1CART.TXT"))
        result = " ".join(review.summarize(1, review.read_export(self.root)[1]))
        self.assertIn("initial reader probe found no disk", result)
        self.assertIn("internal reader partition detected", result)
        self.assertIn("late cartridge backup verified", result)
        self.assertNotIn("local cartridge copy selected", result)

    def test_late_copy_cannot_hide_a_stale_mount_or_an_earlier_exit(self):
        mounted = b"25 15 8:1 / /media/usb0 ro,nosuid,nodev,noexec vfat /dev/sda1 ro\n"
        part = b"/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/host0/block/sda/sda1\n"
        copied = (b"\n/proc/uptime=263.92 120.00\n[Storage]\n" + mounted + part +
                  b"[Media and emulator]\nVerified cartridge loader backup. Menu only.\n")
        reset = (b"\n/proc/uptime=1305.81 200.00\n[Storage]\n" + mounted +
                 part.replace(b"sda", b"sdb") +
                 b"[Media and emulator]\nRead-only FAT mount or identity check failed\n"
                 b"[Kernel device messages]\n[ 1032.622641] usb 3-1: USB disconnect, device number 2\n"
                 b"[ 1302.617360] Buffer I/O error on dev sda1, logical block 6990, lost async page write\n")
        early = b"\n/proc/uptime=1302.34 202.00\nexited\n0\n"
        reports = {"RESET": reset, "CART": copied, "EXIT": early}
        summary = "\n".join(review.summarize(1, reports))
        for label in ("loader archived", "Reader (RESET) mount or identity check failed",
                      "previous reader mount still present", "internal reader disconnected",
                      "I/O error reported for the previous reader", "before RESET. Final exit unconfirmed"):
            self.assertIn(label, summary)
        for label in ("system SD", "sda1", "/media", "6990", "RESET verified"):
            self.assertNotIn(label, summary)
        for other in (copied.replace(b"3-1:1.1", b"1-2:1.1"), copied.replace(b"25 15", b"27 15"),
                      copied.replace(b"263.92", b"1400.00"), b""):
            summary = "\n".join(review.summarize(1, dict(reports, CART=other, EXIT=early.replace(b"1302", b"1462"))))
            self.assertNotIn("previous reader", summary)
            self.assertNotIn("before RESET", summary)

    def test_reader_cleanup_and_partition_counters_need_the_right_source(self):
        body = (b"\n[Storage]\n/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/host0/block/sda/sda1\n"
                b"/sys/class/block/sda1/stat= 100 0 8192 100 0 0 0 0 0 0 0 \n"
                b"/sys/class/block/sdb1/stat= 200 0 8192 200 7 0 50 0 0 0 0 \n"
                b"[Media and emulator]\nVerified cartridge loader backup. Menu only.\n"
                b"Read-only reader mount released\n[Kernel device messages]\n"
                b"usb 1-1: USB disconnect, device number 3\nReader release unconfirmed\n")
        summary = "\n".join(review.summarize(1, {"RESET": body}))
        self.assertIn("Reader (RESET) read-only mount released", summary)
        self.assertIn("0 writes and 0 sectors written", summary)
        self.assertNotIn("WARNING: reader write", summary)
        for fields in (b"2 0 2", b"1 0 0", b"0 0 1"):
            with self.subTest(fields=fields):
                changed = body.replace(b"8192 100 0 0 0", b"8192 100 " + fields)
                alert = "\n".join(review.summarize(1, {"CART": changed, "EXIT": changed}))
                self.assertEqual(alert.count("WARNING: reader write"), 1)
                self.assertIn("Physical media changes are unconfirmed", alert)
        self.assertNotIn("7 writes", summary)
        self.assertNotIn("disconnected", summary)
        self.assertNotIn("Reader (RESET) release unconfirmed", summary)
        failed = body.replace(b"Read-only reader mount released", b"Reader release unconfirmed")
        summary = "\n".join(review.summarize(1, {"RESET": failed}))
        self.assertIn("Reader (RESET) release unconfirmed", summary)
        self.assertNotIn("RESET verified loader", summary)
        self.assertNotIn("writes", "\n".join(review.summarize(1, {"CART": body.replace(b"3-1:1.1", b"1-1:1.1")})))

    def test_reader_backing_counters_are_distinct_from_the_roms_partition(self):
        body = (b"\n[Storage]\n/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/host0/block/sda/sda1\n"
                b"/sys/class/block/sda1/stat= 100 0 8192 100 0 0 0 0 0 0 0 \n"
                b"/sys/class/block/sda/stat= 200 0 8192 200 0 0 0 0 0 0 0 \n"
                b"/sys/class/block/mmcblk0p6/stat= 201 0 8192 201 2 0 2 0 0 0 0 \n"
                b"[Media and emulator]\nRead-only loop verified. Reader writes zero before copy\n"
                b"Reader writes zero after release\n[Kernel device messages]\n")
        text = "\n".join(review.summarize(1, {"CART": body}))
        self.assertIn("ROMS (CART) counters show 2 writes", text)
        self.assertIn("read-only loop verified", text)
        self.assertIn("zero backing writes at release", text)
        self.assertIn("whole disk counters show 0 writes and 0 sectors written", text)
        self.assertNotIn("WARNING: reader write", text)
        failed = body.replace(b"8192 200 0", b"8192 200 1").replace(
            b"Reader writes zero after release", b"Reader zero-write check failed")
        text = "\n".join(review.summarize(1, {"CART": failed}))
        self.assertIn("whole disk counters show 1 write and 0 sectors written", text)
        self.assertEqual(review.write_summary((1, 1)), "1 write and 1 sector written")
        self.assertIn("zero-write check failed", text)
        self.assertIn("WARNING: reader write", text)
        self.assertNotIn("zero backing writes at release", text)

    def test_reader_summary_does_not_infer_zero_from_missing_or_ambiguous_rows(self):
        storage = (b"\n[Storage]\n/sys/devices/platform/101e0000.usb/usb3/3-1/3-1:1.1/host0/block/sdb/sdb1\n"
                   b"/sys/class/block/sdb1/stat= 100 0 8192 100 0 0 0 0 0 0 0 \n")
        empty = b"/sys/class/block/sdb/stat= 900 0 8192 200 0 0 0 0 0 0 0 \n"
        suspect = empty.replace(b"200 0 0 0", b"200 1 0 1")
        invalid = empty.replace(b"200 0 0 0", b"200 private 0 0")
        for extra in (b"", invalid, empty + invalid, empty + empty, suspect + empty):
            text = "\n".join(review.reader_findings({"CART": storage + extra}))
            self.assertIn("partition counters show 0 writes", text)
            self.assertIn("whole disk counters unconfirmed", text)
            self.assertNotIn("whole disk counters show 0 writes", text)
            self.assertNotIn("private", text)
            self.assertEqual("WARNING: reader write" in text, suspect in extra)

    def test_untitled_reader_results_do_not_print_names_or_imply_launch(self):
        for signal, label in (
            (b"Empty untitled cartridge entry", "empty untitled reader entry"),
            (b"Verified untitled cartridge backup. Menu only.", "untitled cartridge archived"),
            (b"Untitled cartridge backup declined", "untitled cartridge backup declined"),
        ):
            summary = " ".join(review.summarize(1, {"CART": signal + b"\nPrivate Title.gba"}))
            self.assertIn(label, summary)
            self.assertNotIn("Private Title", summary)
            self.assertNotIn("local cartridge copy selected", summary)

    def test_splash_and_post_reset_are_separate_bounded_observations(self):
        reader.export([
            row(5, "START", b"splash.log\nSQ Unleashed drawn on fb0\n"
                b"/sys/class/drm/card0-HDMI-A-1/enabled=disabled "),
            row(5, "RESET", b"Verified cartridge loader backup. Menu only.\n"
                b"/sys/class/drm/card0-HDMI-A-1/enabled=enabled "),
        ], self.root)
        self.assertIsNotNone(reader.PATTERN.fullmatch("B1RESET.TXT"))
        result = " ".join(review.summarize(5, review.read_export(self.root)[5]))
        self.assertIn("SQ Unleashed framebuffer draw reported", result)
        self.assertIn("startup HDMI disabled", result)
        self.assertNotIn("startup HDMI enabled", result)
        self.assertIn("RESET verified loader", result)

    def test_launch_hold_is_bounded_and_distinct_from_actual_display_time(self):
        for value in (b"0.01", b"2.70", b"3.00", b"3.01", b"99.00", b"invalid"):
            log = b"SQ splash hold " + value + b" seconds\n"
            summary = " ".join(review.summarize(2, {"READY": log}))
            self.assertEqual("hold requested" in summary, value in (b"0.01", b"2.70", b"3.00"))
            self.assertNotIn("hold requested", " ".join(review.summarize(2, {"RESET": log})))
        summary = " ".join(review.summarize(2, {"READY": b"SQ splash handoff without extra delay\n"}))
        self.assertIn("no extra delay", summary)

    def test_refuses_changed_content_and_ambiguous_slots(self):
        entry = row(1, "LATE", b"Report")
        reader.export([entry], self.root)
        path = self.root / "boot-0001-late.txt"
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            review.read_export(self.root)
        path.write_bytes(entry[-1])
        manifest = self.root / "SHA256SUMS.txt"
        manifest.write_bytes(manifest.read_bytes() * 2)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review.read_export(self.root)

    def test_refuses_unexpected_names_and_headers(self):
        self.root.mkdir()
        manifest = self.root / "SHA256SUMS.txt"
        bad = row(33, "LATE", b"Report")[2]
        digest = hashlib.sha256(bad).hexdigest().encode()
        manifest.write_bytes(digest + b"  ../unrelated.txt\n")
        with self.assertRaisesRegex(ValueError, "manifest"):
            review.read_export(self.root)
        (self.root / "boot-0001-late.txt").write_bytes(bad)
        manifest.write_bytes(digest + b"  boot-0001-late.txt\n")
        with self.assertRaisesRegex(ValueError, "invalid report"):
            review.read_export(self.root)
        manifest.write_bytes(bytes(4 * len(reader.PHASES) * 100 + 1))
        with self.assertRaisesRegex(ValueError, "bounded"):
            review.read_export(self.root)


if __name__ == "__main__":
    unittest.main()
