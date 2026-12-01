"""Paired fresh-process experiments. Store every raw sample, including failures."""

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import platform
import statistics
import subprocess


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("patched", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--trials", type=int, default=5)
    a = p.parse_args()
    if not 3 <= a.trials <= 10:
        p.error("Use 3..10 independent paired trials")
    executables = {"baseline": a.baseline.resolve(), "patched": a.patched.resolve()}
    script = Path(__file__).with_name("native_bench.py").resolve()
    report = {
        "protocol": {
            "memory": "Fixed 64 MiB total array payload, two workers, 8M-element scan; both workers must complete within scan",
            "performance": "Five measured scans after three warmups per fresh process, 256 and 1M elements",
            "order": "Baseline first on even trials; patched first on odd trials",
            "predeclared_maximum_large_scan_slowdown_percent": 10,
            "interpretation": "Local build and machine only; no enterprise or wall-time/RSS bound",
        },
        "machine": platform.platform(),
        "samples": [],
        "executables": {
            label: {"path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for label, path in executables.items()
        },
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        a.output.write_text(json.dumps(report, indent=2) + "\n")

    for trial in range(a.trials):
        for kind, operation in itertools.product(("list", "tuple"), ("contains", "index", "count")):
            for mode, size, rounds in [
                ("memory", 8_000_000, 1024),
                ("performance", 256, 5),
                ("performance", 1_000_000, 5),
            ]:
                for label in ("baseline", "patched") if trial % 2 == 0 else ("patched", "baseline"):
                    command = [
                        str(executables[label]),
                        str(script),
                        mode,
                        "--kind",
                        kind,
                        "--operation",
                        operation,
                        "--items",
                        str(size),
                        "--rounds",
                        str(rounds),
                    ]
                    process = subprocess.run(command, capture_output=True, text=True, timeout=60)
                    sample = {
                        "trial": trial,
                        "arm": label,
                        "returncode": process.returncode,
                        "stderr": process.stderr,
                    }
                    if process.returncode == 0:
                        sample.update(json.loads(process.stdout))
                    else:
                        sample["stdout"] = process.stdout
                    report["samples"].append(sample)
                    save()
                    if process.returncode:
                        raise RuntimeError("Experiment failed; raw failure retained")
        print(f"Completed paired trial {trial + 1}/{a.trials}", flush=True)
    summaries = []
    for kind, operation in itertools.product(("list", "tuple"), ("contains", "index", "count")):
        rows = [
            s
            for s in report["samples"]
            if s["config"]["kind"] == kind and s["config"]["operation"] == operation
        ]
        entry = {"kind": kind, "operation": operation}
        for arm in executables:
            memory = [
                s["result"] for s in rows if s["arm"] == arm and s["config"]["mode"] == "memory"
            ]
            entry[arm] = {
                "memory_peak_mib": statistics.median(s["peak_mib"] for s in memory),
                "memory_increment_mib": statistics.median(
                    s["incremental_peak_mib"] for s in memory
                ),
                "all_workers_completed_during_scan": all(
                    s["both_workers_finished_during_scan"] for s in memory
                ),
            }
            for size in (256, 1_000_000):
                entry[arm][f"median_seconds_{size}"] = statistics.median(
                    s["result"]["median_seconds"]
                    for s in rows
                    if s["arm"] == arm
                    and s["config"]["mode"] == "performance"
                    and s["config"]["items"] == size
                )
        slowdown = 100 * (
            entry["patched"]["median_seconds_1000000"] / entry["baseline"]["median_seconds_1000000"]
            - 1
        )
        entry["large_scan_slowdown_percent"] = slowdown
        entry["performance_gate_passed"] = slowdown <= 10
        summaries.append(entry)
    report["summary"] = summaries
    save()
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()
