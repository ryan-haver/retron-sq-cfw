#!/usr/bin/env python3
import os
import re
import sys
from datetime import datetime


def parse_log_line(line):
    """
    Parses a single line of the telemetry log.
    Example lines:
    [2026-06-25 06:01:42] CPU-Load: 8% | Core0: 1008MHz (interactive) | Free-RAM: 184MB/256MB | Emulation: IDLE (No Emulation Active)
    [2026-06-25 06:01:57] CPU-Load: 42% | Core0: 1200MHz (performance) | Free-RAM: 138MB/256MB | Emulation: RUNNING | PID: 1284 | RSS: 46MB | Threads: 3 | State: S (sleeping)
    """
    # Timestamp extraction
    ts_match = re.match(r"^\[([\d\-\s:]+)\]", line)
    if not ts_match:
        return None

    timestamp_str = ts_match.group(1)
    try:
        timestamp = datetime.strptime(timestamp_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None

    # Extract CPU Load
    cpu_match = re.search(r"CPU-Load:\s*(\d+)%", line)

    # Extract Free RAM
    ram_match = re.search(r"Free-RAM:\s*(\d+)MB/(\d+)MB", line)

    # Extract Emulation State
    emu_match = re.search(r"Emulation:\s*([A-Z]+)", line)
    if not (cpu_match and ram_match and emu_match):
        return None
    cpu_load = int(cpu_match.group(1))
    free_ram, total_ram = map(int, ram_match.groups())
    emu_state = emu_match.group(1)
    if (
        cpu_load > 100
        or not 0 < total_ram
        or free_ram > total_ram
        or emu_state not in {"IDLE", "RUNNING"}
    ):
        return None

    # Extract RSS if running
    rss_match = re.search(r"RSS:\s*(\d+)MB", line)
    if emu_state == "RUNNING" and not rss_match:
        return None
    rss_mem = int(rss_match.group(1)) if rss_match else 0

    return {
        "timestamp": timestamp,
        "time_str": timestamp.strftime("%H:%M:%S"),
        "cpu_load": cpu_load,
        "free_ram": free_ram,
        "total_ram": total_ram,
        "emu_state": emu_state,
        "rss_mem": rss_mem,
        "raw": line.strip(),
    }


def generate_ascii_graph(entries):
    print("\n" + "=" * 80)
    print(" REPORTED FREE RAM INCLUDING BUFFERS AND CACHE ")
    print("=" * 80)

    max_cols = 40  # Max length of the bar
    for entry in entries:
        bar_len = int((entry["free_ram"] / entry["total_ram"]) * max_cols)
        bar_len = max(0, min(max_cols, bar_len))
        bar = "=" * bar_len + "." * (max_cols - bar_len)

        # Color coding indicators for terminal output
        status = "OK"
        if entry["free_ram"] <= 15:
            status = "15 MiB or less"
        elif entry["free_ram"] <= 20:
            status = "! WARNING !"

        emu_info = f"Core RSS: {entry['rss_mem']}MB" if entry["emu_state"] == "RUNNING" else "Idle"
        print(
            f"[{entry['time_str']}] Free: {entry['free_ram']:3d}MB |{bar}| [{entry['emu_state']:7s}] ({emu_info}) {status}"
        )
    print("=" * 80 + "\n")


def generate_matplotlib_plot(entries, output_path):
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("[!] Matplotlib is not available. Skipping PNG graph generation.")
        return False

    timestamps = [e["timestamp"] for e in entries]
    free_ram = [e["free_ram"] for e in entries]
    cpu_load = [e["cpu_load"] for e in entries]
    rss_mem = [e["rss_mem"] for e in entries]

    fig, ax1 = plt.subplots(figsize=(10, 6))

    # CPU Load Plotting on Primary Y-Axis
    color = "tab:red"
    ax1.set_xlabel("Sample time", fontweight="bold", labelpad=10)
    ax1.set_ylabel("CPU Load (%)", color=color, fontweight="bold")
    cpu_line = ax1.plot(timestamps, cpu_load, color=color, linewidth=2, label="CPU load")
    ax1.tick_params(axis="y", labelcolor=color)
    ax1.set_ylim(0, 105)
    ax1.grid(True, linestyle=":", alpha=0.6)

    # Free Memory and RetroArch RSS on Secondary Y-Axis
    ax2 = ax1.twinx()
    color_ram = "tab:blue"
    color_rss = "tab:green"
    ax2.set_ylabel("Memory (MiB)", color="black", fontweight="bold")
    ram_line = ax2.plot(
        timestamps,
        free_ram,
        color=color_ram,
        linestyle="--",
        linewidth=2,
        label="Free incl. buffers and cache",
    )
    rss_line = ax2.plot(
        timestamps, rss_mem, color=color_rss, linestyle=":", linewidth=2, label="RetroArch RSS"
    )
    ax2.tick_params(axis="y", labelcolor="black")
    ax2.set_ylim(0, max(e["total_ram"] for e in entries) * 1.05)

    # Formatting and labels
    plt.title(
        "RetroN SQ System Performance & Memory Telemetry (v3.8.48)",
        fontsize=14,
        fontweight="bold",
        pad=15,
    )

    # Combining legends
    lines = cpu_line + ram_line + rss_line
    labels = [line.get_label() for line in lines]
    ax1.legend(lines, labels, loc="upper left")

    fig.autofmt_xdate()
    plt.tight_layout()

    # Save visualization
    plt.savefig(output_path, dpi=150)
    plt.close()
    print(f"[+] Graphical telemetry report successfully generated and saved to: {output_path}")
    return True


def main():
    if len(sys.argv) < 2:
        print("Usage: ./parse_telemetry.py <path_to_telemetry.log> [output_plot.png]")
        sys.exit(1)

    log_path = sys.argv[1]
    output_plot_path = sys.argv[2] if len(sys.argv) > 2 else "telemetry_plot.png"

    if not os.path.exists(log_path):
        print(f"ERROR: Log file not found at '{log_path}'")
        sys.exit(1)
    if os.path.exists(output_plot_path) and os.path.samefile(log_path, output_plot_path):
        sys.exit("Output would overwrite the input log")

    entries = []
    sessions = 0
    invalid = 0

    with open(log_path, encoding="utf-8-sig") as f:
        for line in f:
            if "Telemetry Logging Session Initialized" in line:
                sessions += 1
                continue
            parsed = parse_log_line(line)
            if parsed:
                entries.append(parsed)
            elif "CPU-Load:" in line or "Free-RAM:" in line:
                invalid += 1

    if not entries:
        print("ERROR: No valid telemetry log entries parsed!")
        sys.exit(1)

    # Calculate metrics
    total_samples = len(entries)
    cpu_vals = [e["cpu_load"] for e in entries]
    ram_vals = [e["free_ram"] for e in entries]
    rss_vals = [e["rss_mem"] for e in entries if e["emu_state"] == "RUNNING"]

    avg_cpu = sum(cpu_vals) / len(cpu_vals)
    max_cpu = max(cpu_vals)
    min_ram = min(ram_vals)
    avg_ram = sum(ram_vals) / len(ram_vals)
    max_rss = max(rss_vals) if rss_vals else 0
    avg_rss = sum(rss_vals) / len(rss_vals) if rss_vals else 0

    warnings = sum(1 for e in entries if e["free_ram"] <= 20 and e["free_ram"] > 15)
    low = sum(1 for e in entries if e["free_ram"] <= 15)

    # Print Text-Based Report
    print("=" * 80)
    print(" RETRON SQ CFW PERFORMANCE ANALYSIS REPORT ")
    print("=" * 80)
    print(f"Session headers found  {sessions}")
    if invalid:
        print(f"Skipped {invalid} malformed samples", file=sys.stderr)
    print(f"Total Telemetry Log Samples: {total_samples}")
    print("-" * 80)
    print(f"CPU Utilization:   Avg: {avg_cpu:.1f}%   | Max: {max_cpu}%")
    print(f"Free RAM incl. buffers and cache   Mean {avg_ram:.1f} MiB | Min {min_ram} MiB")
    if rss_vals:
        print(f"Emulator RSS   Mean {avg_rss:.1f} MiB | Max {max_rss} MiB")
    else:
        print("Emulator Core RSS: No active emulation cycles logged during this run.")
    print("-" * 80)
    print(f"Samples with 16 to 20 MiB free   {warnings}")
    print(f"Samples with 15 MiB or less free   {low}")
    print("Confirm out-of-memory events separately in the kernel log.")

    # Generate Visual Graphs
    generate_ascii_graph(entries)
    if not generate_matplotlib_plot(entries, output_plot_path) and len(sys.argv) > 2:
        sys.exit("Requested graph could not be produced")


if __name__ == "__main__":
    main()
