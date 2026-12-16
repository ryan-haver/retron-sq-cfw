"""Telemetry correctness tests use only the Python standard library."""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TELEMETRY = Path(__file__).resolve().parents[1] / "scripts/telemetry"
sys.path.insert(0, str(TELEMETRY))
DEVICE = TELEMETRY.parent / "device"
REPO = DEVICE.parents[1]
USERDATA = REPO / "cfw/overlay/userdata"
BOARD_CSV = REPO / "buildroot/board/rockchip/rk3128/fs-overlay/usr/bin/perf_analyzer.sh"
sys.path.insert(0, str(DEVICE))
import parse_telemetry as device
import plot_telemetry as plot
from simulate_telemetry import generate_telemetry


class TelemetryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="retron-metrics-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.csv = self.root / "sample.csv"
        generate_telemetry(self.csv)

    def test_seeded_samples_are_repeatable_and_labelled_after_rename(self):
        other = self.root / "other.csv"
        generate_telemetry(other)
        self.assertEqual(self.csv.read_bytes(), other.read_bytes())
        with self.assertRaises(FileExistsError):
            generate_telemetry(other, seed=42)
        samples, simulated = plot.read_samples(other)
        self.assertTrue(simulated)
        self.assertEqual(len(samples), 120)
        self.assertEqual((samples[-1][0] - samples[0][0]).total_seconds(), 238)

    def test_actual_log_and_legacy_simulation(self):
        data = self.csv.read_text().replace(",source", "").replace(",simulated", "")
        captured = self.root / "captured.csv"
        legacy = self.root / "perf_telemetry_simulated.csv"
        for target in (captured, legacy):
            target.write_text(data)
        self.assertFalse(plot.read_samples(captured)[1])
        self.assertTrue(plot.read_samples(legacy)[1])

    def test_device_and_manual_copies_match(self):
        for name in ("sys_perf_monitor.sh", "perf_telemetry.sh"):
            self.assertEqual((DEVICE / name).read_bytes(), (USERDATA / name).read_bytes())
        self.assertEqual(
            (DEVICE / "S50retroarch").read_bytes(),
            (USERDATA.parent / "etc/init.d/S50retroarch").read_bytes(),
        )

    def test_invalid_data_and_order_are_rejected(self):
        header, first, second = self.csv.read_text().splitlines()[:3]
        for data in (
            "",
            header,
            "time,available\n1,2",
            header + ",mem_free\n" + first,
            header + "\n" + first.replace("120000", "-1"),
            header + "\n" + first.replace("120000", "NaN"),
            header + "\n" + first.replace("120000", "999999"),
            header + "\n" + second + "\n" + first,
        ):
            self.csv.write_text(data)
            with self.subTest(sample=data[:16]), self.assertRaises(ValueError):
                plot.read_samples(self.csv)

    def test_cli_fails_without_creating_an_image_on_bad_input(self):
        self.csv.write_text("invalid csv")
        output = self.root / "plot.png"
        p = subprocess.run(
            [
                sys.executable,
                "-B",
                TELEMETRY / "plot_telemetry.py",
                "--csv",
                self.csv,
                "--output",
                output,
            ],
            capture_output=True,
            check=False,
        )
        self.assertNotEqual(p.returncode, 0)
        self.assertIn(b"Cannot plot telemetry", p.stderr)
        self.assertFalse(output.exists())

    def test_output_cannot_overwrite_source(self):
        original = self.csv.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()), patch.object(plot, "render") as render:
            self.assertFalse(plot.parse_and_plot(self.csv, self.csv))
            render.assert_not_called()
        self.assertEqual(self.csv.read_bytes(), original)

    def test_text_parser_requires_measurements_and_does_not_infer_crashes(self):
        line = "[2026-06-25 06:01:57] CPU-Load: 42% | Free-RAM: 13MB/240MB | Emulation: RUNNING | RSS: 31MB"
        for sample in (
            line.split("CPU")[0],
            line.split("RSS")[0],
            line.replace("42%", "101%"),
            line.replace("13MB", "241MB"),
        ):
            self.assertIsNone(device.parse_log_line(sample))
        self.assertEqual(device.parse_log_line(line)["total_ram"], 240)
        log = self.root / "captured.log"
        log.write_text(line + "\n" + line.replace("13MB", "19MB"))
        out = io.StringIO()
        with patch.object(sys, "argv", ["parse", str(log)]), patch.object(
            device, "generate_matplotlib_plot"
        ), contextlib.redirect_stdout(out):
            device.main()
        self.assertIn("Samples with 15 MiB or less free   1", out.getvalue())
        self.assertNotIn("Panic", out.getvalue())

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires a POSIX shell and flock")
    def test_text_logger_has_one_sample_and_counts_nice_and_irq_ticks(self):
        script = (DEVICE / "perf_telemetry.sh").read_text()
        script = script.replace(
            ". /etc/retron-storage.sh", 'USERDATA="$FIXTURE"\nuserdata_ready() { return 0; }'
        )
        script = script.replace("/run/perf_telemetry.lock", str(self.root / "lock"))
        script = script.replace("/proc/stat", str(self.root / "stat"), 1)
        script = script.replace("/proc/stat", str(self.root / "stat2"))
        script = script.replace("/proc/meminfo", str(self.root / "memory"))
        script = script.replace("pidof retroarch", "false")
        (self.root / "stat").write_text("cpu 1 2 3 4 0 0 0 0 0 0\n")
        (self.root / "stat2").write_text("cpu 1 4 3 10 0 2 0 0 0 0\n")
        (self.root / "memory").write_text(
            "MemTotal: 245760 kB\nMemFree: 9216 kB\nBuffers: 1024 kB\nCached: 2048 kB\n"
        )
        program = self.root / "logger.sh"
        program.write_text(script)
        subprocess.run(
            ["sh", program, "--once"],
            check=True,
            env=dict(os.environ, FIXTURE=str(self.root)),
            timeout=5,
        )
        line = (self.root / "perf_telemetry.log").read_text().splitlines()[-1]
        sample = device.parse_log_line(line)
        self.assertEqual(
            (sample["cpu_load"], sample["free_ram"], sample["total_ram"]), (40, 12, 240)
        )
        full = self.root / "perf_telemetry.log"
        full.write_bytes(b"z" * 1048576)
        env = dict(os.environ, FIXTURE=str(self.root))
        sample = subprocess.check_output(["sh", program, "--sample"], env=env, text=True)
        self.assertEqual(device.parse_log_line(sample)["cpu_load"], 40)
        stopped = subprocess.run(
            ["sh", program, "--once"], env=env, capture_output=True, check=False
        )
        self.assertNotEqual(stopped.returncode, 0)
        self.assertEqual(full.read_bytes(), b"z" * 1048576)

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires POSIX device fixtures")
    def test_csv_and_memory_collection_and_unavailable_zswap(self):
        def fixture(path):
            text = path.read_text().replace(
                ". /etc/retron-storage.sh",
                'USERDATA="$FIXTURE"\nuserdata_ready() { test -e "$FIXTURE/mounted"; }',
            )
            text = text.replace("/run/", str(self.root) + "/")
            text = text.replace("/sys/kernel/debug/zswap", str(self.root / "zswap"))
            text = text.replace("/proc/meminfo", str(self.root / "meminfo"))
            text = text.replace("pidof retroarch", "false")
            return subprocess.run(
                ["sh", "-c", text, "logger", "--once"],
                env=dict(os.environ, FIXTURE=str(self.root)),
                text=True,
                capture_output=True,
                timeout=5,
                check=False,
            )

        (self.root / "meminfo").write_text(
            "MemTotal: 245760 kB\nMemFree: 9216 kB\nMemAvailable: 13000 kB\n"
            "Cached: 2048 kB\nSwapCached: 777 kB\nSwapTotal: 50000 kB\nSwapFree: 25000 kB\n"
        )
        memory = USERDATA / "mem_monitor.sh"
        for script in (BOARD_CSV, memory):
            self.assertNotEqual(fixture(script).returncode, 0)
        self.assertFalse((self.root / "system").exists())
        self.assertFalse((self.root / "ram_monitor.log").exists())
        (self.root / "mounted").touch()
        result = fixture(BOARD_CSV)
        self.assertEqual(result.returncode, 0, result.stderr)
        log = self.root / "system/perf_telemetry.csv"
        samples, simulated = plot.read_samples(log)
        self.assertFalse(simulated)
        self.assertIsNone(samples[0][1]["zswap_pool_size"])
        self.assertEqual(samples[0][1]["mem_cached"], 2048)
        counters = self.root / "zswap"
        counters.mkdir()
        (counters / "stored_pages").write_text("15\n")
        (counters / "pool_total_size").write_text("8192\n")
        self.assertEqual(fixture(BOARD_CSV).returncode, 0)
        samples, _ = plot.read_samples(log)
        self.assertEqual(len(samples), 2)
        self.assertEqual(samples[1][1]["zswap_pool_size"], 8192)
        self.assertEqual(samples[1][1]["zswap_stored_pages"], 15)
        log.write_text("keep\n")
        self.assertNotEqual(fixture(BOARD_CSV).returncode, 0)
        self.assertEqual(log.read_text(), "keep\n")
        logged = fixture(memory)
        self.assertEqual(logged.returncode, 0, logged.stderr)
        self.assertIn("12MB", logged.stdout)
        existing = self.root / "ram_monitor.log"
        existing.unlink()
        existing.symlink_to(log)
        self.assertNotEqual(fixture(memory).returncode, 0)
        self.assertEqual(log.read_text(), "keep\n")


if __name__ == "__main__":
    unittest.main()
