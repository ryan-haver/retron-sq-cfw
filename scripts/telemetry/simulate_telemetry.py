"""Produce reproducible, explicitly marked sample data for testing the plotter."""

import argparse
import csv
import datetime
import random
from pathlib import Path

FIELDS = (
    "timestamp",
    "mem_total",
    "mem_free",
    "mem_avail",
    "mem_cached",
    "swap_total",
    "swap_free",
    "zswap_stored_pages",
    "zswap_pool_size",
    "zswap_limit_hits",
    "zswap_rejects",
    "source",
)


def generate_telemetry(filename, seed=0):
    rng = random.Random(seed)
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(FIELDS)
        start = datetime.datetime(2026, 6, 26, 3, 33, 18)
        total, swap_total = 262144, 131072  # KiB
        free, cached, pages, limit_hits = 120000, 30000, 0, 0
        for i in range(120):
            if 18 <= i < 54:
                free = max(10000, free - rng.randint(2000, 3200))
                cached += rng.randint(500, 1500)
            elif 54 <= i < 90:
                free = max(10000, free + rng.randint(-2000, 2000))
                pages += rng.randint(250, 650)
            elif i >= 90:
                free = min(120000, free + rng.randint(5000, 10000))
                cached = max(30000, cached - rng.randint(1000, 2500))
                pages = max(0, pages - rng.randint(500, 1000))
            available = min(total, free + cached // 2)
            stored = min(pages, 12500)
            if pages > stored:
                limit_hits += 1
            timestamp = start + datetime.timedelta(seconds=i * 2)
            writer.writerow(
                [
                    timestamp,
                    total,
                    free,
                    available,
                    cached,
                    swap_total,
                    max(0, swap_total - pages * 4),
                    stored,
                    stored * 2048,
                    limit_hits,
                    0,
                    "simulated",
                ]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("perf_telemetry_simulated.csv"))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    try:
        generate_telemetry(args.output, args.seed)
    except OSError as error:
        parser.error(str(error))
    print(f"Simulated telemetry saved to {args.output}")
