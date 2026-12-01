"""Bounded fresh-process memory and scan experiments; no external packages."""

import argparse
import gc
import json
import resource
import statistics
import sys
import threading
import time


def rss():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        2**20 if sys.platform == "darwin" else 1024
    )


def scan(data, operation):
    if operation == "contains":
        result = -1 in data
        assert result is False
    elif operation == "count":
        result = data.count(-1)
        assert result == 0
    else:
        try:
            data.index(-1)
        except ValueError:
            pass
        else:
            raise AssertionError("Missing ValueError")


def memory(a):
    assert not sys._is_gil_enabled(), "Requires the free-threaded build"
    # Immortal integers avoid allocating millions of separate object bodies.
    data = [1] * a.items if a.kind == "list" else (1,) * a.items
    outputs = [[], []]  # Foreign-owned list arrays are retired through QSBR.
    block = [None] * a.batch
    start, done = threading.Event(), threading.Event()
    observations, failures = [], []

    def worker(out):
        try:
            start.wait()
            began = time.perf_counter_ns()
            for _ in range(a.rounds):
                out.extend(block)
                out.clear()
            finished = time.perf_counter_ns()
            observations.append(
                {
                    "began_ns": began,
                    "finished_ns": finished,
                    "rounds": a.rounds,
                    "elements": a.batch * a.rounds,
                }
            )
            # Detach after exactly the same work in both arms. Do not keep
            # retiring until the blocker ends: that confounds workload volume.
            done.wait()
        except BaseException as exc:
            failures.append(repr(exc))

    workers = [threading.Thread(target=worker, args=(out,)) for out in outputs]
    for t in workers:
        t.start()
    gc.collect()
    before = rss()
    began = time.perf_counter_ns()
    start.set()
    scan(data, a.operation)
    finished = time.perf_counter_ns()
    done.set()
    for t in workers:
        t.join()
    assert not failures, failures
    assert len(observations) == 2
    return {
        "before_peak_mib": before,
        "peak_mib": rss(),
        "incremental_peak_mib": rss() - before,
        "scan_seconds": (finished - began) / 1e9,
        "scan_began_ns": began,
        "scan_finished_ns": finished,
        "retired_array_payload_mib": 2 * a.batch * a.rounds * 8 / 2**20,
        "both_workers_finished_during_scan": all(o["finished_ns"] < finished for o in observations),
        "workers": observations,
    }


def performance(a):
    data = ([1] * a.items) if a.kind == "list" else (1,) * a.items
    for _ in range(3):
        scan(data, a.operation)
    samples = []
    for _ in range(a.rounds):
        start = time.perf_counter_ns()
        scan(data, a.operation)
        samples.append((time.perf_counter_ns() - start) / 1e9)
    return {"seconds": samples, "median_seconds": statistics.median(samples)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["memory", "performance"])
    p.add_argument("--kind", choices=["list", "tuple"], default="list")
    p.add_argument("--operation", choices=["contains", "index", "count"], default="contains")
    p.add_argument("--items", type=int, default=8_000_000)
    p.add_argument("--batch", type=int, default=4096)
    p.add_argument("--rounds", type=int, default=1024)
    a = p.parse_args()
    if not (1 <= a.items <= 12_000_000 and 1 <= a.batch <= 8192 and 1 <= a.rounds <= 2048):
        p.error("Experiment resource cap exceeded")
    if a.mode == "memory" and 2 * a.batch * a.rounds * 8 > 128 * 2**20:
        p.error("Retirement budget exceeds 128 MiB")
    result = (memory if a.mode == "memory" else performance)(a)
    # Query after measuring: configuration imports must not inflate measured RSS.
    import sysconfig

    print(
        json.dumps(
            {
                "config": vars(a),
                "python": sys.version,
                "gil_enabled": sys._is_gil_enabled(),
                "build": {
                    key: sysconfig.get_config_var(key)
                    for key in (
                        "Py_GIL_DISABLED",
                        "Py_DEBUG",
                        "CONFIG_ARGS",
                        "CC",
                        "CFLAGS",
                        "LDFLAGS",
                    )
                },
                "result": result,
            }
        )
    )
