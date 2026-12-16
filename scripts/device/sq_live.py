"""Prepare an opt-in SQ bench card file or watch its status on a private LAN.

Keep the original SQ-LIVE.TXT on the PC and copy it to the ROMS root only
on a bench card. The label separates runs. Packets are unauthenticated and
must never trigger a write, reboot, power change or other automated action.
"""
import argparse
import ipaddress
import re
import secrets
import socket
import sys
import time
from pathlib import Path
from typing import NamedTuple

PORT = 39307
PRIVATE = tuple(ipaddress.ip_network(net) for net in
                ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
DRIVERS = {"asix", "ax88179_178a", "r8152", "cdc_ether", "cdc_ncm",
           "smsc95xx", "dm9601", "sr9700", "lan78xx"}
LINKS = {"NO ROUTE", "NO DNS", "LAN READY", "TESTING", "TCP OK",
         "DNS FAIL", "TCP FAIL", "TIMEOUT"}
SESSIONS = {"WAIT", "STARTED", "RECOVERY", "STOP", "SAVING", "SYNC_ERROR",
            "RELEASED", "EXIT"}
MAX_AGE = 8


def private_address(value):
    addr = ipaddress.IPv4Address(value)
    if str(addr) != value or not any(addr in net for net in PRIVATE):
        raise ValueError("Use the PC's private LAN IPv4 address.")
    return value


def prepare(ip, path):
    address = private_address(ip)
    if path.name != "SQ-LIVE.TXT":
        raise ValueError("Choose a fresh PC path ending in SQ-LIVE.TXT.")
    with path.open("xb") as out:
        out.write(f"SQ1 {address} {secrets.token_hex(8)}\n".encode("ascii"))
    print(f"Created {path} for {address}. Keep this copy on the PC.")
    print("To opt in, copy the file to the root of the test card's ROMS volume.")


def config(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Choose the PC copy of SQ-LIVE.TXT.")
    with path.open("rb") as source:
        record = re.fullmatch(rb"SQ1 ([0-9.]{7,15}) ([0-9a-f]{16})\n", source.read(65))
    if record is None:
        raise ValueError("Invalid SQ-LIVE.TXT. Use the original PC file.")
    return private_address(record[1].decode("ascii")), record[2].decode("ascii")


class Sample(NamedTuple):
    uptime: int
    boot: int
    driver: str
    link: str
    roms: str
    log: str
    kernel: str
    cart: str
    session: str
    code: int

    def matches(self, goal):
        if goal == "started":
            return self.session == "STARTED"
        if goal == "late":
            return self.log == "OK"
        if goal == "loader":
            return self.cart == "LOADER"
        if goal == "released":
            return self.session == "RELEASED" and self.code == 0
        return False

    def display(self):
        code = "" if self.code == -1 else f" exit {self.code}"
        boot = "?" if self.boot < 1 else str(self.boot)
        return (f"Boot {boot} +{self.uptime}s  {self.driver} {self.link}  "
                f"ROMS {self.roms}  LOG {self.log}  KERNEL {self.kernel}  "
                f"CART {self.cart}  {self.session}{code}")


def decode(data, label):
    """Decode only the small fixed vocabulary emitted by sq_live.c."""
    if not 0 < len(data) < 192:
        return None
    try:
        version, tag, up, boot, driver, link, rom, log, kernel, cart, state, code = (
            data.decode("ascii").split("|"))
        if version != "SQ1" or tag != label or driver not in DRIVERS or link not in LINKS:
            return None
        if state not in SESSIONS:
            return None
        if (rom, log, kernel, cart) != ("?",) * 4 and (
                rom not in {"OK", "LOCAL"} or log not in {"WAIT", "OK"} or
                kernel not in {"WAIT", "CHECK", "OK"} or
                cart not in {"NONE", "LOADER", "COPIED", "MULTI", "READER", "EMPTY", "CHECK"}):
            return None
        for value, lo, hi in ((up, 0, 2147483647), (boot, -1, 999999999), (code, -1, 255)):
            if str(int(value)) != value or not lo <= int(value) <= hi:
                return None
        if boot == "0" or (state == "RELEASED" and code != "0"):
            return None
        if state == "EXIT" and code == "-1":
            return None
        if state in {"WAIT", "STARTED", "SAVING", "RECOVERY"} and code != "-1":
            return None
        return Sample(int(up), int(boot), driver, link, rom, log, kernel, cart, state, int(code))
    except ValueError:
        return None


def watch(sock, label, seconds, goal=None):
    end = time.monotonic() + seconds
    last_seen = time.monotonic()
    previous = source = None
    stale = False
    while time.monotonic() < end:
        now = time.monotonic()
        if not stale and now - last_seen >= MAX_AGE:
            print("No fresh SQ status. Check the link, card file and receiver address.", flush=True)
            stale, previous, source = True, None, None
        sock.settimeout(min(1.0, max(0.01, end - now)))
        try:
            data, (peer, _) = sock.recvfrom(193)
        except socket.timeout:
            continue
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10040:  # oversized UDP datagram
                continue
            raise
        try:
            private_address(peer)
        except ValueError:
            continue
        sample = decode(data, label)
        if sample is None or (source and source != peer):
            continue
        if previous and previous.boot == sample.boot and previous.uptime >= sample.uptime:
            continue
        if previous is None or sample[1:] != previous[1:] or sample.uptime // 30 != previous.uptime // 30:
            print(f"{peer}  {sample.display()}", flush=True)
        if (goal and previous and previous.boot == sample.boot and
                previous.uptime < sample.uptime <= previous.uptime + MAX_AGE and
                previous.matches(goal) and sample.matches(goal)):
            print(f"Observed {goal} twice. Confirm physical results separately.")
            return 0
        previous, source, stale = sample, peer, False
        last_seen = time.monotonic()
    if goal:
        print(f"Timed out waiting for two fresh {goal} readings.", file=sys.stderr)
        return 1
    return 0 if previous and time.monotonic() - last_seen < MAX_AGE else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    make = cmds.add_parser("prepare", help="create a new PC copy of SQ-LIVE.TXT")
    make.add_argument("ip", help="this PC's private IPv4 address on the SQ LAN")
    make.add_argument("--output", type=Path, default=Path("SQ-LIVE.TXT"))
    monitor = cmds.add_parser("watch", help="display incoming status only")
    monitor.add_argument("file", type=Path, help="PC copy of SQ-LIVE.TXT")
    monitor.add_argument("--seconds", type=int, default=600)
    monitor.add_argument("--until", choices=("started", "late", "loader", "released"))
    args = parser.parse_args()
    if args.action == "prepare":
        prepare(args.ip, args.output)
        return 0
    if not 1 <= args.seconds <= 86400:
        parser.error("--seconds must be between 1 and 86400")
    host, label = config(args.file)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((host, PORT))
        print(f"Listening on {host} UDP {PORT} for {args.seconds}s. "
              "Status is advisory and unauthenticated.", flush=True)
        return watch(sock, label, args.seconds, args.until)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        sys.exit(f"SQ live status failed. {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
