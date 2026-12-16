"""No network or actual waiting required for the PC endurance checks."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/device"))
import measure_sq_session as bench
import compare_sq_menus as menus


def status(t, extra="", boot=2, core="mgba"):
    return (f"build SQ universal 11 RetroArch 1.16.0 USB Ethernet\nboot {boot}\n"
            f"uptime {t:.2f} 121.50\nexit unknown\nflag started\nuserdata MOUNTED\n"
            f"frontend retroarch\ncore {core}_libretro.so\n{extra}").encode("ascii")


class Sampling(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        self.path = Path(resources.enter_context(tempfile.TemporaryDirectory())) / "session.json"
        self.now = 10
        resources.enter_context(patch.object(bench.time, "monotonic", lambda: self.now))
        resources.enter_context(patch.object(bench.time, "sleep", self.advance))
        self.request = resources.enter_context(patch.object(bench.sq_connect, "request"))

    def advance(self, delay):
        self.now += delay

    def run_samples(self, responses):
        self.request.side_effect = responses
        result = bench.measure("mgba", 10, 5, self.path)
        self.assertEqual(result, json.loads(self.path.read_text(encoding="utf-8")))
        self.assertEqual(self.request.call_args_list,
                         [call(bench.sq_connect.HOME, "status")] * self.request.call_count)
        return result

    def test_older_status_has_no_synthetic_metrics(self):
        result = self.run_samples([status(11), status(16), status(21)])
        self.assertTrue(result["complete"])
        self.assertEqual(result["observed_s"], 10)
        self.assertEqual(result["metrics"], {})
        self.assertNotIn("clock", result["device"])
        self.assertEqual(self.now, 20)

    def test_partial_metrics_and_private_lines(self):
        common = "clock report\ncpu_khz 1104000\nsq hidden text\n"
        result = self.run_samples([status(20, common + "frontend_kib 100\ngpu_hz 0\n"),
                                   status(25, common + "available_kib 12\n"),
                                   status(30, common + "frontend_kib 104\n")])
        self.assertTrue(result["complete"])
        self.assertEqual(result["metrics"]["frontend_kib"],
                         dict(count=2, minimum=100, median=102, maximum=104))
        self.assertEqual(result["metrics"]["cpu_khz"]["count"], 3)
        self.assertEqual(result["metrics"]["gpu_hz"]["minimum"], 0)
        self.assertEqual(result["device"]["clock"], "report")
        self.assertNotIn("hidden text", str(result))

    def test_menu_samples_require_closed_content_and_known_metrics(self):
        def menu(t):
            return status(t, "shared_kib 7200\nfrontend_virtual_kib 41000\n"
                          "anonymous_kib 7810\nswap_free_kib 51196\ncma_free_kib 0\n"
                          "unreclaimable_slab_kib 6800\ncached_kib 30000\n").replace(
                              b"core mgba_libretro.so\n", b"")
        self.request.side_effect = [menu(10), menu(15), menu(20)]
        result = bench.measure("menu", 10, 5, self.path)
        self.assertTrue(result["complete"])
        self.assertEqual(result["core"], "menu")
        self.assertEqual(result["metrics"]["shared_kib"]["median"], 7200)
        self.assertEqual(result["metrics"]["frontend_virtual_kib"]["minimum"], 41000)
        self.assertEqual(result["metrics"]["cma_free_kib"]["maximum"], 0)
        self.assertEqual(len(result["metrics"]), 7)
        for invalid in (status(10), menu(10) + b"core unknown\n",
                        menu(10) + b"shared_kib 99\n", menu(10) + b"frontend_kib -1\n"):
            with self.assertRaises(bench.Interrupted):
                bench.parse_status(invalid, "menu")
        with self.assertRaises(bench.Interrupted):
            bench.parse_status(menu(10), "mgba")

    def test_reject_changed_session_and_recovery(self):
        for bad in (status(15, boot=3), status(15, core="gpsp"), status(15, "clock build\n"),
                    status(15, "flag sync.failed\n"), status(15, "flag recovery.log\n"),
                    status(15, "flag stop.request\n"), status(15).replace(b"11 Retro", b"12 Retro"),
                    status(15).replace(b"retroarch", b"recovery"),
                    status(15).replace(b"MOUNTED", b"RELEASED"),
                    status(15).replace(b"exit unknown", b"exit 139"), status(10), status(45)):
            with self.subTest(bad=bad):
                self.path = self.path.with_suffix(self.path.suffix + "x")
                result = self.run_samples([status(10), bad])
                self.assertFalse(result["complete"])
                self.assertEqual(len(result["samples"]), 1)

    def test_reject_malformed_and_incomplete_status(self):
        for bad in (status(5)[:-1], status(5, "boot 2\n"), status(5, "cpu_khz -1\n"),
                    status(5, "gpu_hz 12345678901\n"), status(5, "clock private\n"),
                    status(-5), status(5, boot=0), b"\xff\n", b"\x00\n",
                    status(5, "x" * 4096 + "\n")):
            with self.subTest(bad=bad), self.assertRaises(bench.Interrupted):
                bench.parse_status(bad, "mgba")

    def test_do_not_log_connection_details_or_repeat_a_failed_request(self):
        for failure in (OSError("sensitive"), ValueError("sensitive"),
                        subprocess.TimeoutExpired("sensitive", 22), KeyboardInterrupt()):
            with self.subTest(failure=failure):
                self.path = self.path.with_suffix(self.path.suffix + "x")
                result = self.run_samples([status(4), failure])
                self.assertFalse(result["complete"])
                self.assertNotIn("sensitive", str(result))
                self.assertEqual(len(result["samples"]), 1)

    def test_confirm_device_duration_even_with_jitter(self):
        result = self.run_samples([status(12), status(17), status(21.95), status(27)])
        self.assertEqual(result["observed_s"], 15)
        self.assertTrue(result["complete"])

    def test_cannot_lose_a_sample_to_pc_sleep(self):
        with patch.object(bench.time, "sleep", lambda delay: self.advance(delay + 7)):
            result = self.run_samples([status(12), status(24)])
        self.assertFalse(result["complete"])
        self.assertIn("missed", result["reason"])

    def test_slow_request_is_incomplete(self):
        def fetch(*args):
            self.advance(6)
            return status(self.now)

        result = self.run_samples(fetch)
        self.assertFalse(result["complete"])
        self.assertEqual(result["samples"], [])

    def test_no_overwrite_or_contact_with_invalid_arguments(self):
        for args in (("other", 10, 5), ("mgba", 30, 4), ("mgba", 30, 31),
                     ("mgba", 3601, 60), ("mgba", 120, 61)):
            with self.assertRaises(bench.Interrupted):
                bench.measure(*args, self.path)
        self.path.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            bench.measure("mgba", 10, 5, self.path)
        self.assertEqual(self.path.read_bytes(), b"keep")
        self.request.assert_not_called()

    @staticmethod
    def menu(t, value, other=""):
        return status(t, f"available_kib {value}\n{other}").replace(b"core mgba_libretro.so\n", b"")

    def window(self, name, start, values):
        path = self.path.with_name(name)
        self.request.side_effect = [self.menu(start + 5*i, value) for i, value in enumerate(values)]
        self.assertTrue(bench.measure("menu", 10, 5, path)["complete"])
        return path

    def checked_window(self, name, t, before, after):
        self.request.reset_mock()
        self.request.side_effect = [before, self.menu(t, 500), self.menu(t+5, 550), after]
        path = self.path.with_name(name)
        result = bench.measure("menu", 5, 5, path, check_session=True)
        self.assertEqual(json.loads(path.read_bytes()), result)
        return path, result

    def test_report_hashes_distinguish_resets_on_the_same_boot(self):
        a = b"a"*64 + b"  START\n"
        b = a + b"b"*64 + b"  RESET\n" + b"c"*64 + b"  EXIT\n"
        extra = b"d"*64 + b"  LATE\n"
        p, first = self.checked_window("base", 20, a, a+extra)
        self.assertTrue(first["complete"])
        self.assertEqual(first["session_reports"], {"START": "a"*64})
        self.assertEqual([c.args[1] for c in self.request.call_args_list],
                         ["reports", "status", "status", "reports"])
        q, second = self.checked_window("second", 40, a+extra, a+extra)
        self.assertEqual(menus.compare([p, q])[1]["available_kib"], 0)
        r, third = self.checked_window("after-reset", 60, b, b)
        self.assertEqual(first["device"], third["device"])
        with self.assertRaisesRegex(bench.Interrupted, "session"):
            menus.compare([q, r])
        with self.assertRaises(bench.Interrupted):
            menus.compare([p, self.window("regular", 50, [5, 6, 7])])
        for invalid in (None, {}, {"START": "a"}, {"START": 1},
                        {"START": "a"*64, "FAULT": "b"*64}):
            r.write_text(json.dumps({**third, "session_reports": invalid}))
            with self.assertRaisesRegex(bench.Interrupted, "hashes"):
                menus.read_window(r)

    def test_report_changes_or_fault_interrupt_a_measurement(self):
        start = b"a"*64 + b"  START\n"
        restart = start + b"b"*64 + b"  RESET\n"
        for i, (before, after) in enumerate((
                (start, restart), (restart, restart.replace(b"b", b"e")),
                (start, start + b"c"*64 + b"  EXIT\n"), (start, start.replace(b"a", b"f")),
                (start, start + b"e"*64 + b"  FAULT\n"), (start, b"sensitive"),
                (b"b"*64 + b"  READY\n", start), (restart, start))):
            with self.subTest(case=i):
                _, result = self.checked_window(str(i), 10, before, after)
                self.assertFalse(result["complete"])
                self.assertIn("reason", result)
                self.assertNotIn("sensitive", str(result))

    def test_report_guard_reserves_output_before_contact(self):
        self.path.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):
            bench.measure("menu", 10, 5, self.path, check_session=True)
        self.request.assert_not_called()

    def test_menu_comparison_recalculates_medians_without_contacting_console(self):
        base = self.window("base", 10, [1024, 900, 9999])
        after = self.window("then", 30, [20, 120, 220])
        end = self.window("final", 60, [200, 200, 201])
        data = json.loads(base.read_bytes())
        data["metrics"]["available_kib"]["median"] = 1234
        data["samples"][0]["shared_kib"] = 300
        base.write_text(json.dumps(data))
        self.request.reset_mock()
        rows, change = menus.compare([base, after, end])
        self.request.assert_not_called()
        self.assertEqual(rows[1]["change_kib"], {"available_kib": -904})
        self.assertEqual(rows[2]["change_kib"], {"available_kib": 80})
        self.assertEqual(change, {"available_kib": -824})
        self.assertNotIn("shared_kib", rows[0]["median"])

    def test_reject_mismatched_or_interrupted_menu_series(self):
        base = self.window("base", 10, [2, 3, 4])
        after = self.window("after", 20, [1, 1, 2])
        for paths in ([], [base], [base, base], [after, base], [base, after]):
            with self.assertRaises(bench.Interrupted):
                menus.compare(paths)
        good = json.loads(self.window("then", 30, [1, 1, 2]).read_bytes())
        for change in ({"complete": False}, {"core": "mgba"}, {"samples": [None]},
                       {"reason": "stop"}, {"observed_s": 15}, {"interval_s": 3},
                       {"device": {**good["device"], "boot": 3}},
                       {"device": {**good["device"], "clock": "build"}}):
            after.write_text(json.dumps({**good, **change}))
            with self.assertRaises(bench.Interrupted):
                menus.compare([base, after])
        for key, bad in (("available_kib", -1), ("available_kib", True), ("available_kib", None),
                         ("uptime_s", 30), ("request_s", 10), ("pc_elapsed_s", 40)):
            rows = [row.copy() for row in good["samples"]]
            if bad is None:
                del rows[1][key]
            else:
                rows[1][key] = bad
            after.write_text(json.dumps({**good, "samples": rows}))
            with self.assertRaises(bench.Interrupted):
                menus.compare([base, after])

    def test_single_status_records_stay_separate_from_timed_samples(self):
        def snapshot(name, data):
            path = self.path.with_name(name)
            path.write_text(json.dumps({"status": data.decode().splitlines()}))
            return path
        a = snapshot("one", self.menu(12, 12000, "frontend_kib 999\n"))
        b = snapshot("two", self.menu(20, 4800, "frontend_kib 1067\n"))
        running = snapshot("running", status(21, "available_kib 9999\n"))
        self.assertEqual(menus.compare([a, b])[1],
                         {"available_kib": -7200, "frontend_kib": 68})
        for invalid in (running, self.window("menu", 40, [1, 2, 3])):
            with self.assertRaises(bench.Interrupted):
                menus.compare([a, invalid])

    def test_snapshot_checkpoints_detect_resets_across_status_only_gaps(self):
        paths = []
        start, late, reset, finish = [c * 64 + "  " + phase for c, phase in
                                      zip("abcd", ("START", "LATE", "RESET", "EXIT"))]
        for i in range(4):
            path = self.path.with_name("sample-" + str(i))
            data = {"status": self.menu(i+1, 200-i).decode().splitlines()}
            if i == 1:
                data["reports"] = [start]
            if i == 3:
                data["reports"] = [start, late]
            path.write_text(json.dumps(data))
            paths.append(path)
        self.assertEqual(menus.compare(paths)[1]["available_kib"], -3)
        for reports in ([start, reset], [start, finish], [start, reset, finish],
                        ["e"*64 + "  START"]):
            path.write_text(json.dumps({**data, "reports": reports}))
            with self.assertRaisesRegex(bench.Interrupted, "session"):
                menus.compare(paths)
        self.request.assert_not_called()

    def test_snapshot_rejects_faults_bad_lists_and_mixed_formats(self):
        start = "a"*64 + "  START"
        late = "b"*64 + "  LATE"
        status_lines = self.menu(1, 200).decode().splitlines()
        for reports in (None, [], start, [late], [start, start], [start, None],
                        [start, "f"*64 + "  FAULT"], [start + "\r" + late],
                        [start + "\n" + late], ["\u00e9"], ["invalid"]):
            self.path.write_text(json.dumps({"status": status_lines, "reports": reports}))
            with self.subTest(reports=reports), self.assertRaises(bench.Interrupted):
                menus.read_window(self.path)
        self.path.write_text(json.dumps({"status": status_lines, "complete": False}))
        with self.assertRaisesRegex(bench.Interrupted, "Mixed"):
            menus.read_window(self.path)
        self.request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
