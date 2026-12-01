# CPython proposal and review focus

**[PR #162942](https://github.com/python/cpython/pull/162942) is open and ready
for review. Maintainer edits are enabled.**

Author: Muhammad Mehdi. Codex assisted with implementation, technical review
and the supporting test/benchmark scripts. The account owner confirmed review
and authorized submission. The original retention report and manual
quiescence proposal are attributed to CPython issue #162705.

## Submitted change

The proposal covers membership, index and count scans on lists and tuples.
It reports progress every 1,024 iterations. Membership and index scans report
on continuing paths after temporary element references are released; count
scans also cover the identity-fast-path `continue`. Each report reads the
current QSBR record. An out-of-line thread-state getter keeps TLS address
resolution off short paths in the tested Clang build.

The source is based on `ce50df41e3b9aa68b10bbe49cbb57382d6201ec8`.
The submitted commit is `15cc191e7056e74b44624e969d5257335967d1ed`.
See the [full five-file patch](results/upstream-2026-12-01/upstream.patch).
The v0.1.0 generator remains pinned to its original revision and loop-entry
variant; it does not generate this hand-refined proposal.

## Evidence

* The new native epoch test has eight list/tuple subcases. All fail without
  the runtime change and pass after it. It does not depend on scheduler
  timing or RSS. Index scans start at one to require an in-loop report.
* Free-threaded debug and optimized builds pass nine selected test modules:
  469 tests run, with 12 and 13 skipped respectively.
* The ordinary GIL debug build passes six selected modules: 762 tests run,
  nine skipped.
* Five paired optimized trials with identical bounded worker work reduce
  extra peak RSS from approximately 97 to 6 MiB. Both workers complete within
  every scan. Separate long-scan median changes are +0.1% to +4.4%.
* Common-case timings for sizes zero, one and four range from -3.9% to +6.3%,
  including Python loop overhead. The data comes from one macOS arm64 machine
  with Apple Clang 21, without PGO/LTO. Broader performance is unestablished.

[Build settings, artifact hashes and logs](results/upstream-2026-12-01/manifest.json)
and all raw samples are public. Superseded loop-entry and inline-TLS variants
are retained, including the one-element tuple slowdown found during review.
Test-log checkout paths are replaced; outcomes are unchanged.

## Remaining review

The native tests observe progress, not complete memory safety. Runtime review
must assess the assumption that callers permit quiescence and keep arguments
alive, plus the absence of unprotected storage pointers at the selected sites.
Other stalled threads and opaque native comparisons remain outside the
progress guarantee. The proposal does not close the broader issue.

At submission the CLA bot requested a PSF Contributor License Agreement for
the author email. Upstream tests are running, and maintainer review is pending.
The current [PR checks](https://github.com/python/cpython/pull/162942/checks)
are authoritative; no upstream approval or acceptance is claimed here.
