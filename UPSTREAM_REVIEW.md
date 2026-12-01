# CPython proposal and review focus

**[PR #162942](https://github.com/python/cpython/pull/162942) was closed on
1 December 2026.** The project flagged its AI-use guidelines, and a maintainer
said the proposal was premature with nothing actionable yet. It is not an
accepted change. The repository preserves the proposal and its evidence;
closure is not a validation of its safety or performance claims.

A [later maintainer response](https://github.com/python/cpython/pull/162942#issuecomment-7326757691)
requires human discussion before further work and explicitly declines
autonomous agent contributions on this proposal. The PR remains closed;
no replacement or repeated review request is being made.


The later [runtime readiness review](RUNTIME_READINESS.md) records additional
evidence defects, their corrections and the remaining caller-contract and
design questions. It does not claim the closed proposal is now accepted.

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
The fork candidate `eff3200025a1252bbc1e81b4f965aa9aa2271452` additionally renames the NEWS
directory to `Core_and_Builtins`. The four runtime/test file blobs are
identical to the benchmarked commit; no measurements were repeated for this
metadata-only change. The closed PR did not advance to this fork head.
See the [current fork patch](results/upstream-2026-12-01/upstream.patch) and
[initial submission](results/upstream-2026-12-01/initial-submission.patch).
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
the author email. The author subsequently authorized and signed it on
1 December 2026; the official dashboard confirmed success and no pending CLAs.
The agreement does not reopen the PR or resolve the maintainer's objection.
The current [PR checks](https://github.com/python/cpython/pull/162942/checks)
are authoritative; no upstream approval or acceptance is claimed here.
