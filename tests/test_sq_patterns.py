"""Check the optional, locally generated console display diagnostics."""

import contextlib
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/build"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_motion import check_motion_runs, check_motion_saves
import sq_patterns as sq
import sq_motion as motion


class Panels(unittest.TestCase):
    def test_keep_the_sq11_comparison_files_unchanged(self):
        self.assertEqual({label: hashlib.sha256(data).hexdigest()
                          for label, *_, data in sq.patterns()}, {
            "GB": "8b8a404bb666f46cb19ae2414d8b6dee12938b09d3fc4bead949a5733a4aa3d8",
            "GBC": "f7f33cd5a9c1b9ff03cae7945831cba50cd3548d7aa509d2eabcc95d360bd48b",
            "NES": "5d34bd062b42e89344783baeae171b96744b15e7df18e535c501a775eb96e623",
            "SNES": "20e85eed2d43a53fffdbd254f8fb2f67bb50b63301cc3a53c0a4d8e6eb8d0b0b",
        })

    def test_headers_and_reproducibility(self):
        games = list(sq.patterns())
        self.assertEqual(games, list(sq.patterns()))
        self.assertEqual({label for label, *_ in games}, {"GB", "GBC", "NES", "SNES"})
        self.assertEqual(len({tag for _, _, tag, *_ in games}), 4)
        for label, core, tag, name, data in games:
            self.assertEqual(len(data), 24592 if label == "NES" else 32768)
            self.assertTrue(name.startswith("SQ Panel " + label + "."))
            if core == "gambatte":
                self.assertEqual(data[0x104:0x134], bytes(48))
                self.assertEqual(data[0x143], 0xc0 if label == "GBC" else 0)
                self.assertEqual((sum(data[0x134:0x14e]) + 25) % 256, 0)
                self.assertEqual((sum(data[:0x14e]) + sum(data[0x150:])) % 65536,
                                 int.from_bytes(data[0x14e:0x150], "big"))
            elif core == "fceumm":
                self.assertEqual(data[:7], b"NES\x1a\x01\x01\x02")
                self.assertEqual(data[16+16384-4:16+16384-2], b"\x00\x80")
            else:
                self.assertEqual(core, "snes9x2005")
                self.assertEqual(sum(data) % 65536, int.from_bytes(data[0x7fde:0x7fe0], "little"))
                self.assertEqual(data[0x7ffc:0x7ffe], b"\x00\x80")

    def test_tile_maps_in_bounds_and_distinct(self):
        for label, *_ in sq.patterns():
            tiles, maps = sq.artwork(label)
            self.assertEqual(len(tiles) % 16, 0)
            self.assertLess(max(maps), len(tiles) // 16)
            size = 2048 if label == "SNES" else 1024
            self.assertEqual(len(maps), size*2)
            self.assertNotEqual(maps[:size], maps[size:])
            self.assertNotEqual(sq.panel(label, False), sq.panel(label, True))
            if label == "NES":
                for end in (1024, 2048):
                    self.assertEqual(maps[end-64:end], bytes(64))

    def test_new_directory_only_and_checksums(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SQ Panels"
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                sq.publish(target)
            expected = {name: data for *_, name, data in sq.patterns()}
            with self.assertRaises(FileExistsError):
                sq.publish(target)
            self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, expected)
            for name, data in expected.items():
                self.assertIn(hashlib.sha256(data).hexdigest() + " " + name, stream.getvalue())


class Motion(unittest.TestCase):
    def test_guest_motion_control_and_paced_runs_on_both_boots(self):
        cases = list(motion.programs())
        for boot, frames, elapsed in [(1, 512, 850), (2, 40, 65)]:
            for paced in (True, False):
                mode = "paced" if paced else "free"
                rows = [f"SQ Motion run {mode} {frames} {i*10}.00 "
                        f"{i*10 + elapsed//100}.{elapsed%100:02d} {name}"
                        for i, (_, _, _, name, _) in enumerate(cases)]
                log = "SQ Path saved 1\r\n" + "\r\n".join(rows) + "\r\nSQ SD complete\n"
                check_motion_runs(log, cases, boot, paced)
                for invalid in (rows[:-1], rows + rows[:1], rows[::-1],
                                [rows[0].replace("0.00", "1.0")] + rows[1:]):
                    with self.assertRaises(ValueError):
                        check_motion_runs("\n".join(invalid), cases, boot, paced)
                with self.assertRaises(ValueError):
                    check_motion_runs(log, cases, boot, not paced)
                with self.assertRaises(ValueError):
                    check_motion_runs(log, cases, 3-boot, paced)

    def test_guest_timing_can_identify_a_fast_or_reversed_run(self):
        cases = [case for case in motion.programs() if case[0] == "SNES"]
        line = "SQ Motion run free 512 56.60 56.66 " + cases[0][3]
        check_motion_runs(line, cases, 1, False)
        with self.assertRaisesRegex(ValueError, "SNES ran too quickly"):
            check_motion_runs(line.replace("free", "paced"), cases, 1, True)
        with self.assertRaisesRegex(ValueError, "invalid SQ Motion times"):
            check_motion_runs(line.replace("56.60", "56.67"), cases, 1, False)

    def test_guest_save_check_identifies_the_exact_difference(self):
        cases = list(motion.programs())
        saves = {("saves", Path(name).stem + ".srm"): bytes((tag, 1, 14, 241)) + bytes(8188)
                 for _, _, tag, name, _ in cases}
        check_motion_saves(saves, cases, 1)
        with self.assertRaisesRegex(ValueError, "boot 2.*SNES.*d3020ef1.*d3010ef1"):
            check_motion_saves(saves, cases, 2)
        del saves["saves", "SQ Motion GBC.srm"]
        saves["saves", "SQ Motion NES.srm"] = b""
        saves["saves", "SQ Motion SNES.srm"] = bytes.fromhex("d3 01 0d f2") + b"private".ljust(8188)
        with self.assertRaises(ValueError) as err:
            check_motion_saves(saves, cases, 1)
        message = str(err.exception)
        self.assertIn("GBC: missing", message)
        self.assertIn("NES: expected 8192 bytes and ce010ef1, got 0 bytes and empty", message)
        self.assertIn("SNES: expected 8192 bytes and d3010ef1, got 8192 bytes and d3010df2", message)
        self.assertNotIn("private", message)

    def test_headers_and_dedicated_saves(self):
        games = list(motion.programs())
        self.assertEqual(games, list(motion.programs()))
        self.assertEqual({label for label, *_ in games}, set(sq.SYSTEMS))
        for label, core, tag, name, data in games:
            suffix, expected_core, panel_tag = sq.SYSTEMS[label]
            self.assertEqual((core, tag, name),
                             (expected_core, panel_tag | 128, f"SQ Motion {label}.{suffix}"))
            if core == "gambatte":
                self.assertEqual(len(data), 32768)
                self.assertEqual(data[0x147:0x14a], b"\x03\x00\x02")
                self.assertEqual((sum(data[0x134:0x14e]) + 25) % 256, 0)
                self.assertEqual((sum(data[:0x14e]) + sum(data[0x150:])) % 65536,
                                 int.from_bytes(data[0x14e:0x150], "big"))
            elif core == "fceumm":
                self.assertEqual(len(data), 24592)
                self.assertEqual(data[:7], b"NES\x1a\x01\x01\x02")
                self.assertEqual(data[16+16384-4:16+16384-2], b"\x00\x80")
            else:
                self.assertEqual(len(data), 131072)
                self.assertEqual(len(data), 1024 << data[0x7fd7])
                checksum = sum(data) & 65535
                self.assertEqual(data[0x7fdc:0x7fe0],
                                 sq.little(checksum ^ 65535) + sq.little(checksum))

    def test_every_rail_position_matches_the_reference(self):
        for label in sq.SYSTEMS:
            tiles, maps, rows, origin = motion.strip(label)
            self.assertEqual(len(rows), 64)
            step = 2 if label == "SNES" else 1
            size = 1024 * step
            # Render all positions directly, without the two-row window used
            # by the ROMs. The tile dictionary must work without adding tiles.
            screens = [motion.screen(label, state) for state in (False, True)]
            screens += [motion.screen(label, state, pos)
                        for state in (False, True) for pos in range(15)]
            reference, tables = sq.tile_maps(label, screens)
            self.assertEqual(reference, tiles)
            self.assertEqual(tables[:2*size], maps)
            for i in range(30):
                state, position = divmod(i, 15)
                result = bytearray(maps[state*size:(state+1)*size])
                for row in (0, 1):
                    src = row*32 + 14 - position
                    dst = (origin + row*32) * step
                    result[dst:dst+16*step:step] = rows[src:src+16]
                with self.subTest(system=label, state=state, position=position):
                    self.assertEqual(result, tables[(i+2)*size:(i+3)*size])

    def test_motion_publish_never_replaces_prior_files(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "SQ Motion"
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                motion.publish(target)
            expected = {name: data for *_, name, data in motion.programs()}
            with self.assertRaises(FileExistsError):
                motion.publish(target)
            self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, expected)
            for name, data in expected.items():
                self.assertIn(hashlib.sha256(data).hexdigest() + " " + name, stream.getvalue())


if __name__ == "__main__":
    unittest.main()
