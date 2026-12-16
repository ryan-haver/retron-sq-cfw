"""Offline checks for SQ USB Ethernet and the explicit offline build."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts/build"))
import build_release
import sq_ethernet as net
import smoke_ethernet


class EthernetBuild(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "requires Linux shell and proc format")
    def test_frontend_snapshot_checks_process_start_and_recovery(self):
        text = (REPO / "cfw/ethernet/bench-snapshot.sh").read_text()
        # Use the status function from the image against disposable proc and
        # runtime files. No host PID, system paths or real console involved.
        status = text[text.index("show() {"):text.index("progress() {")]
        script = """
            run="$1"; net="$1"
            userdata_ready() { return 0; }
        """ + status.replace("/proc/", "$run/proc/").replace("/etc/sq-build", "$run/build").replace(
            "file=/sys/", "file=$run/sys/"
        ) + "\nstatus"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = root / "proc/42"
            proc.mkdir(parents=True)
            (proc / "exe").symlink_to("/usr/bin/retroarch")
            (proc / "maps").write_text("x /usr/lib/libretro/gpsp_libretro.so\n")
            (root / "recovery.log").write_text("private\n")
            (root / "clock.log").write_text("clock_source=build\nclock_resumed_from=1797100000\nprivate\n")
            (root / "proc/meminfo").write_text(
                "MemAvailable: 189123 kB\nprivate\nMemAvailable: 2 kB\nShmem: 7200 kB\n"
                "AnonPages: 8234 kB\nCached: 44567 kB\nCmaFree: 0 kB\nSwapFree: 51196 kB\n"
                "SUnreclaim: 4567 kB\nShmemHugePages: 997 kB\n")
            (proc / "status").write_text(
                "VmRSS: 17500 kB\nVmSize: 24567 kB\nVmRSS: 2 kB\nprivate\n")
            for sensor, value in (("devices/system/cpu/cpu0/cpufreq/scaling_cur_freq", "1200000"),
                                  ("class/devfreq/10091000.gpu/cur_freq", "private")):
                path = root / "sys" / sensor
                path.parent.mkdir(parents=True)
                path.write_text(value + "\n")
            for state, birth, expected in (("S", "456", True), ("Z", "456", False),
                                           ("S", "999", False), ("S", "", False)):
                (root / "game.pid").write_text("42 " + birth + "\n")
                (proc / "stat").write_text(f"42 (game ) name) {state} " + "0 "*18 + "456 77\n")
                result = subprocess.check_output(["sh", "-ec", script, "test", root], text=True)
                self.assertEqual("frontend retroarch" in result, expected)
                self.assertEqual("core gpsp_libretro.so" in result, expected)
                self.assertEqual("frontend_kib 17500" in result, expected)
                self.assertEqual("frontend_virtual_kib 24567" in result, expected)
                self.assertEqual(result.count("frontend_kib "), int(expected))
                self.assertIn("clock report", result)
                self.assertIn("available_kib 189123", result)
                self.assertEqual(result.count("available_kib "), 1)
                for line in ("shared_kib 7200", "anonymous_kib 8234", "cached_kib 44567",
                             "cma_free_kib 0", "swap_free_kib 51196",
                             "unreclaimable_slab_kib 4567"):
                    self.assertIn(line, result.splitlines())
                self.assertNotIn("997", result)
                self.assertIn("cpu_khz 1200000", result)
                self.assertNotIn("gpu_hz", result)
                self.assertIn("flag recovery.log", result)
                self.assertNotIn("private", result)
            (root / "proc/meminfo").write_text(
                "MemAvailable: 152 MB\nShmem: -12 kB\nAnonPages: 12 kB private\n"
                "Cached: 12345678901 kB\nCmaFree: private kB\n")
            result = subprocess.check_output(["sh", "-ec", script, "test", root], text=True)
            self.assertNotIn("_kib ", result)
            self.assertNotIn("private", result)

    def test_packed_adapters_need_exact_alias_and_load_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            order = root / "modules"
            names = list(smoke_ethernet.BENCH_ALIASES)
            order.write_text("\n".join(names) + "\n")
            for name, alias in smoke_ethernet.BENCH_ALIASES.items():
                (root / (name + ".ko")).write_bytes(b"\0alias=" + alias + b"\0")
            smoke_ethernet.check_bench_drivers(root)
            order.write_text("\n".join(names[1:]) + "\n")
            with self.assertRaisesRegex(ValueError, "missing or repeated"):
                smoke_ethernet.check_bench_drivers(root)
            order.write_text("\n".join(names) + "\n")
            path = root / "asix.ko"
            path.write_bytes(path.read_bytes().replace(b"p1780", b"p178A"))
            with self.assertRaisesRegex(ValueError, "missing bench USB alias"):
                smoke_ethernet.check_bench_drivers(root)

    def test_ethernet_default_for_all_editions_preserves_offline_image(self):
        for flags in ({}, {"library_image": True}, {"universal": True}):
            base = build_release.output_name(SimpleNamespace(usb_ethernet=False, **flags))
            name = build_release.output_name(SimpleNamespace(**flags))
            self.assertEqual(name, build_release.output_name(SimpleNamespace(usb_ethernet=True, **flags)))
            flavor = "Universal" if "universal" in flags else "Hardware" if flags else "Standard"
            self.assertEqual(name, f"RetroN-SQ-{flavor}-11-Ethernet.img")
            self.assertNotEqual(name, base)
        self.assertEqual(len(net.MODULES), 13)
        self.assertLess(list(net.MODULES).index("cdc_ether"), list(net.MODULES).index("r8152"))

    def test_defaults_preserve_unrelated_userdata(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            file = root / "retroarch/retroarch.cfg"
            file.parent.mkdir()
            file.write_text('netplay_public_announce = "true"\nvideo_driver = "gl"\n')
            net.private_defaults(root)
            actual = file.read_text()
            self.assertIn('video_driver = "gl"', actual)
            for key in ("netplay_public_announce", "netplay_nat_traversal",
                        "network_cmd_enable", "network_remote_enable", "menu_show_core_updater"):
                self.assertIn(key + ' = "false"', actual)
                self.assertEqual(actual.count(key + " = "), 1)

    @unittest.skipUnless((REPO / "firmware/boot-stock.img").is_file(), "local stock boot required")
    def test_stock_export_boundaries_and_driver_dependencies(self):
        image = net.extract((REPO / "firmware/boot-stock.img").read_bytes())["Image"]
        symbols = net.stock_exports(image)
        self.assertEqual(len(symbols), 7467)
        for name in ("alloc_etherdev_mqs", "usb_submit_urb", "eth_type_trans", "usb_register_driver"):
            self.assertIn(name, symbols)
        self.assertNotIn("mii_ethtool_gset", symbols)
        self.assertNotIn("usbnet_probe", symbols)
        with self.assertRaises(ValueError):
            net.stock_exports(image.replace(net.VERMAGIC, b"X" * len(net.VERMAGIC)))

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("gcc"), "host C compiler")
    def test_check_requires_explicit_hold(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "test"
            subprocess.run(["gcc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            REPO / "tests/sq_link_test.c", "-o", binary], check=True)
            subprocess.run([binary], cwd=folder, check=True, timeout=5)


@unittest.skipUnless(sys.platform.startswith("linux"), "BusyBox shell fixtures")
class Lease(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.box = Path(temp.name)
        for name in ("run/sq-ethernet", "tmp", "sys/class/net/usb0", "bin"):
            (self.box / name).mkdir(parents=True)
        self.run_dir = self.box / "run/sq-ethernet"
        self.resolver = self.box / "tmp/resolv.conf"
        self.commands = self.box / "commands"
        (self.run_dir / "interface").write_text("usb0\n")
        (self.run_dir / "index").write_text("8\n")
        (self.box / "sys/class/net/usb0/ifindex").write_text("8\n")
        for name in ("ifconfig", "ip"):
            cmd = self.box / "bin" / name
            cmd.write_text('#!/bin/sh\necho "' + name + ' $*" >> "$BOX/commands"\n')
            cmd.chmod(0o755)
        script = (REPO / "cfw/ethernet/lease.sh").read_text()
        for original in ("/tmp/", "/run/sq-ethernet", "/sys/class/"):
            script = script.replace(original, str(self.box) + original)
        self.script = self.box / "lease"
        self.script.write_text(script)

    def event(self, event, expected=0, **fields):
        env = dict(BOX=str(self.box), PATH=str(self.box / "bin") + ":/bin:/usr/bin",
                   interface="usb0", ip="192.0.2.10", subnet="255.255.255.0",
                   router="192.0.2.1", dns="192.0.2.2 192.0.2.3")
        env.update(fields)
        result = subprocess.run(["sh", self.script, event], cwd=self.box, env=env,
                                timeout=5, capture_output=True)
        self.assertEqual(result.returncode, expected, result.stderr)

    def test_renewals_clear_missing_options(self):
        self.event("bound", domain="ignored", dns="192.0.2.2 invalid 192.0.2.3")
        self.assertEqual(self.resolver.read_text(), "nameserver 192.0.2.2\nnameserver 192.0.2.3\n")
        self.assertIn("route replace default via 192.0.2.1 dev usb0", self.commands.read_text())
        state = self.run_dir / "lease"
        self.assertEqual(state.read_text(), "LAN READY\n")
        self.event("renew", dns="999.1.2.3", router="192.0.2.254")
        self.assertEqual(self.resolver.read_text(), "")
        self.assertEqual(state.read_text(), "NO DNS\n")
        self.event("renew", router="")
        self.assertEqual(state.read_text(), "NO ROUTE\n")
        self.assertIn("route del default dev usb0", self.commands.read_text())
        self.event("deconfig")
        self.assertFalse(self.resolver.exists())
        self.assertIn("addr flush dev usb0", self.commands.read_text())

    def test_wrong_interface_and_delayed_reply_are_ignored(self):
        self.event("bound", expected=1, interface="lo")
        (self.box / "sys/class/net/usb0/ifindex").write_text("9\n")
        self.event("renew", expected=1)
        self.assertFalse(self.commands.exists())
        self.assertFalse(self.resolver.exists())

    def test_bad_address_and_no_lease(self):
        self.event("bound", expected=1, ip="192.0.2.333")
        self.assertNotIn("ifconfig", self.commands.read_text())
        self.assertEqual((self.run_dir / "lease").read_text(), "DHCP WAIT\n")
        self.event("leasefail")
        self.assertFalse(self.resolver.exists())
