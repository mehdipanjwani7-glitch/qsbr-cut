# Runtime readiness review — 1 December 2026

Follow-up: the [2 December local review packet](LOCAL_REVIEW_2026-12-02.md)
records two further checker fixes (33 tests now pass), an expanded direct
caller audit, and a deterministic same-process reproduction of the inspection
fixture's rejected location on unchanged and candidate binaries. The original
child-process test and MSan have not been rerun; full CI remains not green.
All follow-up changes remain local and unpublished.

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

The [caller-contract investigation](CALLER_CONTRACT.md) traces the actual
type slots, Clinic wrappers and interpreter stack-reference paths. It
separates evidence for those paths from the unproved general caller contract;
it does not treat every borrowed pointer as a dangling pointer or infer a
universal quiescence permission from local lifetime checks.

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

Follow-up controls reject JSON values that are not objects and require every
recorded compiler/build setting. Removing `CFLAGS` from every observation
previously hid it from dictionary comparisons; it is now an error. The
existing native matrix contains all required fields and passes the stricter
qualifier unchanged. Raw failing observations remain available for diagnosis.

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

The recorded measurement driver is commit
`d05105e444e330d54dafbd6d1fcbb4be61e4a646`.
The acquisition-input correction is commit
`7c61d34b980292fe4fdd444021f595be94bf6a53`.
The runtime patch and the baseline/candidate executable hashes are unchanged
from the earlier refined proposal. No new runtime implementation is claimed.

* All 31 checker/qualification tests pass.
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

The initial Linux qualification completed in a separate
[manual workflow](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46741567313).
It built the measured CPython base with Clang in free-threaded optimized,
free-threaded debug and GIL debug configurations, applied the exact patch,
ran native controls, then ran the complete default CPython test suite.
All three jobs returned SUCCESS. The reported case totals are below; these
are test-runner counts, not a claim that skipped cases executed.

| Build | Reported cases run | Reported cases skipped |
| --- | ---: | ---: |
| Free-threaded optimized | 52,462 | 3,365 |
| Free-threaded debug | 52,462 | 3,312 |
| GIL debug | 52,321 | 3,285 |

The first Linux environment lacks several optional extension build
dependencies, so tests for those extensions are skipped. Its optimized run
also reports `test_warnings` changing `warnings.filters`, while returning
SUCCESS. That is not a strict clean-environment CI pass. The unmodified
[official CPython Tests workflow](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46744495423)
has now finished on the exact fork candidate, including the upstream
dependency setup, CI test options, platform jobs and sanitizer jobs.
Of 48 jobs, 39 succeeded, two were skipped, five were cancelled before any
steps because hosted macOS arm64 runners were unavailable, and two failed:
MSan and the final required-checks aggregator. ASan, UBSan and both TSan jobs
passed. A cancelled job is not counted as passing.

MSan failed in the existing external-inspection exact-location test:
it sampled `(8, 8, 4, 8)`, while the assertion allows only
`(7, 7, 4, 26)` or `(8, 8, 4, 22)`. The observed span corresponds to
the `time` lookup before the sleep call. The 2 December follow-up reproduces
that tuple under deterministic same-process scheduling on the unchanged
baseline and candidate; this is not the original child-process test or an
MSan run. The original local test skips because the OS does not grant
child-process remote-debugging permission. A separate strict-invariant fixture
patch is prepared locally and remains unapplied. No test has been weakened
to conceal the failure, and the full CI result is not green.
The [job summary](results/native-qualification-2026-12-01/official-ci-result.json)
and [MSan job log](results/native-qualification-2026-12-01/official-msan.log)
preserve the result.

The same warning-filter environment change reproduces under
`--fail-env-changed test_warnings` on the unchanged and candidate optimized
macOS binaries. Both return ENV CHANGED with the same before/after filter
contents. The baseline control prevents attributing that diagnostic to the
new reports; it does not turn a dirty environment into a clean CI result.

The exact proposal passes all standard upstream `prek` hooks in
[the separate lint run](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46742912512).
The original NEWS-path failure is corrected. The normal source workflow now
also replays the six real frontier plans and all six schema-2 corruption
controls, in addition to the original artifacts.

## Upstream freshness check

Upstream advanced to `d2691c98dbd0208362f79ec677f3aede91d7bf6c` during the
audit, including the `PyListBuilder` API. The existing patch applies cleanly
to that revision. All six target scan bodies and both definitions of
`list_get_item_ref` are byte-identical to the measured base. The
[application check](results/native-qualification-2026-12-01/latest-main-application.json)
records that result. It is not a build or benchmark on the newer base;
measurements and CI remain explicitly bound to their recorded revisions.

## Before any renewed upstream proposal

The design discussion needs an actionable scope from the runtime maintainers.
Caller-level safety, broader application performance, sanitizer coverage and
compiler/platform coverage remain review questions. The contributor must be
able to explain the implementation and evidence personally, as required by
[CPython's AI guidelines](https://devguide.python.org/getting-started/ai-tools/).
An agent-written claim of personal understanding cannot substitute for that.

A [subsequent maintainer response](https://github.com/python/cpython/pull/162942#issuecomment-7326757691)
explicitly declined autonomous agent work and required human discussion
first. No replacement PR or further autonomous upstream follow-up is being
made. More passing tests cannot resolve that contribution boundary.

The existing PR stays closed. This review improves the evidence and its
failure handling; it does not imply permission to repeat a declined proposal,
independent runtime approval, or resolution of the broader retention problem.
