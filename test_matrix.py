"""Reject experiments whose measurements cannot support their claimed comparison."""

import copy
import contextlib
import io
import json
from pathlib import Path
import tempfile
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_matrix


class MatrixQualificationTests(unittest.TestCase):
    def test_runner_preserves_timeout_and_malformed_output(self):
        for failure in (
            subprocess.TimeoutExpired("native_bench.py", 60, output="partial"),
            SimpleNamespace(returncode=0, stdout="not-json", stderr="diagnostic"),
            SimpleNamespace(returncode=0, stdout="[]", stderr="diagnostic"),
        ):
            with self.subTest(failure=type(failure).__name__), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                for arm in ("baseline", "patched"):
                    (root / arm).write_text(arm)
                output = root / "matrix.json"
                argv = [
                    "run_matrix.py",
                    str(root / "baseline"),
                    str(root / "patched"),
                    "--output",
                    str(output),
                    "--trials",
                    "3",
                ]
                options = (
                    {"side_effect": failure}
                    if isinstance(failure, BaseException)
                    else {"return_value": failure}
                )
                with (
                    patch("sys.argv", argv),
                    patch("run_matrix.subprocess.run", **options),
                    patch("run_matrix.platform.platform", return_value="test-platform"),
                    self.assertRaises((subprocess.TimeoutExpired, ValueError)),
                ):
                    run_matrix.main()
                saved = json.loads(output.read_text())
                self.assertEqual(saved["qualification"]["status"], "failed")
                self.assertEqual(len(saved["samples"]), 1)
                self.assertEqual(
                    saved["samples"][0]["stdout"],
                    "partial" if isinstance(failure, BaseException) else failure.stdout,
                )

    def report(self):
        report = {
            "protocol": {"trials": 3},
            "executables": {
                "baseline": {"sha256": "a" * 64},
                "patched": {"sha256": "b" * 64},
            },
            "samples": [],
        }
        for trial in range(3):
            for kind in ("list", "tuple"):
                for operation in ("contains", "index", "count"):
                    for mode, size, rounds in (
                        ("memory", 8000000, 1024),
                        ("performance", 256, 5),
                        ("performance", 1000000, 5),
                    ):
                        for arm in ("baseline", "patched"):
                            report["samples"].append(
                                {
                                    "trial": trial,
                                    "arm": arm,
                                    "returncode": 0,
                                    "gil_enabled": False,
                                    "build": {
                                        "Py_GIL_DISABLED": 1,
                                        "Py_DEBUG": 0,
                                        "CONFIG_ARGS": "--disable-gil",
                                        "CC": "clang",
                                        "CFLAGS": "-O3",
                                        "LDFLAGS": "",
                                    },
                                    "config": {
                                        "kind": kind,
                                        "operation": operation,
                                        "mode": mode,
                                        "items": size,
                                        "rounds": rounds,
                                        "batch": 4096,
                                    },
                                    "result": {
                                        "before_peak_mib": 80.0,
                                        "peak_mib": 180.0 if arm == "baseline" else 90.0,
                                        "incremental_peak_mib": 100.0
                                        if arm == "baseline"
                                        else 10.0,
                                        "scan_seconds": 0.001,
                                        "scan_began_ns": 100,
                                        "scan_finished_ns": 1000100,
                                        "retired_array_payload_mib": 64.0,
                                        "both_workers_finished_during_scan": True,
                                        "workers": [
                                            {
                                                "began_ns": 200,
                                                "finished_ns": 500,
                                                "rounds": 1024,
                                                "elements": 4194304,
                                            }
                                            for _ in range(2)
                                        ],
                                    }
                                    if mode == "memory"
                                    else {
                                        "seconds": [0.01] * 5,
                                        "median_seconds": 0.01,
                                    },
                                }
                            )
        return report

    def test_runner_does_not_succeed_with_incomplete_overlap(self):
        samples = self.report()["samples"]
        samples[0]["result"]["both_workers_finished_during_scan"] = False

        # main alternates arm ordering by trial. Select by the actual command.
        def run(command, **kwargs):
            arm = Path(command[0]).name
            config = dict(zip(command[3::2], command[4::2]))
            sample = next(
                s
                for s in samples
                if s["arm"] == arm
                and s["config"]["mode"] == command[2]
                and s["config"]["kind"] == config["--kind"]
                and s["config"]["operation"] == config["--operation"]
                and s["config"]["items"] == int(config["--items"])
            )
            payload = {k: sample[k] for k in ("config", "result", "build", "gil_enabled")}
            return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps(payload))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for arm in ("baseline", "patched"):
                (root / arm).write_text(arm)
            output = root / "matrix.json"
            argv = [
                "run_matrix.py",
                str(root / "baseline"),
                str(root / "patched"),
                "--output",
                str(output),
                "--trials",
                "3",
            ]
            with (
                patch("sys.argv", argv),
                patch("run_matrix.subprocess.run", side_effect=run),
                patch("run_matrix.platform.platform", return_value="test-platform"),
                contextlib.redirect_stdout(io.StringIO()),
                self.assertRaises(ValueError),
            ):
                run_matrix.main()
            saved = json.loads(output.read_text())
            self.assertEqual(len(saved["samples"]), 108)
            self.assertEqual(saved["qualification"]["status"], "failed")

    def test_membership_only_scope_is_explicit_and_complete(self):
        report = self.report()
        report["samples"] = [s for s in report["samples"] if s["config"]["operation"] == "contains"]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            run_matrix.qualify(report)
        report["protocol"]["operations"] = ["contains"]
        summary = run_matrix.qualify(report)
        self.assertEqual({r["operation"] for r in summary}, {"contains"})
        self.assertEqual(len(summary), 2)
        report["samples"].pop()
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            run_matrix.qualify(report)

    def test_operation_scope_cannot_silently_drop_arbitrary_paths(self):
        for scope in ([], ["count"], ["contains", "contains"], {"contains": True}, "contains"):
            with self.subTest(scope=scope), self.assertRaisesRegex(ValueError, "scope"):
                report = self.report()
                report["protocol"]["operations"] = scope
                run_matrix.qualify(report)

    def test_complete_controlled_matrix_passes(self):
        summary = run_matrix.qualify(self.report())
        self.assertEqual(len(summary), 6)
        self.assertTrue(all(s["performance_gate_passed"] for s in summary))
        self.assertTrue(all(s["memory_gate_passed"] for s in summary))

    def test_invalid_evidence_is_rejected(self):
        pristine = self.report()
        for name, mutate in {
            "missing observation": lambda r: r["samples"].pop(),
            "duplicate observation": lambda r: r["samples"].append(copy.deepcopy(r["samples"][0])),
            "failed subprocess": lambda r: r["samples"][0].update(returncode=1),
            "GIL enabled": lambda r: r["samples"][0].update(gil_enabled=True),
            "different builds": lambda r: r["samples"][0]["build"].update(Py_DEBUG=1),
            "identical binaries": lambda r: r["executables"].update(
                patched=r["executables"]["baseline"]
            ),
            "incomplete overlap": lambda r: r["samples"][0]["result"].update(
                both_workers_finished_during_scan=False
            ),
            "worker ends after scan": lambda r: r["samples"][0]["result"]["workers"][0].update(
                finished_ns=2000000
            ),
            "unequal work": lambda r: r["samples"][0]["result"]["workers"][0].update(rounds=1),
            "forged overlap flag": lambda r: r["samples"][0]["result"]["workers"][0].update(
                began_ns=1
            ),
            "nonfinite RSS": lambda r: r["samples"][0]["result"].update(
                incremental_peak_mib=float("nan")
            ),
            "empty timing": lambda r: r["samples"][2]["result"].update(seconds=[]),
            "incorrect median": lambda r: r["samples"][2]["result"].update(median_seconds=0.02),
        }.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                report = copy.deepcopy(pristine)
                mutate(report)
                run_matrix.qualify(report)

    def test_excessive_slowdown_fails(self):
        report = self.report()
        for sample in report["samples"]:
            if sample["arm"] == "patched" and sample["config"]["mode"] == "performance":
                sample["result"] = {"seconds": [0.02] * 5, "median_seconds": 0.02}
        with self.assertRaisesRegex(ValueError, "slowdown"):
            run_matrix.qualify(report)

    def test_missing_build_settings_cannot_hide_a_configuration_mismatch(self):
        report = self.report()
        for sample in report["samples"]:
            del sample["build"]["CFLAGS"]
        with self.assertRaisesRegex(ValueError, "build"):
            run_matrix.qualify(report)

    def test_no_memory_improvement_fails(self):
        report = self.report()
        for sample in report["samples"]:
            if sample["arm"] == "patched" and sample["config"]["mode"] == "memory":
                sample["result"].update(peak_mib=180.0, incremental_peak_mib=100.0)
        with self.assertRaisesRegex(ValueError, "memory"):
            run_matrix.qualify(report)


if __name__ == "__main__":
    unittest.main()
