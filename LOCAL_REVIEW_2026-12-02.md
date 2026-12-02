# Local Python review packet — 2 December 2026

This packet is for Muhammad Mehdi to study before a human design discussion.
It records local technical work, including AI-assisted investigation and code
changes. It does not assert that the contributor has independently understood
or reviewed something merely because an assistant wrote it down.

**Current stage:** the local audit and its concrete checker fixes are ready
for review. The CPython runtime proposal remains a design proposal, not a
merge-ready or approved change. Nothing from this audit has been pushed,
submitted, or sent to maintainers. The existing CPython PR stays closed.

## 1. What the problem is, from the beginning

CPython is the usual implementation of Python. Its free-threaded build lets
multiple threads execute Python at once. That makes memory management harder:
one thread can resize a list while another thread is reading it.

A list consists of a Python object and a separate array of element pointers.
Resizing can replace that array. CPython cannot immediately free the old array
if another thread might still be reading it. It retires the array and waits
until the relevant threads have passed a safe point. This is part of
**quiescent-state-based reclamation (QSBR)**.

Think of retiring a storage block as putting it in a waiting room. Each active
thread must confirm it no longer needs old, unprotected storage before the
block can leave that room. Keeping the list object alive is insufficient:
an old backing array can have a different lifetime from the list itself.

A long C loop in a list or tuple search can stay attached to Python without
reporting progress to QSBR. Other threads may keep retiring storage while
that one thread delays reclamation. Memory use can rise temporarily even
though those blocks are no longer logically needed. This is a retention
problem, not evidence that every such block is permanently leaked.

The proposal addresses six specific loops: membership (`x in sequence`),
`.index(x)`, and `.count(x)`, for lists and tuples. It does not solve arbitrary
long-running C code, sorting, serialization, or all Python memory growth.

## 2. What the runtime proposal changes and why

The existing candidate inserts a QSBR report approximately every 1,024 loop
iterations, only in free-threaded builds. The mask tests the existing scan
index, avoiding another counter in these six monotone loops. An index search
can start partway through a sequence; reporting follows the index modulo
1,024, rather than claiming the first report always follows exactly 1,024
comparisons.

A report publishes the current shared sequence in the thread's QSBR record.
It can allow another thread to reclaim retired memory. It does not itself
run Python callbacks, drain all queues, or guarantee a process-memory limit.

The placement matters:

* List membership and index release their temporary element reference before
  the continuing-path report. Returning matches and errors keep their existing
  behavior. The list array is read inside `list_get_item_ref`; the scan does
  not retain that transient array pointer across a report.
* List count reports before acquiring the next element. This also covers its
  identity-comparison `continue` path.
* Tuple storage belongs to the live immutable tuple receiver. A borrowed
  tuple item does not have the same concurrent-resize problem as a borrowed
  item from a mutable list.
* The code reloads the current thread state at the report. It does not cache
  a thread-state/QSBR pointer across arbitrary rich-comparison callbacks.

The runtime candidate is commit
`eff3200025a1252bbc1e81b4f965aa9aa2271452`, based on
`ce50df41e3b9aa68b10bbe49cbb57382d6201ec8`.
The [runtime patch](results/upstream-2026-12-01/upstream.patch) is unchanged by
this audit (SHA-256
`dcc23501cbaf3f7f4a59b81e1d4ef688942eaa9ad325ae718250daaafc7a9a98`).

## 3. What the research tool does

`qsbr-cut` is a separate experimental tool for choosing/checking report
locations in a bounded model of pinned C source. It parses the source,
models acquisition/release of temporary references, constructs a control-flow
graph, and checks that selected sites cover continuing cycles. Its frontier
experiment compares alternative placements under an explicit cost model.
Artifact replay checks the source identities, contracts, graph, selections,
and exact generated patch. Deliberately corrupted artifacts must be rejected.

This is not a verifier for arbitrary C. API behavior, valid source/type
bindings, and the caller's permission to report quiescence are assumptions
that need review. A successful certificate cannot prove an assumption it
was given. The older generated research patches and the refined manual
CPython runtime patch are different artifacts and must not be interchanged.
This audit does not establish a first-ever solution or exclusive novelty.
QSBR and related reclamation techniques already exist.

## 4. Two checker defects found and fixed in this audit

**Unknown object arguments.** The adapter tracked method parameters and
locally acquired references, but could accept an object API call using an
unproved global object pointer or a pointer read from an unknown global
array. Those values did not inherit the parameter-liveness assumption.

The fix gives each supported object API explicit argument positions whose
lifetime origin must be known. Accepted origins are held parameters, tracked
owned slots, items from a known immutable tuple, and a small explicit set of
runtime-owned singletons/exception objects. Existing control-flow checks
still determine whether a tracked owned slot is currently live and non-NULL.
Unknown arguments now fail closed. Three negative cases failed before the
fix and pass by being rejected afterward.

**Over-broad tuple inference.** For a function named `tuple_*`, the adapter
previously treated almost every object parameter as immutable unless its
name happened to be `el` or `value`. An unrelated parameter called `other`
could therefore receive a tuple-storage guarantee it did not have.

The fix limits this inferred guarantee to the receiver in the first parameter
position. A separately typed `PyTupleObject *` retains its explicit tuple
contract. The new test rejects the unproved generic `other` parameter and
accepts an explicitly tuple-typed control. The driver must still bind the
receiver assumption to the actual pinned tuple slot or Clinic method.

The native callback test also needed valid mock object arguments instead of
`NULL, NULL` placeholders. Its callback still resets the nonlocal loop index;
its assertion still requires 4 reports during 4,096 rounds. No behavior check
was removed to accommodate the stricter adapter.

Before/after logs and exact inputs are in
[the local audit evidence](results/local-audit-2026-12-02/).
These are checker corrections; they do not imply that the runtime candidate
previously used an unknown global argument.

## 5. Caller safety: what was actually checked

The six static functions are reached through list/tuple membership slots or
generated `.index`/`.count` method wrappers. Public `PySequence_Count` and
`PySequence_Index` use a different iterator-search implementation.

The [expanded caller audit](CALLER_CONTRACT.md) records the direct membership
call sites, descriptor dispatch, generated interpreter paths, and their
ownership evidence at the pinned candidate revision. In the normal
interpreter path, operands remain in live stack references during the call;
the frame stack pointer is published before entering the C function.

Core caller examples include new references returned by attribute lookups,
owned iterator results, union tuples owned by their union objects, and private
compiler lists. The audit distinguishes these from mutable-container borrowed
references. It also distinguishes static/native buffers from QSBR-retired
arrays. A textual call-site inventory is not a whole-program proof and cannot
enumerate all indirect calls from third-party extensions.

The precise unresolved question is larger than argument liveness:
**may these entry paths report quiescence when an outer native frame could
hold some other pointer into reclaimable storage?** The QSBR API requires
that no such unprotected pointer remain live. Keeping `self` and `value`
alive does not establish that condition for unrelated outer-frame storage.

Rich comparison can already execute Python, and list temporary decrements
can finalize objects. That supports callers that already tolerate reentry,
but it does not automatically prove every specialized C path permits a QSBR
report. In particular, a caller might rely on exact built-in types avoiding
callbacks. No artificial caller that already violates free-threading API
rules is presented as proof against the proposal, and no universal caller
permission is silently added to the checker.

This is a real contract/design decision. A possible discussion alternative
is to restrict reports to explicitly opted-in internal entry paths; that
would reduce coverage and introduce dispatch/maintenance costs. It has not
been implemented or claimed superior without design agreement.

## 6. The failed MSan test: diagnosis and separate local proposal

The official fork CI failed an existing external-inspection test. The test
signals readiness from `sock.sendall(...)`, then calls `time.sleep(...)` and
samples the frame's exact source location. It allowed the full span of either
call. Execution can also be between them, at the lookup of `time`, whose span
is `(8, 8, 4, 8)`. That is the tuple reported in the failure.

On this Mac, child-process inspection is skipped because OS debugging
permission is unavailable. The audit instead used the supported unwinder to
inspect a thread in its own process, without changing OS permissions. The
probe compiles the exact original fixture and deterministically pauses at
the line event before the sleep call. This reproduces the rejected tuple on
the unchanged baseline as well as the runtime candidate.

A separate local fixture patch puts readiness/sleep in `bar()`, called by
`foo()`. After readiness, `foo` stays at the `bar()` call site. The assertion
can then require the single exact tuple `(11, 11, 4, 9)`, rather than widening
the allowed ranges or adding retries. Across five existing binaries, 100
paired schedules each reproduced the old tuple and passed the stable-caller
check: 500 pairs, 1,000 sampled observations.

The [fixture patch](results/local-audit-2026-12-02/external-inspection-stable-caller.patch)
is separate from the runtime patch, applies cleanly, and parses. It remains
unapplied and unsubmitted. The [probe and recorded results](results/local-audit-2026-12-02/inspection-fixture-results.json)
establish a baseline fixture problem under that schedule. They are **not an
MSan rerun**, the original child-process test, or proof that the entire CI
failure has been cleared. Trace-driven deterministic scheduling is a control,
not a measurement of the race's natural frequency.

## 7. Validation and its limits

Current checker results: all **33 tests pass**, including the two new
regressions and compiled native emission tests. The original six source
plans replay; both six-plan integration artifacts replay and reject their
four and six deliberate corruption controls. Lint, formatting, exact patch
identity, and evidence digests are recorded in the local manifest.

The unchanged runtime candidate also has the earlier recorded qualification:

* Nine native behavior tests on five baseline/candidate build arms, covering
  values, slice bounds, exceptions, mutation/finalization and concurrent list
  backing-array replacement, including reporting boundaries.
* The native epoch probe observed progress in 0/160 baseline calls and
  160/160 candidate calls in the optimized free-threaded build.
* Debug list/tuple tests and free-threaded QSBR tests passed reference-leak
  repetitions. GIL debug list/tuple checks passed too.
* The 180-observation local benchmark matrix met its stated local gates:
  median incremental peak about 96.9 to 6.1 MiB, with long-scan median timing
  changes from about −0.1% to +4.3%, depending on path. These are macOS arm64
  Apple Clang 21 builds without PGO/LTO, not a prediction for every application.

Those measurements were not rerun after the checker-only changes: the runtime
patch and binaries did not change. They are preserved in the
[earlier qualification manifest](results/native-qualification-2026-12-01/manifest.json).

The full official fork workflow recorded 39 successful jobs, two skips, five
macOS runner-capacity cancellations, one MSan failure and the dependent
aggregate failure. ASan, UBSan and both TSan jobs passed. The overall result
remains **not green**. Separate Linux runs passed with documented optional
dependency skips and an environment-change diagnostic; those limitations
must not be hidden. No test matrix proves zero bugs or guarantees acceptance.

## 8. What human discussion means, and what you need to decide

The [maintainer's response](https://github.com/python/cpython/pull/162942#issuecomment-7326757691)
asked for human discussion before further autonomous upstream work. It is not
another approval button, a maintainer appointment, or an instruction to
resubmit once local tests pass. The useful next contribution is your own
informed view of the problem and proposed scope.

After studying this packet, the questions to consider are:

1. Is this specific retention scenario important enough to justify checkpoints
   in these six ubiquitous operations? Which real application would represent
   the demand better than the stress workload?
2. Does the intended C API/core caller contract allow these reports? If not,
   which internal entry paths could opt in safely, and what would that exclude?
3. Is the observed memory/performance tradeoff acceptable, and what additional
   application/platform evidence would the maintainers want before a PR?
4. Should the independent external-inspection fixture issue be handled
   separately, and how should its proposed invariant be validated under MSan?

You do not need to pretend the open contract question has already been
settled. A technically sound discussion can explain the evidence and ask
where the design should go. There is no request to send a copied claim of
personal understanding or to describe AI-generated analysis as independently
performed by you. No new upstream message is being sent at this stage.

## 9. Reproduce the local checks

From this research repository, with its dependencies installed in `.venv`:

```sh
.venv/bin/python -B -m unittest discover -v
.venv/bin/python -B verify.py ../cpython-qsbr.nosync results/generated/certificates.json
.venv/bin/python -B integration_check.py ../cpython-qsbr.nosync results/release-generated/certificates.json
.venv/bin/python -B integration_check.py ../cpython-qsbr.nosync results/frontier-generated/certificates.json
uvx ruff check .
uvx ruff format --check source_plan.py test_cut.py test_frontier_native.py
git diff --check
```

The source replays read pinned Git blobs, not a possibly instrumented working
tree. To repeat one inspection pair using an existing candidate executable:

```sh
../cpython-upstream-pr.nosync/build-opt/python.exe -B results/local-audit-2026-12-02/inspection_fixture_probe.py
```

This probe needs a compatible built `_remote_debugging` module and permission
to inspect its own process. It opens only a loopback socket, releases its
worker after sampling, and does not enter the fixture's 10,000-second sleep.
Exact executable and source hashes are preserved with the evidence.
