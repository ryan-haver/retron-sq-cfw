"""Review a local SQ Motion trace from Get-SQScreen.ps1. No camera or console access."""
import argparse
import json
from pathlib import Path
from statistics import median


def require(value, reason):
    if not value:
        raise ValueError(reason)


def analyze(trace):
    require(isinstance(trace, dict) and trace.get("System") in ("GB", "GBC", "NES", "SNES"),
            "Expected an SQ Motion trace")
    times, ticks = trace.get("AcquiredMs"), trace.get("Positions")
    require(isinstance(times, list) and isinstance(ticks, list)
            and 8 <= len(times) == len(ticks) <= 2000, "Missing or inconsistent samples")
    require(all(type(t) is int and 0 <= t <= 21000 for t in times)
            and all(a < b for a, b in zip(times, times[1:])), "Invalid PC acquisition times")
    require(all(type(v) in (float, int) and (v == -1 or 0 <= v <= 14) for v in ticks),
            "Invalid position")
    valid = [(t, x) for t, x in zip(times, ticks) if x != -1]
    require(type(trace.get("Detected")) is int and trace["Detected"] == len(valid)
            and len(valid) >= max(5, len(times) / 2), "Invalid or insufficient detections")

    # Four consecutive observations establish the endpoint. A miss is
    # never counted as a visit to zero. Keep the last departure on a retry.
    stops = []
    for i in range(3, len(ticks)):
        group = ticks[i-3:i+1]
        if all(0 <= x < 0.4 for x in group):
            end = 0
        elif all(x > 13.6 for x in group):
            end = 14
        else:
            continue
        if stops and end == stops[-1][0]:
            stops[-1][2] = times[i]
        else:
            stops.append([end, times[i-3], times[i]])
    require(len(stops) >= 2, "No complete sweep between two stable endpoints")

    traversals = []
    for (start, _, left), (end, right, _) in zip(stops, stops[1:]):
        path = [(t, x if start == 0 else 14 - x) for t, x in valid if left <= t <= right]
        require(len(path) >= 2, "Missing sweep observations")
        # Ask when the camera first sees the robot cross each half-tick.
        # Repeated timestamps flag moves the camera could not separate.
        crossings = [next(t for t, x in path if x >= step + 0.5) for step in range(14)]
        intervals = [b - a for a, b in zip(crossings, crossings[1:])]
        backwards = max(a - b for (_, a), (_, b) in zip(path, path[1:]))
        gap = max(b - a for (a, _), (b, _) in zip(path, path[1:]))
        # A change of direction or a large gap can make a duration misleading.
        # Keep these events visible and omit their time from the median.
        reliable = backwards < 0.75 and gap <= 150 and min(intervals) > 0
        traversals.append(dict(start=start, end=end, crossings_ms=crossings,
                               unresolved_steps=intervals.count(0), largest_gap_ms=gap,
                               reversal=backwards >= 0.75,
                               central_ten_ms=crossings[11] - crossings[1] if reliable else None))

    durations = [v["central_ten_ms"] for v in traversals if v["central_ten_ms"] is not None]
    spacing = [b - a for a, b in zip(times, times[1:])]
    return dict(system=trace["System"], samples=len(ticks), detected=len(valid),
                max_sample_gap_ms=max(spacing), max_valid_gap_ms=max(b - a for
                    (a, _), (b, _) in zip(valid, valid[1:])),
                endpoints=[s[0] for s in stops], sweeps=traversals,
                median_central_ten_ms=median(durations) if durations else None)


def read_trace(path):
    with path.open("rb") as stream:
        data = stream.read(131073)
    require(len(data) <= 131072, "Oversized camera trace")
    return analyze(json.loads(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="local trace in JSON format")
    parser.add_argument("--json", action="store_true", help="include all crossing times")
    args = parser.parse_args()
    try:
        result = read_trace(args.trace)
    except (ValueError, OSError, RecursionError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"{result['system']} recognized {result['detected']} of {result['samples']} samples. "
          f"Largest gap between recognized positions {result['max_valid_gap_ms']} ms.")
    kept = sum(row["central_ten_ms"] is not None for row in result["sweeps"])
    print(f"Timed {kept} of {len(result['sweeps'])} full sweeps.")
    if kept:
        print(f"Median for ten interior steps {result['median_central_ten_ms']} ms.")
    if kept < len(result["sweeps"]):
        print("Omitted sweeps with a direction reversal, unresolved step or gap over 150 ms.")
    print("These are sampled robot positions. HDMI frame rate and input latency are unmeasured.")


if __name__ == "__main__":
    main()
