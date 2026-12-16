"""PC-only tests with synthetic movement, no camera or paired controller."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_motion import analyze, read_trace


def record(positions, delay=33):
    return dict(System="SNES", Positions=positions, Detected=sum(x >= 0 for x in positions),
                AcquiredMs=[delay * i for i in range(len(positions))])


def sweep():
    return [0] * 6 + [i for i in range(1, 14) for _ in range(2)] + [14] * 6


class Motion(unittest.TestCase):
    def test_two_directions_with_unequal_pauses(self):
        row = record(sweep() + [14] * 9 + sweep()[::-1])
        result = analyze(row)
        self.assertEqual(result["endpoints"], [0, 14, 0])
        self.assertEqual(result["median_central_ten_ms"], 660)
        for item in result["sweeps"]:
            self.assertEqual(item["central_ten_ms"], 660)
            self.assertEqual(item["unresolved_steps"], 0)
            self.assertEqual(item["largest_gap_ms"], 33)
            self.assertFalse(item["reversal"])

    def test_a_miss_never_becomes_zero(self):
        positions = [7] * 5 + [-1] * 5 + [14] * 5
        with self.assertRaisesRegex(ValueError, "No complete sweep"):
            analyze(record(positions))
        positions = sweep()
        positions[10] = -1
        result = analyze(record(positions))
        self.assertEqual(result["max_valid_gap_ms"], 66)
        self.assertEqual(result["detected"], len(positions) - 1)
        self.assertEqual(result["median_central_ten_ms"], 660)

    def test_skipped_position_is_reported(self):
        row = record([p for p in sweep() if p != 5])
        result = analyze(row)
        self.assertEqual(result["sweeps"][0]["unresolved_steps"], 1)
        self.assertIsNone(result["median_central_ten_ms"])

    def test_only_continuous_crossings_contribute_to_median(self):
        seq = sweep()
        seq[20:20] = [5, 5]
        result = analyze(record(seq + sweep()[::-1]))
        self.assertTrue(result["sweeps"][0]["reversal"])
        self.assertIsNone(result["sweeps"][0]["central_ten_ms"])
        self.assertEqual(result["median_central_ten_ms"], 660)
        row = record(sweep())
        for i in range(10, len(row["Positions"])):
            row["AcquiredMs"][i] += 200
        result = analyze(row)
        self.assertIsNone(result["median_central_ten_ms"])
        self.assertEqual(result["max_sample_gap_ms"], 233)

    def test_stable_endpoints_required(self):
        for seq in (sweep()[:-3], sweep()[3:], [0, 14] * 14, [14] * 28):
            with self.assertRaisesRegex(ValueError, "stable endpoints"):
                analyze(record(seq))

    def test_bad_records(self):
        valid = record(sweep())
        for overrides in ({"System": "GBA"}, {"Detected": True}, {"Detected": 0},
                          {"Positions": []}, {"AcquiredMs": [1, 2]}, {"Positions": None}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                analyze({**valid, **overrides})
        for key, bad in (("Positions", [float("nan"), -2, 15, True, None, "x"]),
                         ("AcquiredMs", [-3, 0, 50000, None, True, 2.5])):
            for value in bad:
                row = record(sweep())
                row[key][1] = value
                with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                    analyze(row)

    def test_windows_json_and_size_bound(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "test.json"
            for encoding in ("utf-8-sig", "utf-16"):
                path.write_text(json.dumps(record(sweep())), encoding=encoding)
                self.assertEqual(read_trace(path)["median_central_ten_ms"], 660)
            path.write_bytes(b" " * 131073)
            with self.assertRaisesRegex(ValueError, "Oversized"):
                read_trace(path)


if __name__ == "__main__":
    unittest.main()
