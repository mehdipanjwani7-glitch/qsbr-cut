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

## Linux validation completed on 2 December 2026

All six [candidate Linux and sanitizer jobs](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840509208)
passed, together with both [matched MSan baseline controls](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840513916).
This includes free-threaded optimized/debug, GIL debug, official GIL MSan,
experimental free-threaded MSan and free-threaded ASan.

The [second-platform measurement run](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46841774286)
also passed: 60 membership-only observations, with median incremental peak
memory 72.75 -> 4.50 MiB for both lists and tuples. Long scans showed no
slowdown in this run; short-scan medians increased. These are bounded
stress-workload observations, not universal application results.

The [full Linux result record](LINUX_VALIDATION_2026-12-02.md) includes source
identities, case/skip counts, sanitizer limitations, measurement details
and committed raw logs. The original external-inspection fixture passed
unchanged; no fixture correction was mixed into these runs.
The dated local audits remain historical snapshots.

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
