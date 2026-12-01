# Runtime readiness review — 1 December 2026

The six-scan candidate has a measurable local effect, but it is **not ready
for another CPython PR**. A maintainer has said there is nothing actionable
yet in [the parent issue](https://github.com/python/cpython/issues/162705),
which is classified as a performance feature. Passing an experiment does
not resolve that design decision or the closed PR's AI-guidelines concern.

## What the change actually solves

An attached thread performing a long list or tuple scan can delay reclaiming
storage retired by other threads. The candidate reports a quiescent state
every 1,024 iterations in membership, index and count scans. It does not
drain every thread's queues, bound process memory, or repair sorting,
serialization, arbitrary comparisons or third-party extensions.

The local safety argument has two parts: list element acquisitions finish
their transient backing-array access, and tuple storage remains alive with
the immutable receiver. A continuing list path releases its temporary
reference before the report. A report reloads the current thread's QSBR
record rather than retaining one across a Python comparison callback.

These facts are insufficient on their own: the **caller must also hold no
unprotected pointer into reclaimable storage**. The research checker takes
that entry contract as an assumption. It does not infer it for all native
callers. Review must assess that assumption against CPython's intended API
contracts; a local ownership certificate is not a whole-runtime safety proof.

## Evidence defects found and corrected

The previous concurrent-resize test used arrays of 128 elements, shorter
than the reporting interval. It did not establish behavior while the new
checkpoint was exercised. The replacement keeps all arrays at least 4,097
elements long while another thread replaces their backing storage. Separate
tests cover values and slice bounds, mutation/finalization and exceptions
immediately around reporting boundaries.

The previous benchmark runner could finish successfully despite incomplete
worker overlap or a failed performance gate. A controlled subprocess
regression reproduces the false success. The corrected runner requires a
complete matrix, distinct binaries, matching build settings and work,
finite measurements, and both retirement workers wholly inside the scan.
It exits unsuccessfully on missed gates and retains malformed output,
subprocess failures and timeouts. Synthetic regression measurements are
clearly separate from native measurements.

The source adapter also omitted tracked-reference uses inside acquisition
initializers. It could certify an uninitialized receiver or an argument
whose reference had already been released. The acquisition node now checks
its inputs before assigning its output slot. Three failing negative cases
are rejected, a live-owned receiver control is accepted, and all six original
and all six frontier source plans replay unchanged. Their four and six
corrupted-artifact controls, respectively, are still rejected. This corrects
the experimental checker, not the CPython runtime proposal.

For the new qualification runs, the local criteria were at least 50% lower
incremental peak memory and at most 10% long-scan slowdown for each path.
The memory criterion was chosen after the earlier research results existed,
before these new runs. Neither threshold is a CPython acceptance criterion.

## New local results

The final driver is commit `d05105e444e330d54dafbd6d1fcbb4be61e4a646`.
The acquisition-input correction is commit
`7c61d34b980292fe4fdd444021f595be94bf6a53`.
The runtime patch and the baseline/candidate executable hashes are unchanged
from the earlier refined proposal. No new runtime implementation is claimed.

* All 30 checker/qualification tests pass.
* All nine native behavior tests pass on unchanged and candidate
  free-threaded optimized/debug builds, and on the GIL debug candidate.
* The rebuilt native probe observes progress in 0/160 unchanged calls and
  160/160 candidate calls on the optimized free-threaded build.
* List/tuple tests and the free-threaded QSBR tests pass three warm-up and
  three measured reference-leak repetitions in debug builds. GIL debug also
  passes the list/tuple reference-leak checks.
* A fresh five-trial matrix contains all 180 observations. Every path meets
  both local gates. Median incremental peak memory is about 96.9 → 6.1 MiB;
  long-scan median changes range from −0.1% to +4.3%.

These are macOS arm64, Apple Clang 21 results without PGO/LTO. The exact
source/binary identities, all samples and negative controls are in the
[audit manifest](results/native-qualification-2026-12-01/manifest.json).

Linux qualification is running in a separate
[manual workflow](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46741567313).
It builds the measured CPython base with Clang in free-threaded optimized,
free-threaded debug and GIL debug configurations, applies the exact patch,
runs native controls, then runs the complete default CPython test suite.
A running job is not a passing result. Optional resources and skipped tests
remain subject to CPython's test runner and build configuration.

The first Linux environment lacks several optional extension build
dependencies, so tests for those extensions are skipped. Its optimized run
also reports `test_warnings` changing `warnings.filters`, while returning
SUCCESS. That is not a strict clean-environment CI pass. The unmodified
[official CPython Tests workflow](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46744495423)
is therefore also running on the exact fork candidate, including the upstream
dependency setup, CI test options, platform jobs and sanitizer jobs. Its
outcome must be assessed separately; queued jobs provide no validation.

The exact proposal passes all standard upstream `prek` hooks in
[the separate lint run](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46742912512).
The original NEWS-path failure is corrected. The normal source workflow now
also replays the six real frontier plans and all six schema-2 corruption
controls, in addition to the original artifacts.

## Before any renewed upstream proposal

The design discussion needs an actionable scope from the runtime maintainers.
Caller-level safety, broader application performance, sanitizer coverage and
compiler/platform coverage remain review questions. The contributor must be
able to explain the implementation and evidence personally, as required by
[CPython's AI guidelines](https://devguide.python.org/getting-started/ai-tools/).
An agent-written claim of personal understanding cannot substitute for that.

The existing PR stays closed. This review improves the evidence and its
failure handling; it does not imply permission to repeat a declined proposal,
independent runtime approval, or resolution of the broader retention problem.
