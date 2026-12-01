"""Replay the real source artifact and reject meaningful corruptions."""

import argparse
import copy
import hashlib
import json
from pathlib import Path
import tempfile

from cut import Unsupported
from verify import verify
from frontier_experiment import verify as verify_frontier

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("source", type=Path)
p.add_argument("report", type=Path)
a = p.parse_args()
original = json.loads(a.report.read_text())
verify = verify_frontier if original["schema"] == 2 else verify
assert verify(a.source, a.report) == 6
patch = a.report.with_name("cpython.patch").read_bytes()
corruptions = ["patch-with-updated-digest", "source-digest", "removed-poll", "contract-digest"]
if original["schema"] == 2:
    corruptions.extend(["forged-cost", "duplicate-sites"])
with tempfile.TemporaryDirectory(prefix="qsbr-cut-check-") as temporary:
    out = Path(temporary)
    for corruption in corruptions:
        report = copy.deepcopy(original)
        changed = patch
        if corruption == "patch-with-updated-digest":
            changed = patch.replace(b"1023u", b"4095u", 1)
            report["patch_sha256"] = hashlib.sha256(changed).hexdigest()
        elif corruption == "source-digest":
            report["certificates"][0]["source_sha256"] = "0" * 64
        elif corruption == "removed-poll":
            report["certificates"][0]["selected_points"] = []
        elif corruption == "contract-digest":
            report["contracts_sha256"]["Include/internal/pycore_qsbr.h"] = "0" * 64
        elif corruption == "forged-cost":
            report["certificates"][0]["prefix_objective"][0] = 0
        else:
            report["certificates"][0]["selected_points"] *= 2
        (out / "cpython.patch").write_bytes(changed)
        (out / "certificates.json").write_text(json.dumps(report))
        try:
            verify(a.source, out / "certificates.json")
        except Unsupported as exc:
            print(f"Rejected {corruption}: {exc}")
        else:
            raise AssertionError("Accepted corrupted artifact: " + corruption)
print(f"Replayed six valid plans and rejected {len(corruptions)} corrupted artifacts")
