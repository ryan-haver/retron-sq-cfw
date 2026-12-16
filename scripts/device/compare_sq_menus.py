"""Compare consecutive idle-menu samples offline. Use one frontend session."""
import argparse
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure_sq_session import METRICS, check, parse_session_reports, parse_status


MEMORY = tuple(key for key in METRICS if key.endswith("_kib"))


def number(value):
    return type(value) in (int, float) and 0 <= value < 1e12 and isfinite(value)


def snapshot_lines(lines):
    check(isinstance(lines, list) and all(isinstance(x, str) and x.isascii()
          and "\n" not in x and "\r" not in x for x in lines), "Invalid snapshot lines.")
    return ("\n".join(lines) + "\n").encode("ascii")


def read_window(path):
    """Recalculate every median from samples. Never substitute zero for missing data."""
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    check(len(raw) <= 1024 * 1024, "Oversized menu record.")
    data = json.loads(raw)
    check(isinstance(data, dict), "Invalid menu record.")
    if "status" in data:
        # SQ 11 bench records predate timed sampling of the menu.
        check(not {"samples", "session_reports", "complete", "reason"}.intersection(data),
              "Mixed snapshot and timed measurement.")
        identity, sample = parse_status(snapshot_lines(data["status"]), "menu")
        if "reports" in data:
            identity["session_reports"] = parse_session_reports(snapshot_lines(data["reports"]))
        rows = [sample]
        mode = "snapshot"
    else:
        check(data.get("complete") is True and "reason" not in data and
              data.get("core") == "menu", "Expected a completed menu measurement.")
        identity = data.get("device")
        rows = data.get("samples")
        mode = "timed"
        check(isinstance(identity, dict) and isinstance(identity.get("build"), str)
              and type(identity.get("boot")) is int and identity["boot"] > 0,
              "Missing device identity.")
        if "session_reports" in data:
            phases = data["session_reports"]
            check(isinstance(phases, dict) and "START" in phases
                  and set(phases) <= {"START", "RESET", "EXIT"}
                  and all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
                          for v in phases.values()), "Invalid session hashes.")
            mode = "timed-checked"
            identity = {**identity, "session_reports": phases}
        check(isinstance(rows, list) and len(rows) >= 2 and
              all(isinstance(row, dict) for row in rows), "Missing menu samples.")
        requested, interval = data.get("requested_s"), data.get("interval_s")
        check(type(requested) is int and type(interval) is int and
              5 <= interval <= 60 and interval <= requested <= 3600,
              "Invalid measurement duration.")
        for i, row in enumerate(rows):
            check(all(number(row.get(k)) for k in ("uptime_s", "pc_elapsed_s", "request_s"))
                  and row["request_s"] < interval, "Invalid sample timing.")
            if i:
                check(row["uptime_s"] > rows[i-1]["uptime_s"] and
                      0 < row["pc_elapsed_s"] - rows[i-1]["pc_elapsed_s"] <= interval + 2,
                      "Missing or out-of-order sample.")
            elapsed = row["uptime_s"] - rows[0]["uptime_s"]
            check(abs(elapsed - row["pc_elapsed_s"]) <=
                  2 + max(row["request_s"], rows[0]["request_s"]), "Inconsistent clocks.")
        check(round(elapsed, 2) == data.get("observed_s") and
              round(elapsed, 2) >= requested and rows[-1]["pc_elapsed_s"] >= requested,
              "Incomplete sample window.")

    values = {}
    for key in MEMORY:
        series = [row[key] for row in rows if key in row]
        check(all(type(v) is int and 0 <= v < 10**10 for v in series),
              "Invalid memory counter.")
        if len(series) == len(rows):
            values[key] = median(series)
    check("available_kib" in values, "Available memory missing from at least one sample.")
    return identity, mode, dict(start=rows[0]["uptime_s"], end=rows[-1]["uptime_s"],
                                count=len(rows), median=values)


def compare(paths):
    windows = []
    snapshot_session = None
    for path in paths:
        device, mode, current = read_window(path)
        if mode == "snapshot" and "session_reports" in device:
            # Older runs queried the report list only at checkpoints. Keep
            # the first checkpoint even across intervening status-only files.
            hashes = device.pop("session_reports")
            check(snapshot_session is None or snapshot_session == hashes,
                  "Different frontend session in snapshot reports.")
            snapshot_session = hashes
        if not windows:
            expected = device, mode
        else:
            check((device, mode) == expected, "Different boot, build, clock, session or sample type.")
            check(current["start"] > windows[-1]["end"], "Overlapping or reversed windows.")
        windows.append(current)
    check(len(windows) >= 2, "Supply the baseline and at least one return to the menu.")
    keys = [key for key in MEMORY if all(key in row["median"] for row in windows)]
    for before, after in zip(windows, windows[1:]):
        after["change_kib"] = {k: after["median"][k] - before["median"][k] for k in keys}
    return windows, {k: windows[-1]["median"][k] - windows[0]["median"][k] for k in keys}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+", help="JSON files in capture order")
    parser.add_argument("--json", action="store_true", help="emit numeric results only")
    args = parser.parse_args()
    try:
        windows, change = compare(args.files)
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps({"windows": windows, "net_change_kib": change}, indent=2))
        return
    print("Idle menu medians in KiB. Negative change means less memory available.")
    print(f"{'Run':>4} {'Uptime':>11} {'Samples':>8} {'Available':>12} {'Change':>11} {'RSS':>10}")
    for i, row in enumerate(windows):
        values = row["median"]
        delta = f"{row['change_kib']['available_kib']:+,}" if i else "-"
        rss = f"{values['frontend_kib']:,}" if "frontend_kib" in values else "-"
        print(f"{i:4} {row['start']:11.2f} {row['count']:8} {values['available_kib']:12,} "
              f"{delta:>11} {rss:>10}")
    print("Net change in complete counters (KiB)")
    for key, value in change.items():
        print(f"  {key[:-4]:>20} {value:+,}")
    print("Confirm the same menu on HDMI and no RESET during this series.")


if __name__ == "__main__":
    main()
