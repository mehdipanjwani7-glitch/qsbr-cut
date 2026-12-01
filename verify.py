"""Replay local lifetime/progress checks from the pinned source and a report.

This checks model/source/patch consistency. API and entry contracts still
require review. It does not establish that a claimed compiler was executed.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from cut import Unsupported, check_lifetimes, digest, verify_progress
from experiment import BASE, CONTRACTS, TARGETS, file_diff, rewrite
from source_plan import SourcePlan


def verify(root, report_path):
    report = json.loads(report_path.read_text())
    if report["base_commit"] != BASE:
        raise Unsupported("Unknown source revision")
    patch = report_path.with_name("cpython.patch").read_bytes()
    if hashlib.sha256(patch).hexdigest() != report["patch_sha256"]:
        raise Unsupported("Patch digest mismatch")
    expected = {(path, function) for path, functions in TARGETS.items() for function in functions}
    actual = [(c["source_path"], c["function"]) for c in report["certificates"]]
    if set(actual) != expected or len(actual) != len(expected):
        raise Unsupported("Missing or duplicate source certificate")
    originals = {}
    for path in [*CONTRACTS, *TARGETS]:
        raw = subprocess.run(
            ["git", "show", f"{BASE}:{path}"], cwd=root, capture_output=True, check=True
        ).stdout
        if hashlib.sha256(raw).hexdigest() != report["contracts_sha256"][path]:
            raise Unsupported("Contract digest mismatch")
        originals[path] = raw
    insertions = {path: [] for path in TARGETS}
    for certificate in report["certificates"]:
        path = certificate["source_path"]
        raw = originals[path]
        if hashlib.sha256(raw).hexdigest() != certificate["source_sha256"]:
            raise Unsupported("Source digest mismatch")
        plan = SourcePlan(raw, certificate["function"])
        if digest(plan.nodes) != certificate["graph_sha256"]:
            raise Unsupported("Source graph mismatch")
        if (
            len(check_lifetimes(plan.nodes, plan.entry, plan.slots))
            != certificate["lifetime_states"]
        ):
            raise Unsupported("Lifetime replay mismatch")
        progress = verify_progress(plan.nodes, plan.entry, set(certificate["selected_points"]))
        if progress != certificate["progress"]:
            raise Unsupported("Progress replay mismatch")
        # For these pinned single-loop functions, removing the sole poll must
        # leave a cycle. This checks minimality without the SMT optimizer.
        if len(certificate["selected_points"]) != 1:
            raise Unsupported("Unexpected pinned plan")
        try:
            verify_progress(plan.nodes, plan.entry, set())
        except Unsupported:
            pass
        else:
            raise Unsupported("Unnecessary selected point")
        edits, replayed = plan.edits(
            certificate["poll_interval_candidate_visits"],
            selected_points=certificate["selected_points"],
        )
        for key, value in replayed.items():
            if value != certificate[key]:
                raise Unsupported("Source certificate replay mismatch: " + key)
        insertions[path].extend(edits)
    expected_patch = "".join(
        file_diff(path, originals[path], rewrite(originals[path], insertions[path]))
        for path in TARGETS
    ).encode()
    if patch != expected_patch:
        raise Unsupported("Patch does not match the checked source insertions")
    return len(expected)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("report", type=Path)
    a = p.parse_args()
    print(f"Replayed {verify(a.source, a.report)} source lifetime/progress checks")
