# Statement-boundary placement

The original adapter offered one candidate per loop, at body entry. This
version also considers line-isolated statements and compound tails inside
supported loops. It inserts no expression-level calls and does not rewrite
control flow. In particular, `tuple_contains` retains its original combined
condition; a matching comparison still visits its tail before exiting.

The lifetime and caller/API assumptions in [DESIGN.md](DESIGN.md) still apply.
This is a pinned CPython research tool, not a safe interface to arbitrary C.

## Run

Install this checkout with Python 3.12 or later:

```sh
python -m pip install .
qsbr-cut-frontier --help
```

Generation needs a configured Clang build of CPython revision
`d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0`. Keep its compiler output in
`build/build.log`. Target files are read from that Git commit; local contract
headers must match it, and the Makefile's absolute source/build directories
must match the supplied paths. Generation never patches the checkout or opens a PR.

```sh
qsbr-cut-frontier generate /path/to/cpython /path/to/cpython/build --output proposal
qsbr-cut-frontier verify /path/to/cpython proposal/certificates.json
python integration_check.py /path/to/cpython proposal/certificates.json
```

Generation checks original Clang expansion against the reviewed direct-call
contracts, then syntax-checks both entire rewritten translation units using
the build's real compiler flags and configured headers. It writes a unified
patch and schema-2 certificates. Replay reconstructs the model, placement
choice and exact patch from Git, without trusting recorded compiler claims.
It does not attest that compiler, test or benchmark commands were executed.

## Selection and limits

The search is exhaustive within these limits: 256 model nodes, 64 candidate
sites, at most two selected sites, 2,048 prefixes and 50,000 traversal steps.
Exceeding a limit fails closed. Each prefix stops at exit or its first repeated
node. Paths are unweighted and may be infeasible; they are not a frequency model.

The lexicographic objective minimizes:

1. Static reporting sites.
2. Worst, then total selected-site visits across terminating prefixes.
3. Worst, then total visits across all prefixes.

Equal scores use source offsets for deterministic tie-breaking. Every proposed
set must independently pass the lifetime fixed point and cycle-cut DAG check.
Replay enumerates the same bounded alternatives and rejects a different choice,
duplicate sites, a forged cost or a modified emitted patch.

Reused indices must resolve to automatic local scalar bindings, increment by
one, and have no body writes, shadows or enclosing-loop restart. Other plans
use one function-wide unsigned budget. A reused index reports at residue 1,023;
a private budget reports every 1,024 candidate visits. The emitted helper
reloads the thread's current QSBR record through an out-of-line getter.

## Evidence and prior art

The a2 checker audit also rejects ownership effects hidden outside the
modeled statement forms: nested releases, acquisitions inside call arguments,
multiple acquisitions in one declaration and discarded owned integer results.
The new negative cases failed before the checks were added. All 23 checker
tests now pass. This narrows the experimental adapter's accepted input; the six
pinned plans and generated C patch replay unchanged. The native results below
remain evidence for that identical C patch, not a new runtime experiment.

[Before/after audit and replay logs](results/checker-audit-2026-12-01/manifest.json)
record the correction. The caller/API contracts still require review, and the
adapter remains unsuitable for certifying arbitrary C.

The a3 audit additionally checks live tracked references used inside an
acquisition's arguments, before assigning its result. It rejects uninitialized
and consumed receivers and nested uses that were previously omitted from
the acquisition node. All 31 checker/qualification tests pass, and both sets
of six pinned plans replay unchanged. The [readiness review](RUNTIME_READINESS.md)
also records corrected benchmark qualification, stronger native tests and
the outstanding runtime design questions.

[Generated patch and certificates](results/frontier-generated/certificates.json)
are separate from both v0.1.0 and the closed upstream proposal.
[Native build and test evidence](results/frontier-native/manifest.json) describes
the generated candidate. Earlier build attempts are retained in subdirectories;
the first attempt's standard-library path failure was a harness setup error
fixed by building the `all` target, rather than only `python.exe`.

The final generated candidate passes 22 checker tests and six native behavior
tests on both baseline and candidate in each free-threaded build. Nine selected
CPython modules pass in optimized and debug builds: 465 tests run, respectively
13 and 12 skipped. The native epoch probe observes progress in 160/160 candidate
calls and 0/160 baseline calls in each build.

Five paired optimized trials with identical bounded worker work reduce extra
peak RSS from approximately 97 to 6.1 MiB. Both workers finish within every
scan in both arms. Separate long-scan median overhead ranges from +0.8% to
+4.3%; all six pass the predeclared 10% limit. Small-sequence medians range from
-0.9% to +6.4%, including interpreter loop overhead. These are local macOS arm64,
Apple Clang 21 measurements without PGO/LTO. The raw
[matrix](results/frontier-native/matrix.json) and
[short-path measurements](results/frontier-native/small-sequences.json) are
retained, rather than extrapolated to arbitrary Python workloads.

Safepoint placement itself is established prior art: LLVM's
[PlaceSafepoints implementation](https://llvm.org/docs/doxygen/PlaceSafepoints_8cpp_source.html)
already places polls at method entry and loop backedges and discusses their
effect on optimization. The QSBR retention problem and manual reporting
approach came from [CPython #162705](https://github.com/python/cpython/issues/162705).
This implementation does not establish a world-first algorithm, general native
memory safety, broad commercial demand or production readiness. Its practical
contribution is a restricted, executable proposal and replay pipeline with
explicit assumptions, measured candidates and preserved counterexamples.
