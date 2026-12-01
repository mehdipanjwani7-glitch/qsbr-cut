"""Paired common-case timings, including interpreter-loop overhead."""

import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import timeit


def child():
    rows = []
    for kind in (list, tuple):
        for size in (0, 1, 4):
            data = kind([1] * (size - 1) + [0]) if size else kind()
            expressions = {"contains": "0 in data", "count": "data.count(0)"}
            if size:
                expressions["index"] = "data.index(0)"
            for operation, expression in expressions.items():
                samples = timeit.repeat(
                    expression, globals={"data": data}, number=300_000, repeat=7
                )
                rows.append(
                    {
                        "kind": kind.__name__,
                        "size": size,
                        "operation": operation,
                        "seconds_per_300000": samples,
                    }
                )
    print(json.dumps({"python": sys.version, "gil_enabled": sys._is_gil_enabled(), "rows": rows}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("patched", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    binaries = {"baseline": a.baseline.resolve(), "patched": a.patched.resolve()}
    report = {
        "protocol": "Three fresh-process paired trials; alternating arm order; "
        "seven repeats of 300000 operations each; includes Python loop overhead",
        "executables": {
            arm: {"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for arm, path in binaries.items()
        },
        "samples": [],
    }
    for trial in range(3):
        for arm in ("baseline", "patched") if trial % 2 == 0 else ("patched", "baseline"):
            result = json.loads(
                subprocess.check_output(
                    [str(binaries[arm]), str(Path(__file__).resolve()), "--child"],
                    text=True,
                    timeout=60,
                )
            )
            assert result["gil_enabled"] is False
            report["samples"].append({"trial": trial, "arm": arm, **result})
            a.output.parent.mkdir(parents=True, exist_ok=True)
            a.output.write_text(json.dumps(report, indent=2) + "\n")
    report["summary"] = []
    for row in report["samples"][0]["rows"]:
        case = {k: row[k] for k in ("kind", "size", "operation")}
        for arm in binaries:
            values = [
                statistics.median(r["seconds_per_300000"]) * 1e9 / 300_000
                for sample in report["samples"]
                if sample["arm"] == arm
                for r in sample["rows"]
                if all(r[k] == case[k] for k in ("kind", "size", "operation"))
            ]
            case[arm + "_nanoseconds"] = statistics.median(values)
        case["change_percent"] = 100 * (
            case["patched_nanoseconds"] / case["baseline_nanoseconds"] - 1
        )
        report["summary"].append(case)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    child() if "--child" in sys.argv else main()
