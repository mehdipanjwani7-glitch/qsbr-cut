"""Generate/replay bounded frontier proposals for the reviewed CPython revision.

Generation reads target files from Git, verifies local contract headers, checks
original compiler expansion and compiles the complete generated translation
units. Replay reconstructs the proposal independently of those compiler claims.
It never changes the source checkout or submits a pull request.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

from cut import Unsupported
from experiment import BASE, CONTRACTS, EXPANDED_CALLS, TARGETS, ast_calls, file_diff
from frontier import FrontierPlan


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_file(root, path):
    return subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=root)


def command_for(build, root, path):
    commands = [
        shlex.split(line)
        for line in (build / "build.log").read_text().splitlines()
        if line.endswith("../" + path)
    ]
    command = next((c for c in commands if "-c" in c), None)
    if command is None:
        raise Unsupported("No actual compile command in build.log for " + path)
    version = subprocess.check_output([command[0], "--version"], cwd=build).decode()
    if "clang" not in version.lower():
        raise Unsupported("Original expansion binding requires Clang")
    syntax = []
    skip = False
    for token in command:
        if skip:
            skip = False
        elif token == "-o":
            skip = True
        elif token not in {"-c", "../" + path}:
            syntax.append(token)
    syntax.extend(["-I", str(root / "Objects"), "-x", "c", "-", "-fsyntax-only"])
    return syntax, version


def compile_source(command, build, source):
    result = subprocess.run(command, cwd=build, input=source, capture_output=True)
    if result.returncode:
        raise Unsupported("Compiler rejected source:\n" + result.stderr.decode())
    return result


def expanded_calls(command, build, source, function):
    result = compile_source(
        command + ["-Xclang", "-ast-dump=json", "-Xclang", "-ast-dump-filter=" + function],
        build,
        source,
    )
    decoder, offset, definitions, calls = json.JSONDecoder(), 0, [], set()
    text = result.stdout.decode()
    while offset < len(text):
        while offset < len(text) and text[offset].isspace():
            offset += 1
        if offset == len(text):
            break
        node, offset = decoder.raw_decode(text, offset)
        if any(n.get("kind") == "CompoundStmt" for n in node.get("inner", [])):
            definitions.append(node)
            calls.update(ast_calls(node))
    if len(definitions) != 1 or calls - EXPANDED_CALLS:
        raise Unsupported("Unexpected compiler expansion: " + repr(calls - EXPANDED_CALLS))
    return sorted(calls)


def rewritten(original, edits):
    candidate = original
    for offset, insertion in sorted(edits, reverse=True):
        candidate = candidate[:offset] + insertion.encode() + candidate[offset:]
    headers = list(re.finditer(rb'^#include "(pycore_[^"]+)"[^\n]*\n', candidate, re.M))
    after = next((m.start() for m in headers if m.group(1) > b"pycore_pystate.h"), None)
    if after is None or any(m.group(1) in {b"pycore_pystate.h", b"pycore_qsbr.h"} for m in headers):
        raise Unsupported("Unexpected pinned internal header layout")
    added = (
        b'#include "pycore_pystate.h"      // _PyThreadState_GetCurrent(), _PyThreadStateImpl\n'
        b'#include "pycore_qsbr.h"         // _Py_qsbr_quiescent_state()\n'
    )
    return candidate[:after] + added + candidate[after:]


def generate(root, build, output):
    root, build, output = [Path(p).resolve() for p in (root, build, output)]
    settings = (build / "Makefile").read_text()
    for field, expected in (("abs_srcdir", root), ("abs_builddir", build)):
        found = re.search(r"^" + field + r"=\s*(.+)$", settings, re.M)
        if found is None or Path(found.group(1)).resolve() != expected:
            raise Unsupported("Build configuration does not match the supplied " + field)
    contracts = {}
    for path in CONTRACTS:
        raw = git_file(root, path)
        if raw != (root / path).read_bytes():
            raise Unsupported("Local contract differs from the reviewed revision: " + path)
        contracts[path] = sha(raw)
    certificates, compiled, patches = [], {}, []
    for path, functions in TARGETS.items():
        original = git_file(root, path)
        contracts[path] = sha(original)
        command, version = command_for(build, root, path)
        edits = []
        for function in functions:
            insertions, certificate = FrontierPlan(original, function).edits()
            certificate.update(
                {
                    "source_path": path,
                    "compiler_expanded_calls": expanded_calls(command, build, original, function),
                    "entry_binding": "Reviewed pinned sequence slot / clinic wrapper; immutable tuple or strong list acquisition",
                }
            )
            certificates.append(certificate)
            edits.extend(insertions)
        candidate = rewritten(original, edits)
        result = compile_source(command, build, candidate)
        compiled[path] = {
            "argv": command,
            "version": version,
            "stderr": result.stderr.decode(),
            "source_sha256": sha(candidate),
        }
        patches.append(file_diff(path, original, candidate))
    patch = "".join(patches).encode()
    report = {
        "schema": 2,
        "base_commit": BASE,
        "author": "Muhammad Mehdi",
        "ai_assistance": "Codex implementation and validation",
        "status": "Research candidate; not accepted upstream",
        "contracts_sha256": contracts,
        "certificates": certificates,
        "patch_sha256": sha(patch),
        "compiler_checks": compiled,
        "pyconfig_sha256": sha((build / "pyconfig.h").read_bytes()),
        "limitations": [
            "Source/API/caller contracts are trusted assumptions, not arbitrary C safety proofs",
            "Cost minimizes abstract prefix counts, not measured runtime overhead",
            "Reports do not bound opaque calls, other stalled threads, wall time or RSS",
            "Replay verifies artifact consistency, not whether compiler or benchmark commands ran",
            "No control-flow normalization: tuple_contains retains its original combined exit condition",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "cpython.patch").write_bytes(patch)
    (output / "certificates.json").write_text(json.dumps(report, indent=2) + "\n")
    verify(root, output / "certificates.json")
    return report


def verify(root, report_path):
    report_path = Path(report_path)
    report = json.loads(report_path.read_text())
    if report["schema"] != 2 or report["base_commit"] != BASE:
        raise Unsupported("Unknown frontier schema or reviewed revision")
    patch = report_path.with_name("cpython.patch").read_bytes()
    if sha(patch) != report["patch_sha256"]:
        raise Unsupported("Patch digest mismatch")
    originals = {}
    for path in [*CONTRACTS, *TARGETS]:
        originals[path] = git_file(root, path)
        if sha(originals[path]) != report["contracts_sha256"][path]:
            raise Unsupported("Contract digest mismatch")
    expected = {(p, f) for p, functions in TARGETS.items() for f in functions}
    actual = [(c["source_path"], c["function"]) for c in report["certificates"]]
    if set(actual) != expected or len(actual) != len(expected):
        raise Unsupported("Missing or duplicate source certificate")
    edits = {path: [] for path in TARGETS}
    for certificate in report["certificates"]:
        path = certificate["source_path"]
        insertions, replayed = FrontierPlan(originals[path], certificate["function"]).edits(
            certificate["poll_interval_candidate_visits"], certificate["selected_points"]
        )
        if any(certificate.get(key) != value for key, value in replayed.items()):
            raise Unsupported("Frontier certificate replay mismatch")
        edits[path].extend(insertions)
    reconstructed = "".join(
        file_diff(path, originals[path], rewritten(originals[path], edits[path]))
        for path in TARGETS
    ).encode()
    if reconstructed != patch:
        raise Unsupported("Patch does not match the replayed frontier insertions")
    return len(expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("generate")
    create.add_argument("source", type=Path)
    create.add_argument("build", type=Path)
    create.add_argument("--output", type=Path, required=True)
    replay = sub.add_parser("verify")
    replay.add_argument("source", type=Path)
    replay.add_argument("report", type=Path)
    args = parser.parse_args()
    if args.command == "generate":
        result = generate(args.source, args.build, args.output)
        print(f"Generated, compiled and replayed {len(result['certificates'])} frontier proposals")
    else:
        print(f"Replayed {verify(args.source, args.report)} frontier proposals")


if __name__ == "__main__":
    main()
