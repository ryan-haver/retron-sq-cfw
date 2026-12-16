#!/usr/bin/env python3
"""Plot RAM, swap and zswap samples. The CSV has no kernel panic counter."""

import argparse
import csv
import datetime
import sys
from pathlib import Path

METRICS = (
    "mem_total",
    "mem_free",
    "mem_avail",
    "mem_cached",
    "swap_total",
    "swap_free",
    "zswap_stored_pages",
    "zswap_pool_size",
)


def read_samples(path):
    path = Path(path)
    simulated = "simulated" in path.stem.lower()
    samples = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames or []
        if len(set(header)) != len(header) or not {"timestamp", *METRICS}.issubset(header):
            raise ValueError("CSV is missing required metrics or contains duplicate columns")
        for row in reader:
            try:
                when = datetime.datetime.strptime(row["timestamp"], "%Y-%m-%d %H:%M:%S")
                missing_zswap = row["zswap_stored_pages"] == row["zswap_pool_size"] == ""
                values = {
                    field: None if missing_zswap and field.startswith("zswap_") else int(row[field])
                    for field in METRICS
                }
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid timestamp or metric at line {reader.line_num}") from exc
            if (
                min(v for v in values.values() if v is not None) < 0
                or not values["mem_total"]
                or None in row
                or values["swap_free"] > values["swap_total"]
                or any(
                    values[key] > values["mem_total"]
                    for key in ("mem_free", "mem_avail", "mem_cached")
                )
            ):
                raise ValueError(f"Invalid memory counters at line {reader.line_num}")
            if samples and when < samples[-1][0]:
                raise ValueError(f"Timestamps out of order at line {reader.line_num}")
            simulated |= (row.get("source") or "").strip().lower() == "simulated"
            samples.append((when, values))
    if not samples:
        raise ValueError("CSV contains no samples")
    return samples, simulated


def render(samples, simulated, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    elapsed = [(time - samples[0][0]).total_seconds() for time, _ in samples]
    values = [v for _, v in samples]
    figure, (ram, swap) = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    try:
        source = "Simulated data" if simulated else "CSV measurements"
        figure.suptitle(
            f"RetroN SQ memory use  |  {source}  |  {len(samples)} samples", weight="bold"
        )
        for key, label, color in (
            ("mem_avail", "Available", "#006d77"),
            ("mem_free", "Free", "#355c9a"),
            ("mem_cached", "Cached", "#c65313"),
        ):
            ram.plot(elapsed, [v[key] / 1024 for v in values], label=label, color=color)
        swap.plot(
            elapsed,
            [(v["swap_total"] - v["swap_free"]) / 1024 for v in values],
            label="Swap used",
            color="#355c9a",
        )
        has_zswap = any(v["zswap_stored_pages"] is not None for v in values)
        if has_zswap:
            for key, scale, label, color in (
                ("zswap_stored_pages", 4 / 1024, "Stored pages (4 KiB each)", "#c65313"),
                ("zswap_pool_size", 1 / 1048576, "Compressed pool", "#006d77"),
            ):
                swap.plot(
                    elapsed,
                    [None if v[key] is None else v[key] * scale for v in values],
                    label=label,
                    color=color,
                )
        swap_title = "Swap and zswap" if has_zswap else "Swap (zswap counters unavailable)"
        for axis, title in ((ram, "RAM"), (swap, swap_title)):
            axis.set(title=title, xlabel="Elapsed seconds", ylabel="MiB")
            axis.set_ylim(bottom=0)
            axis.grid(axis="y", alpha=0.25)
            axis.legend(frameon=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output, dpi=150)
    finally:
        plt.close(figure)


def parse_and_plot(csv_path, output_img_path):
    try:
        samples, simulated = read_samples(csv_path)
        if Path(output_img_path).exists() and Path(csv_path).samefile(output_img_path):
            raise ValueError("Output would overwrite input data")
        render(samples, simulated, Path(output_img_path))
    except (ImportError, OSError, ValueError, csv.Error) as exc:
        print(f"Cannot plot telemetry: {exc}", file=sys.stderr)
        return False
    print(f"Saved {len(samples)} samples to {output_img_path}")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", default="/userdata/system/perf_telemetry.csv")
    parser.add_argument("--output", default="telemetry_plot_example.png")
    args = parser.parse_args()
    sys.exit(0 if parse_and_plot(args.csv, args.output) else 1)
