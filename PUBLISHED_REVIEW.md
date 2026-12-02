# Published QSBR opt-in prototype

Muhammad Mehdi's experimental prototype and its evidence are now public on
his forks. This page is the current entry point for discussion. The dated
audit reports describe their state when written, before publication; their
references to local-only work are historical snapshots.

## Scope and source

The prototype opts tier-one interpreter membership into QSBR reporting for
exact lists and tuples. Ordinary C API membership, type slots, index/count,
subclasses and tier-two execution retain their existing entry paths.

* [Runtime commit and complete diff](https://github.com/mehdipanjwani7-glitch/cpython/commit/dc95540b031e8f7ddb5075c382832de27bf7d466)
* [Implementation review and limitations](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/OPTIN_REVIEW_2026-12-02.md)
* [Recorded local evidence and manifest](https://github.com/mehdipanjwani7-glitch/qsbr-cut/tree/1ace153f03690ae4a1700f195c46bfd04281bf81/results/optin-2026-12-02)
* [Background explanation](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/LOCAL_REVIEW_2026-12-02.md)

The contributor authorized the work; implementation, investigation and
validation were AI-assisted. This publication is not an upstream PR or a
claim of independent runtime approval.

## Verified before publication

Three macOS arm64 builds succeeded. The selected native behavior and debug
reference-leak checks passed. All 35 research-tool tests passed locally and
the published revision passed [Linux source checks](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46839036277),
including replay of the pinned source artifacts and corruption controls.

The new membership-only measurement matrix has 60 observations and meets
its stated local gates. Median incremental peak memory falls from about
96.9 to 6.1 MiB, with long-scan median slowdowns of about 3.6% for lists and
4.1% for tuples. This is a stress-workload result on one platform, not a
claim about every application or a global memory bound.

Local default-suite selection was eventually covered across recorded runs:
522 files passed, 41 skipped, and one proxy-auth fixture file still failed
on both unchanged and candidate binaries. Disk-pressure interruptions,
retries, the ZIP recovery and the independent proxy diagnostic remain in
the evidence. This is not called a clean single-invocation full-suite pass.

## Linux validation launched on 2 December 2026

The following runs are **in progress**, not passing results yet:

* [Candidate Linux and sanitizer validation](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840509208):
  free-threaded optimized, free-threaded debug, GIL debug, the official GIL
  MSan configuration, experimental free-threaded MSan, and free-threaded ASan.
* [Matched unchanged-Python MSan controls](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840513916):
  the same GIL and free-threaded MSan configurations on the measured base.

The [candidate CI wrapper](https://github.com/mehdipanjwani7-glitch/cpython/commit/aed442b839c716b235d1d6fea09ef8fd8e6faad6)
and [baseline CI wrapper](https://github.com/mehdipanjwani7-glitch/cpython/commit/c1d7edcd3149cfc7529db9eaba90f00b56b10645)
each change only the workflow file relative to their respective source
commits. Their published workflow contents match the locally linted files.
Native jobs check out the immutable runtime commit. Sanitizer jobs use the
upstream reusable sanitizer workflow without modifying its build/test steps.

The free-threaded MSan job uses an input supported by that reusable workflow
but is outside the standard upstream sanitizer matrix; its outcome must be
interpreted alongside the matched baseline. The standard MSan configuration
does not enable free-threading and therefore cannot by itself validate the
new reporting path.

No fixture correction has been mixed into these runs, and a failed or
unavailable job will not be counted as passing. Updated outcomes belong in
a subsequent dated result record rather than rewriting the local audit.

## Design discussion

The existing [upstream issue](https://github.com/python/cpython/issues/162705)
is still the place to discuss whether this limited approach is useful and
which caller contract and application evidence should be required.
The [earlier PR](https://github.com/python/cpython/pull/162942) remains closed.
No new upstream message, review request or replacement PR has been sent.

The contributor's [discussion draft](DISCUSSION_DRAFT_2026-12-02.md) has public
source links and remains unposted. The maintainer requested human discussion;
publishing code and passing tests do not supply that discussion or its
design decision.
