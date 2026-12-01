"""Generate the six-function CPython experiment from a pinned source revision.

This driver deliberately refuses other revisions. API and entry contracts are
reviewed assumptions, not conclusions inferred from function names.
"""

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import shlex
import subprocess

from cut import Unsupported
from source_plan import SourcePlan

BASE = "d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0"
TARGETS = {
    "Objects/listobject.c": ["list_contains", "list_index_impl", "list_count_impl"],
    "Objects/tupleobject.c": ["tuple_contains", "tuple_index_impl", "tuple_count_impl"],
}
CONTRACTS = [
    "Include/internal/pycore_qsbr.h",
    "Include/internal/pycore_tstate.h",
    "Include/internal/pycore_pystate.h",
    "Include/cpython/listobject.h",
    "Include/cpython/tupleobject.h",
    "Include/refcount.h",
    "Objects/clinic/listobject.c.h",
    "Objects/clinic/tupleobject.c.h",
]
EXPANDED_CALLS = {
    "list_get_item_ref",
    "PyObject_RichCompareBool",
    "Py_DECREF",
    "PyLong_FromSsize_t",
    "PyErr_SetString",
    "__builtin_expect",
    "PyType_HasFeature",
    "_Py_TYPE_impl",
    "__assert_rtn",
    "_Py_SIZE_impl",
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True).stdout


def rewrite(original, edits):
    rewritten = original
    for offset, insertion in sorted(edits, reverse=True):
        rewritten = rewritten[:offset] + insertion.encode() + rewritten[offset:]
    offset = rewritten.index(b'#include "pycore_py')
    return (
        rewritten[:offset]
        + b'#include "pycore_pystate.h"      // _PyThreadState_GET(), _PyThreadStateImpl\n'
        + b'#include "pycore_qsbr.h"         // _Py_qsbr_quiescent_state()\n'
        + rewritten[offset:]
    )


def file_diff(path, original, rewritten):
    return "".join(
        difflib.unified_diff(
            original.decode().splitlines(True),
            rewritten.decode().splitlines(True),
            fromfile="a/" + path,
            tofile="b/" + path,
        )
    )


def ast_calls(node):
    result = set()
    if node.get("kind") == "CallExpr":
        # The first AST child is the callee; other children are arguments.
        def references(n):
            decl = n.get("referencedDecl", {})
            if decl.get("kind") == "FunctionDecl":
                result.add(decl["name"])
            for child in n.get("inner", []):
                references(child)

        references(node["inner"][0])
    for child in node.get("inner", []):
        result.update(ast_calls(child))
    return result


def generate(root, build, output, interval=1024, apply=False):
    root, build, output = map(lambda p: Path(p).resolve(), (root, build, output))
    if run(["git", "rev-parse", "HEAD"], root).decode().strip() != BASE:
        raise Unsupported("Only the reviewed CPython revision is supported")
    output.mkdir(parents=True, exist_ok=True)
    certificates, contracts, changes, patch = [], {}, {}, []
    for path in CONTRACTS:
        raw = (root / path).read_bytes()
        if raw != run(["git", "show", f"{BASE}:{path}"], root):
            raise Unsupported("A reviewed API/entry contract changed: " + path)
        contracts[path] = sha(raw)
    contracts["build/pyconfig.h"] = sha((build / "pyconfig.h").read_bytes())
    log = (build / "build.log").read_text()
    for path, functions in TARGETS.items():
        original = run(["git", "show", f"{BASE}:{path}"], root)
        if (root / path).read_bytes() != original:
            raise Unsupported("Source must match the pinned unmodified preimage: " + path)
        # Include the whole file hash, covering helper definitions and slot and
        # method tables, in addition to the individual function body hashes.
        contracts[path] = sha(original)
        commands = [shlex.split(line) for line in log.splitlines() if line.endswith("../" + path)]
        command = next((c for c in commands if "-c" in c), None)
        if command is None:
            raise Unsupported("Cannot find the actual compile command in build.log")
        compiler_version = run([command[0], "--version"], build).decode()
        if "clang" not in compiler_version.lower():
            raise Unsupported(
                "Compiler AST binding requires a Clang build; configure with CC=clang"
            )
        syntax = []
        skip = False
        for token in command:
            if skip:
                skip = False
            elif token == "-o":
                skip = True
            elif token != "-c":
                syntax.append(token)
        edits = []
        for function in functions:
            plan = SourcePlan(original, function)
            insertions, certificate = plan.edits(interval)
            edits.extend(insertions)
            ast_command = syntax + [
                "-fsyntax-only",
                "-Xclang",
                "-ast-dump=json",
                "-Xclang",
                "-ast-dump-filter=" + function,
            ]
            raw_ast = run(ast_command, build)
            # Clinic declarations can precede a definition as separate JSONs.
            decoder, offset, definitions = json.JSONDecoder(), 0, []
            text = raw_ast.decode()
            calls = set()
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
            certificate["compiler"] = {
                "argv": ast_command,
                "direct_calls": sorted(calls),
                "version": compiler_version,
            }
            certificate["entry_binding"] = (
                "Immutable tuple receiver from tuple sequence slot/clinic wrapper"
                if function.startswith("tuple_")
                else "List receiver from list sequence slot/clinic wrapper; element acquisition returns a strong reference"
            )
            certificate["source_path"] = path
            certificates.append(certificate)
        rewritten = rewrite(original, edits)
        changes[path] = rewritten
        patch.append(file_diff(path, original, rewritten))
    patch_text = "".join(patch)
    report = {
        "schema": 1,
        "base_commit": BASE,
        "author": "Muhammad Mehdi",
        "status": "experimental; not an upstream accepted fix",
        "contracts_sha256": contracts,
        "certificates": certificates,
        "patch_sha256": sha(patch_text.encode()),
        "limitations": [
            "Pinned six-function adapter, not arbitrary C verification",
            "Entry and API contracts require manual review",
            "No bound on opaque calls, scheduling, other stalled threads or RSS",
        ],
    }
    (output / "cpython.patch").write_text(patch_text)
    (output / "certificates.json").write_text(json.dumps(report, indent=2) + "\n")
    if apply:
        # All preimages and certificates were checked before any mutation.
        for path, raw in changes.items():
            (root / path).write_bytes(raw)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("build", type=Path)
    p.add_argument("--output", type=Path, default=Path("results/generated"))
    p.add_argument("--interval", type=int, default=1024)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    report = generate(a.source, a.build, a.output, a.interval, a.apply)
    print(
        json.dumps(
            {"functions": len(report["certificates"]), "patch_sha256": report["patch_sha256"]}
        )
    )
