# QSBR Cut

[![Source checks](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/workflows/checks.yml/badge.svg)](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/workflows/checks.yml)

**Checked cooperative reclamation points for free-threaded CPython.**

A research project by **Muhammad Mehdi**, developed with Codex assistance.
Experimental source, generated patch, native checks and all measurements are
available for independent review. This is not an accepted CPython change.

One long native Python call can delay reclaiming arrays retired by other
threads. That can increase a service's memory footprint even when the busy
thread does not use those arrays. The problem and manual reporting approach
were documented in [CPython #162705](https://github.com/python/cpython/issues/162705).

QSBR Cut tests a way to make reporting-point proposals easier to audit:
check local reference lifetimes, choose sites covering the modeled loops,
bind them to pinned source and actual compiler expansion, generate a patch,
and measure the unchanged and modified interpreters doing identical work.

## Upstream proposal

[CPython PR #162942](https://github.com/python/cpython/pull/162942) was closed.
The project flagged its AI-use guidelines, and a maintainer said the proposal
was premature with nothing actionable yet. No acceptance is claimed.
The proposed patch includes native regression tests,
backedge placement for early-return paths, and an out-of-line thread-state
getter that avoids eager TLS resolution in the tested Clang build.
[Current validation](results/upstream-2026-12-01/manifest.json) covers the
refined proposal on a newer CPython base. The results below describe the
original **v0.1.0** experiment. Its pinned generator does not produce the
manually refined upstream variant.

[The runtime readiness review](RUNTIME_READINESS.md) records a later audit of
the native test coverage and benchmark qualification, fresh controlled
measurements, and the outstanding reasons this is not ready for resubmission.

## Statement-boundary placement

Current development adds a separate, bounded search over statement boundaries.
It can choose a continuing path after early returns, or a shared point before
an identity `continue`, rather than always instrumenting the loop entry.
The generated six-function candidate is compiler-checked and replayable.
Its cost score counts abstract prefixes; it does not predict real runtime cost.

The checker also now refuses pointer parameters posing as scalar indices,
and uses a private reporting budget when an index is nonlocal, static, or
restarted by an enclosing loop. These corrections leave the original six
pinned release plans unchanged. [Use the new generator and verifier](FRONTIER.md).

## Measured result

On the tested macOS arm64 machine, an optimized, non-PGO CPython build
showed the following medians across **five paired fresh-process trials**.
Two workers retired the same bounded 64 MiB array payload during one
8-million-element scan in each arm. Both workers completed during every scan.

| Native path | Extra peak memory, baseline → patched | Long-scan time change |
| --- | ---: | ---: |
| `list.__contains__` | 96.88 → 6.11 MiB | +5.25% |
| `list.index` | 96.89 → 6.09 MiB | +3.32% |
| `list.count` | 96.88 → 6.09 MiB | −0.41% |
| `tuple.__contains__` | 96.89 → 6.09 MiB | +4.72% |
| `tuple.index` | 96.88 → 6.09 MiB | +0.49% |
| `tuple.count` | 96.88 → 6.09 MiB | +7.83% |

This is about **94% less incremental peak memory** in this specific pressure
experiment, or about **51% less total peak memory** (roughly 178 → 88 MiB).
It is not a claim that arbitrary Python applications use 94% less memory.
Timing uses separate unpressured 1-million-element scans. Positive percentages
mean slower. Every optimized path passed the predeclared 10% slowdown limit.

An earlier **debug-build** experiment exceeded that limit for `tuple.index`
(+16.79%). That result is retained, not discarded. The optimized result does
not erase it. These are local microbenchmarks, not cross-platform pyperformance
results or production deployment evidence.

* [Optimized raw measurements and protocol](results/release-matrix.json)
* [Exploratory debug measurements](results/debug-matrix.json)
* [Build configuration](results/release-build.json)

## What is implemented

* A bounded fixed-point ownership checker for nullable strong references,
  releases, uses and exits.
* Minimum cycle-covering candidate selection with Z3 and separate DAG replay.
* Conservative source lowering for a small set of list/tuple scan shapes.
* A driver accepting one reviewed CPython revision, binding headers, helpers,
  type entrypoints and actual Clang expansion to generated artifacts.
* A six-function patch that reports progress once per 1,024 iterations, only
  in the free-threaded build. It reloads the current thread's QSBR record at
  each report and preserves the existing scan logic.
* A verifier that reconstructs source insertions and the full patch without
  trusting optimizer ranks. It rejects a changed patch even if its digest
  in the report is also changed.

The pinned revision is
[`d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0`](https://github.com/python/cpython/commit/d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0).
See [DESIGN.md](DESIGN.md) for the trusted API/caller assumptions and scope.
The source adapter alone is not a safe interface for patching arbitrary C.

## Validation

* The current checker suite covers ownership failures, null paths, continued
  loops, counter binding and nested resets, invalid graphs, optimal placement
  replay, and emitted C executed against observable reporting stubs.
* Six real-source plans replay successfully. Four corrupted artifacts are
  rejected, including a changed reporting interval with an updated digest.
* A test-only native epoch probe observes progress in **0/160** calls
  on the unchanged interpreter and **160/160** calls on the patched interpreter.
  It tests all six paths plus identity-fast-path counts. Index scans start at
  one, requiring progress inside the loop rather than relying on index zero.
* Six additional native behavior tests pass on both binaries: randomized
  values and bounds, exception propagation, reentrant mutation/finalization,
  nested comparisons, identity fast paths and concurrent resizing.
* Nine CPython test modules pass on the optimized build: **465 tests run,
  13 skipped**. The debug build also passes those modules (12 skipped).

The epoch probe observes progress, not complete memory safety. The checks do
not replace a runtime expert's review, sanitizers or broader platform testing.
Logs and native observations are in [results/](results/).

GitHub Actions runs the checker tests and replays both pinned-source artifacts
on Ubuntu 24.04. It also checks rejection of the corrupted artifacts. This CI
job does not rerun the native macOS memory or timing experiments.

## Reproduce and review

Start with [REPRODUCE.md](REPRODUCE.md). The experiment compiles two actual
CPython binaries; comparing against an unrelated installed interpreter is not
equivalent. All pressure workloads have fixed allocation-work limits.

The generated [patch](results/release-generated/cpython.patch) and
[source-check report](results/release-generated/certificates.json) are public
for examination. [UPSTREAM_REVIEW.md](UPSTREAM_REVIEW.md) explains the submitted
change and remaining review requirements. The existing upstream issue is
referenced; no duplicate issue was created.

## Limits and attribution

This does not bound global RSS or time spent in arbitrary C comparisons.
Other stalled threads can still delay reclamation. Only six pinned native
functions are covered; third-party extensions are not automatically repaired.

QSBR, compiler safepoints, automated reclamation and ownership analysis have
substantial prior art. The direct CPython problem report and proposed manual
approach belong to their original authors. Read [RELATED_WORK.md](RELATED_WORK.md).
The historical novelty of this combination, commercial demand, company
adoption and broad production benefit have not been established.

Muhammad Mehdi is the project author and owner of this repository. The
implementation and experiments were developed with AI assistance. This
project does not imply CPython endorsement or maintainer status.

Original tool code is MIT licensed. CPython code appearing as patch context
remains covered by its [original license](licenses/CPython.txt).
