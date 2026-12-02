"""Paired fresh-process experiments. Store every raw sample, including failures."""

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import statistics
import subprocess


WORKLOADS = (("memory", 8_000_000, 1024), ("performance", 256, 5), ("performance", 1_000_000, 5))
OPERATIONS = ("contains", "index", "count")


def selected_operations(report):
    operations = report["protocol"].get("operations", list(OPERATIONS))
    if type(operations) is not list or tuple(operations) not in (OPERATIONS, ("contains",)):
        raise ValueError("Unsupported experiment operation scope")
    return tuple(operations)


def qualify(report):
    """Require a complete, comparable experiment before interpreting medians.

    These are this experiment's gates, not CPython acceptance criteria.
    Qualification does not establish native memory safety.
    """
    trials = report["protocol"]["trials"]
    if type(trials) is not int or not 3 <= trials <= 10:
        raise ValueError("Invalid trial count")
    identities = [report["executables"][arm]["sha256"] for arm in ("baseline", "patched")]
    if len(set(identities)) != 2 or any(len(s) != 64 for s in identities):
        raise ValueError("Two distinct binary identities are required")

    def number(value, *, positive=False):
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < 0
            or positive
            and value == 0
        ):
            raise ValueError("Invalid numeric measurement")
        return value

    expected = set(
        itertools.product(
            range(trials),
            ("baseline", "patched"),
            ("list", "tuple"),
            selected_operations(report),
            WORKLOADS,
        )
    )
    seen, build = set(), None
    for sample in report["samples"]:
        if sample["returncode"] != 0 or sample.get("timed_out"):
            raise ValueError("A subprocess failed or timed out")
        settings = sample["build"]
        if set(settings) != {
            "Py_GIL_DISABLED",
            "Py_DEBUG",
            "CONFIG_ARGS",
            "CC",
            "CFLAGS",
            "LDFLAGS",
        }:
            raise ValueError("Incomplete build configuration")
        if any(type(settings[k]) is not str for k in ("CONFIG_ARGS", "CC", "CFLAGS", "LDFLAGS")):
            raise ValueError("Invalid build configuration")
        if sample["gil_enabled"] is not False or sample["build"]["Py_GIL_DISABLED"] != 1:
            raise ValueError("Both binaries must run with the GIL disabled")
        if build is None:
            build = sample["build"]
        elif sample["build"] != build:
            raise ValueError("Build configurations differ")
        c, result = sample["config"], sample["result"]
        key = (
            sample["trial"],
            sample["arm"],
            c["kind"],
            c["operation"],
            (c["mode"], c["items"], c["rounds"]),
        )
        if key not in expected or key in seen or c["batch"] != 4096:
            raise ValueError("Unexpected, duplicate or unequal-work observation")
        seen.add(key)
        if c["mode"] == "memory":
            before = number(result["before_peak_mib"])
            peak = number(result["peak_mib"])
            increment = number(result["incremental_peak_mib"])
            if not math.isclose(peak - before, increment, abs_tol=1e-6):
                raise ValueError("Inconsistent peak memory measurement")
            began, finished = result["scan_began_ns"], result["scan_finished_ns"]
            duration = number(result["scan_seconds"], positive=True)
            if not (
                number(began) < number(finished)
                and math.isclose((finished - began) / 1e9, duration)
            ):
                raise ValueError("Invalid scan interval")
            if (
                result["retired_array_payload_mib"] != 64
                or result["both_workers_finished_during_scan"] is not True
                or len(result["workers"]) != 2
            ):
                raise ValueError("Incomplete retirement work or scan overlap")
            for worker in result["workers"]:
                if (
                    worker["rounds"] != 1024
                    or worker["elements"] != 4194304
                    or not began
                    <= number(worker["began_ns"])
                    <= number(worker["finished_ns"])
                    < finished
                ):
                    raise ValueError("Unequal work or worker outside scan interval")
        else:
            times = result["seconds"]
            if len(times) != 5:
                raise ValueError("Incomplete timing samples")
            for value in times:
                number(value, positive=True)
            if not math.isclose(
                statistics.median(times), number(result["median_seconds"], positive=True)
            ):
                raise ValueError("Incorrect timing median")
    if seen != expected:
        raise ValueError("Incomplete experiment matrix")
    summaries = summarize(report)
    for row in summaries:
        if not row["performance_gate_passed"]:
            raise ValueError("Long-scan slowdown exceeds the 10% experiment gate")
        if not row["memory_gate_passed"]:
            raise ValueError("Incremental memory reduction misses the 50% experiment gate")
    return summaries


def summarize(report):
    summaries = []
    for kind, operation in itertools.product(("list", "tuple"), selected_operations(report)):
        rows = [
            s
            for s in report["samples"]
            if s["config"]["kind"] == kind and s["config"]["operation"] == operation
        ]
        entry = {"kind": kind, "operation": operation}
        for arm in ("baseline", "patched"):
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
        baseline = entry["baseline"]["memory_increment_mib"]
        entry["memory_gate_passed"] = (
            baseline > 0 and entry["patched"]["memory_increment_mib"] <= baseline * 0.5
        )
        summaries.append(entry)
    return summaries


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("patched", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--trials", type=int, default=5)
    p.add_argument(
        "--membership-only",
        action="store_true",
        help="Qualify only list/tuple membership, recording the narrower scope",
    )
    a = p.parse_args()
    if not 3 <= a.trials <= 10:
        p.error("Use 3..10 independent paired trials")
    executables = {"baseline": a.baseline.resolve(), "patched": a.patched.resolve()}
    script = Path(__file__).with_name("native_bench.py").resolve()
    report = {
        "qualification": {"status": "running"},
        "protocol": {
            "trials": a.trials,
            "operations": ["contains"] if a.membership_only else list(OPERATIONS),
            "memory": "Fixed 64 MiB total array payload, two workers, 8M-element scan; both workers must complete within scan",
            "performance": "Five measured scans after three warmups per fresh process, 256 and 1M elements",
            "order": "Baseline first on even trials; patched first on odd trials",
            "predeclared_maximum_large_scan_slowdown_percent": 10,
            "predeclared_minimum_incremental_memory_reduction_percent": 50,
            "gate_scope": "Local experiment criteria, not upstream acceptance criteria",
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
        for kind, operation in itertools.product(("list", "tuple"), selected_operations(report)):
            for mode, size, rounds in WORKLOADS:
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
                    try:
                        process = subprocess.run(
                            command, capture_output=True, text=True, timeout=60
                        )
                    except subprocess.TimeoutExpired as exc:
                        report["samples"].append(
                            {
                                "trial": trial,
                                "arm": label,
                                "returncode": None,
                                "timed_out": True,
                                "stdout": str(exc.stdout or ""),
                                "stderr": str(exc.stderr or ""),
                            }
                        )
                        report["qualification"] = {
                            "status": "failed",
                            "reason": "Subprocess timeout",
                        }
                        save()
                        raise
                    sample = {
                        "trial": trial,
                        "arm": label,
                        "returncode": process.returncode,
                        "stderr": process.stderr,
                    }
                    if process.returncode == 0:
                        try:
                            payload = json.loads(process.stdout)
                            if not isinstance(payload, dict):
                                raise ValueError("Native benchmark output must be a JSON object")
                            sample.update(payload)
                        except (ValueError, TypeError) as exc:
                            sample["stdout"] = process.stdout
                            report["samples"].append(sample)
                            report["qualification"] = {"status": "failed", "reason": str(exc)}
                            save()
                            raise
                    else:
                        sample["stdout"] = process.stdout
                    report["samples"].append(sample)
                    save()
                    if process.returncode:
                        report["qualification"] = {
                            "status": "failed",
                            "reason": "Subprocess failure",
                        }
                        save()
                        raise RuntimeError("Experiment failed; raw failure retained")
        print(f"Completed paired trial {trial + 1}/{a.trials}", flush=True)
    try:
        report["summary"] = qualify(report)
    except (KeyError, TypeError, ValueError) as exc:
        report["qualification"] = {"status": "failed", "reason": str(exc)}
        save()
        raise
    report["qualification"] = {"status": "passed"}
    save()
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
