"""Observe epoch changes entirely inside C, avoiding timing/RSS assertions."""

import argparse
import json
import sys

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("module_dir")
p.add_argument("--expect-progress", action="store_true")
a = p.parse_args()
sys.path.insert(0, a.module_dir)
from _qsbr_probe import probe  # noqa: E402

samples = []
for repetition in range(20):
    for kind in (list, tuple):
        for operation in range(3):
            data = kind([1] * 4096 + [False])
            goal, observed, result = probe(data, operation)
            assert result == (True, 4096, 1)[operation], (operation, result)
            samples.append(
                {
                    "repetition": repetition,
                    "kind": kind.__name__,
                    "operation": ("contains", "index", "count")[operation],
                    "goal": goal,
                    "observed": observed,
                    "advanced": observed >= goal,
                }
            )
        data = kind([False] * 4097)
        goal, observed, result = probe(data, 2)
        assert result == 4097
        samples.append(
            {
                "repetition": repetition,
                "kind": kind.__name__,
                "operation": "count-identity",
                "goal": goal,
                "observed": observed,
                "advanced": observed >= goal,
            }
        )
report = {
    "expected_progress": a.expect_progress,
    "python": sys.version,
    "gil_enabled": sys._is_gil_enabled(),
    "samples": samples,
}
print(json.dumps(report))
assert not report["gil_enabled"]
assert all(s["advanced"] == a.expect_progress for s in samples)
