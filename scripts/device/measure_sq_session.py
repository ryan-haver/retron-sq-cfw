"""Sample one running SQ core or the idle menu through an already paired PC."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sq_connect

CORES = ("mgba", "gpsp", "vbam", "gambatte", "fceumm", "snes9x2005", "sqcheck")
METRICS = ("cpu_khz", "gpu_hz", "available_kib", "frontend_kib",
           "shared_kib", "anonymous_kib", "cached_kib", "unreclaimable_slab_kib",
           "cma_free_kib", "swap_free_kib", "frontend_virtual_kib")


class Interrupted(ValueError):
    """Fixed local messages only. Never include raw SSH output in the log."""


def check(condition, reason):
    if not condition:
        raise Interrupted(reason)


def parse_status(data, core):
    check(len(data) <= 4096 and data.endswith(b"\n") and
          all(b == 10 or 32 <= b <= 126 for b in data), "Invalid status format.")
    fields = {}
    for line in data.decode("ascii").splitlines():
        name, _, value = line.partition(" ")
        if name == "flag":
            if value in ("sync.failed", "recovery.log", "stop.request"):
                raise Interrupted("Launcher flagged " + value + ".")
        elif name in ("build", "boot", "uptime", "frontend", "core", "userdata",
                      "exit", "clock", *METRICS):
            check(name not in fields, "Duplicate status field.")
            fields[name] = value

    check(fields.get("frontend") == "retroarch" and fields.get("exit") == "unknown"
          and fields.get("userdata") == "MOUNTED", "Frontend or save storage is inactive.")
    if core == "menu":
        check("core" not in fields, "A core was reported during the menu check.")
    else:
        check(fields.get("core") == core + "_libretro.so", "Expected core is not loaded.")
    check(re.fullmatch(r"SQ (standard|hardware|universal) [0-9]{2,3} "
                       r"RetroArch [0-9]+\.[0-9]+\.[0-9]+ USB Ethernet",
                       fields.get("build", "")), "Invalid build.")
    check(re.fullmatch(r"[1-9][0-9]{0,8}", fields.get("boot", "")), "Invalid boot.")
    uptime = re.fullmatch(r"([0-9]{1,10}\.[0-9]{2}) [0-9]{1,12}\.[0-9]{2}",
                          fields.get("uptime", ""))
    check(uptime, "Invalid uptime.")
    identity = {"build": fields["build"], "boot": int(fields["boot"])}
    if "clock" in fields:
        check(fields["clock"] in ("report", "build", "kernel", "unset"), "Invalid clock.")
        identity["clock"] = fields["clock"]
    sample = {"uptime_s": float(uptime[1])}
    for key in METRICS:
        if key in fields:
            check(re.fullmatch(r"[0-9]{1,10}", fields[key]), "Invalid " + key + ".")
            sample[key] = int(fields[key])
    return identity, sample


def parse_session_reports(data):
    """RESET restarts RetroArch without changing the kernel boot number."""
    try:
        phases = sq_connect.parse_report_index(data)
    except ValueError as error:
        raise Interrupted("Invalid report list.") from error
    check("START" in phases, "No START report for this boot.")
    check("FAULT" not in phases, "The SQ recorded a frontend fault.")
    # READY, LATE and CART may appear during a normal uninterrupted session.
    return {key: phases[key] for key in ("START", "RESET", "EXIT") if key in phases}


def session_reports():
    return parse_session_reports(sq_connect.request(sq_connect.HOME, "reports"))


def measure(core, seconds, interval, output, check_session=False):
    check(core in (*CORES, "menu") and 5 <= interval <= 60 and interval <= seconds <= 3600,
          "Use a known core or menu, 5–60 seconds between samples and at most one hour.")
    samples = []
    result = {"core": core, "requested_s": seconds, "interval_s": interval,
              "complete": False, "samples": samples}
    # Reserve the destination before contacting the SQ. Do not change pairing.
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        try:
            if check_session:
                result["session_reports"] = session_reports()
            start = time.monotonic()
            while True:
                began = time.monotonic()
                pc_elapsed = began - start
                stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                data = sq_connect.request(sq_connect.HOME, "status")
                latency = time.monotonic() - began
                check(latency < interval, "Status request exceeded the sample interval.")
                identity, row = parse_status(data, core)
                row.update(utc=stamp, pc_elapsed_s=round(pc_elapsed, 3),
                           request_s=round(latency, 3))
                if not samples:
                    result["device"] = identity
                check(identity == result["device"], "Boot, build or clock changed.")
                elapsed = 0.0
                if samples:
                    elapsed = round(row["uptime_s"] - samples[0]["uptime_s"], 2)
                    check(pc_elapsed - samples[-1]["pc_elapsed_s"] <= interval + 2,
                          "A sample was missed.")
                    check(row["uptime_s"] > samples[-1]["uptime_s"] and
                          abs(elapsed - pc_elapsed) <= 2 + max(latency, samples[0]["request_s"]),
                          "Device uptime and PC elapsed time disagree.")
                samples.append(row)
                result["observed_s"] = elapsed
                if elapsed >= seconds and pc_elapsed >= seconds:
                    if check_session:
                        check(session_reports() == result["session_reports"],
                              "START, RESET or EXIT report changed during measurement.")
                    result["complete"] = True
                    break
                check(pc_elapsed < seconds + interval + 2, "Duration could not be confirmed.")
                time.sleep(max(0, began + interval - time.monotonic()))
        except Interrupted as error:
            result["reason"] = str(error)
        except KeyboardInterrupt:
            result["reason"] = "Interrupted at the PC."
        except (OSError, ValueError, subprocess.SubprocessError):
            result["reason"] = "Status request failed. Check the connection and pairing."
        result["metrics"] = {}
        for key in METRICS:
            values = [row[key] for row in samples if key in row]
            if values:
                result["metrics"][key] = dict(count=len(values), minimum=min(values),
                                              median=median(values), maximum=max(values))
        json.dump(result, stream, indent=2)
        stream.write("\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", choices=(*CORES, "menu"), required=True,
                        help="Use menu only after visually confirming that content is closed.")
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--check-session", action="store_true",
                        help="compare report hashes before and after to detect a frontend restart")
    parser.add_argument("--output", type=Path, required=True, help="new local JSON file")
    args = parser.parse_args()
    result = measure(**vars(args))
    if not result["complete"]:
        sys.exit(result["reason"])
    print(f"{args.core} observed in {len(result['samples'])} samples over "
          f"{result['observed_s']:.2f} seconds of SQ uptime.")
    print(json.dumps(result["metrics"]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, Interrupted) as error:
        sys.exit(f"SQ measurement stopped. {error}")
