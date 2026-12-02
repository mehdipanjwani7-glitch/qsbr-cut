# Local opt-in QSBR prototype — 2 December 2026

This is a new, local experiment following Muhammad Mehdi's preference for
explicit internal opt-in. It supersedes the earlier **implementation scope**
of unconditional reports in six scans; it does not replace the earlier audit
as a historical record. No upstream message or PR has been sent, and neither
repository has been pushed. The original CPython PR remains closed.

## What is implemented

Only tier-one interpreter membership (`value in sequence`, also `not in`)
opts in. `_PySequence_ContainsWithQSBR()` selects the reporting implementation
only for exact lists or tuples. Other objects, including subclasses with a
custom `__contains__`, retain ordinary dispatch. Tier-two execution and
optimizer constant evaluation also retain the public membership path.

The shared list/tuple implementations take an internal reporting argument.
Their ordinary `sq_contains` wrappers pass zero; the explicit internal
wrappers pass one. There is no thread-global flag whose permission could leak
into a nested C call. In free-threaded builds, an opted-in continuing scan
reports every 1,024 iterations, after the list's temporary reference is
released. Tuple reports occur only when comparison returned zero. A match or
error at the interval boundary does not gain a report. The thread state is
reloaded after comparison callbacks.

The public `PySequence_Contains` and `PySequence_In` bodies, and all four
list/tuple index/count implementation bodies, are byte-identical to the base.
The type slots retain their ordinary wrappers. Native C API membership does
not gain checkpoints from this change. Public/native calls can still execute
Python comparisons and encounter their existing quiescent points; this is
not a promise that arbitrary comparisons never report progress.

The prototype uses the same measured base as the earlier candidate,
`ce50df41e3b9aa68b10bbe49cbb57382d6201ec8`, in the isolated worktree
`/Users/muhammadmehdi/Documents/Codex/2026-12-02/cpython-optin.nosync`.
The previous six-scan candidate, binaries and results remain separate.

## Why this boundary is narrower

At interpreter entry, existing `RESUME`/periodic checks already permit QSBR
quiescence. Generated tier-one code keeps operand stack references alive and
publishes the frame stack pointer around the escaping membership call. The
new scan does not retain a list backing-array pointer; tuple item storage is
tied to the live immutable receiver. These facts support this particular
entry rather than granting a new permission to every native caller.

The audit also checked bytecode storage. The `co_tlbc` pointer table can be
retired when resized, but the interpreter holds the returned bytecode entry,
not a pointer into that table. Bytecode copies are separate allocations.
Unused copies are freed with the world stopped, excluding indices associated
with live threads; main bytecode is embedded in its live code object.

The initially shared bytecode edit would have opted tier two in as well. The
final condition explicitly requires `TIER_ONE`, leaving that extra caller
outside this experiment. Preprocessing the actual compiler commands verifies
that the six relevant translation units in the three tested configurations
are identical before/after that restriction: those configurations already
ran tier one. The restriction is not presented as a tier-two execution test.

Additional native callers must still establish the full quiescence contract,
including relevant outer frames. The pinned manual/source audit and native
controls are not a whole-program proof. The older source-plan certificates
do not certify this new runtime patch.

## What has passed

Three builds succeeded with Apple Clang 21 on macOS arm64:
free-threaded optimized, free-threaded debug, and GIL debug. The optional
`_gdbm` and `_tkinter` modules were unavailable in these local environments.

* The optimized build passed five focused test files: 239 test cases.
* The nine native behavior tests passed on each of the three new builds.
  They cover interval boundaries, exceptions, mutation/finalization, nested
  calls and concurrent list backing-array replacement.
* Free-threaded debug passed the selected membership/list/tuple/QSBR tests
  with `-R 3:3`: 123 test cases. GIL debug passed the selected
  membership/list/tuple/operator checks with `-R 3:3`: 233 test cases.
* Native opt-in tests cover hits/misses at sizes 0, 1, 1,023, 1,024, 1,025,
  2,048 and 4,097 for both sequence types. Opt-in progress is distinguished
  from public API and direct-slot negative controls entirely within C.
* The separate public API/method probe observed **no added progress in all
  160 cases**, including index/count and the identity-count path.
* The research tool's **35 tests** pass. Two new matrix regressions ensure
  that membership-only coverage must be declared and cannot silently drop
  arbitrary operations or omit observations. The original six-path mode
  remains the default.
* The standard CPython hooks passed. Interpreter files were regenerated
  with the upstream generators, rather than edited by hand. An internal
  design note and scoped NEWS entry are included in the runtime patch.

The [evidence directory](results/optin-2026-12-02/) contains raw logs, source
checks, the runtime patch, identities and benchmark observations. The broad
default-suite runs and their recovery are recorded separately; individual
passes must not be confused with a clean single-invocation CI result.

## Fresh measurements for this implementation

The membership-only matrix has **60 observations**, from five paired trials
of two sequence types, three workloads and two distinct executables. It
retains the previous local criteria: at least 50% lower incremental peak
memory, no more than 10% long-scan slowdown, identical build settings and
fixed work, and both retirement workers completing within each measured scan.
All observations meet those checks. No other build/test job ran during this
matrix.

| Membership path | Median incremental peak, baseline → opt-in | Long-scan median change |
| --- | --- | --- |
| Exact list | 96.89 → 6.11 MiB | +3.60% |
| Exact tuple | 96.88 → 6.09 MiB | +4.10% |

These results belong to this two-path prototype. They do not demonstrate
benefits for index/count, subclasses, tier two, or a representative enterprise
application. Short 256-element samples are preserved but are too brief for
strong general claims about short-search overhead. There is no second-platform
timing result, global memory bound, or demonstrated exclusive novelty.

## Sanitizer and broad-suite limits

The separate external-inspection fixture proposal remains unapplied. On the
new optimized opt-in executable, another 100 deterministic self-process
pairs reproduce the original rejected source-location tuple and pass the
strict stable-caller invariant. That is **not** MSan or the original
child-process test.

This Mac has no running Linux Docker daemon; an MSan run has not been made.
The earlier official CI results belong to the earlier six-scan candidate and
cannot be transferred to this implementation. Its earlier runner-capacity
cancellations and sanitizer failure are not now called passing.

Broad local runs encountered worker/output failures during severe disk
pressure; shell log creation also returned `ENOSPC`. Generated object files
from only the three new builds were removed, preserving executables, shared
modules, source and logs. The interrupted test-runner file passed on retry.
The subprocess file passed in isolated baseline and opt-in runs. The evidence
manifest records the completed/default selection and any remaining gaps.
The original unsuccessful runs are retained, including exit code 120; the
exact cause of every worker/output failure has not been independently proved.

All **564 default-selected files were eventually attempted** across the
recorded runs. After freeing reproducible tool/bytecode caches, the ZIP file
passed all 608 cases (three skips). Both baseline and opt-in ZIP failures had
explicit `ENOSPC` errors before cleanup. The subprocess file passed all 373
cases (56 skips) in isolated runs on both binaries. The warnings diagnostic
did not recur in the later isolated baseline/candidate runs with
`--fail-env-changed`.

The original URL fixture still fails three proxy-auth cases on both binaries.
The host bypasses proxies for localhost when the fixture clears its no-proxy
environment settings, so requests go directly to localhost instead of its
explicit fake proxy. A separate environment-only bypass diagnostic preserves
all four fixture test bodies/assertions and passes them on both binaries.
It identifies the host-dependent fixture assumption; it does not turn the
unchanged full suite into a clean pass. No production proxy configuration or
CPython test assertion was changed. These failures are retained in the broad
suite assessment rather than folded into the QSBR patch.

## Review stage and next decisions

There is now a concrete opt-in implementation with fresh native tests and
measurements, rather than just a proposed flag. It is ready for discussion
of its deliberately narrow boundary. It is not a guarantee of correctness,
maintainer agreement, or acceptance of another CPython PR.

Before an upstream proposal, the maintainer discussion still needs to settle
whether this scope is useful and acceptable, which real application should
justify it, and which additional platform/sanitizer coverage is required.
This work has not sent a message on the contributor's behalf or represented
AI-assisted implementation as independently performed human work.

## Reproduction

Apply `results/optin-2026-12-02/optin.patch` to the recorded CPython base.
Configure an out-of-tree build with the options recorded in the manifest,
then run `make -j4`. With the free-threaded executable:

```sh
./python.exe -m test -j2 --timeout=180 test_contains test_list test_tuple test_operator test_free_threading.test_qsbr
./python.exe -B /absolute/path/to/qsbr-cut/native_correctness.py
```

For debug builds, use `-R 3:3` with the selected files recorded above. From
this research repository, the new measurement command is:

```sh
.venv/bin/python -B run_matrix.py /absolute/path/to/baseline/python.exe /absolute/path/to/optin/python.exe --membership-only --trials 5 --output matrix.json
.venv/bin/python -B -m unittest discover -v
```

The executable hashes and matrix scope must be checked before interpreting
results. The commands do not supply an upstream design decision or stand in
for running MSan on Linux.
