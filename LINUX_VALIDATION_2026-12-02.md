# Linux qualification of the tier-one QSBR opt-in prototype

Recorded 2 December 2026. Contributor: Muhammad Mehdi; investigation,
implementation and validation were AI-assisted. These are experimental
results, not an upstream acceptance or a complete caller-safety proof.

## Source identity and reproducibility

* Unchanged source: ce50df41e3b9aa68b10bbe49cbb57382d6201ec8.
* [Runtime change](https://github.com/mehdipanjwani7-glitch/cpython/commit/dc95540b031e8f7ddb5075c382832de27bf7d466):
  dc95540b031e8f7ddb5075c382832de27bf7d466.
* Runtime source tree: ef847a0005f5db0218ac88105a947493cf5b74ba.
* Patch SHA-256: 2f0f838b43d684d7c0b1f105b24e4336ceef396cef4b87523ad594b7452b20b4.
* [Candidate CI wrapper](https://github.com/mehdipanjwani7-glitch/cpython/commit/aed442b839c716b235d1d6fea09ef8fd8e6faad6)
  changes only .github/workflows/build.yml from the runtime commit.
* [Baseline CI wrapper](https://github.com/mehdipanjwani7-glitch/cpython/commit/c1d7edcd3149cfc7529db9eaba90f00b56b10645)
  changes only that workflow from the unchanged source.
* [Measurement wrapper](https://github.com/mehdipanjwani7-glitch/qsbr-cut/commit/74a08d578046601ca5b56679e304e3691886f007)
  pins research revision 64a1fba73f8fea8918e59d3478644e53f31e5c62.
  Applying the pinned patch with git apply --index and comparing
  git write-tree to the runtime tree verifies the measured source.

Published workflow contents were compared byte-for-byte with the locally
actionlint-validated files. Native jobs check out the immutable runtime
commit. Sanitizer jobs retain the upstream reusable sanitizer build and
test steps. No external-inspection fixture correction was applied.

## Completed CI

The [candidate run](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840509208)
completed successfully: all six jobs passed. The
[matched MSan baseline run](https://github.com/mehdipanjwani7-glitch/cpython/actions/runs/46840513916)
also completed successfully: both jobs passed.

| Configuration | Final reported cases run | Reported cases skipped | Conclusion |
|---|---:|---:|---|
| Candidate Linux free-threaded optimized | 56,278 | 2,731 | Success |
| Candidate Linux free-threaded debug | 56,278 | 2,676 | Success |
| Candidate Linux GIL debug | 56,128 | 2,649 | Success |
| Candidate official GIL MSan | 50,069 | 4,268 | Success |
| Baseline official GIL MSan | 50,068 | 4,268 | Success |
| Candidate experimental free-threaded MSan | 50,206 | 4,296 | Success |
| Baseline experimental free-threaded MSan | 50,202 | 4,295 | Success |
| Candidate free-threaded ASan | 51,609 | 2,473 | Success |

These are runner-reported counts, not a claim that skipped cases executed.
The native jobs each passed the nine behavior probes and focused tests
(239 cases per free-threaded configuration, 233 for GIL debug).
Both debug configurations also passed selected reference-leak checks with
-R 3:3. The full native runs used the upstream CI test target, including
environment-change checking and ordinary rerun settings. No Re-running
line occurs in the collected job logs.

MSan disables dependency modules according to the upstream workflow, so
its coverage is smaller than the native configurations. Free-threaded MSan
is an additional experimental configuration, outside the standard upstream
sanitizer matrix. GIL MSan alone does not exercise the new reporting path.
ASan follows the reusable workflow's detect_leaks=0 setting and does not
establish leak freedom.

The unchanged test_external_inspection module passed in all eight jobs,
including both baseline and both candidate MSan configurations. The
historical fixture failure did not recur here. Its separate proposed
fixture correction remains unapplied; these results do not claim that
the fixture race has been fixed.

## Second-platform measurements

The [Linux measurement run](https://github.com/mehdipanjwani7-glitch/qsbr-cut/actions/runs/46841774286)
passed. Baseline and candidate were built on the same Ubuntu x86-64 VM
with the same Clang configuration, without PGO/LTO. Both passed the nine
native behavior probes before measurement. The source patch digest and
resulting source tree were checked before building.

The membership-only matrix contains 60 observations: five paired trials,
two container types, three workloads and two source versions. Baseline
goes first on even trials, candidate first on odd trials. Both memory
workers completed during each memory scan. No other build/test job shared
the measurement VM during the paired experiment.

| Linux median | Baseline | Opt-in candidate |
|---|---:|---:|
| List incremental peak memory | 72.75 MiB | 4.50 MiB |
| Tuple incremental peak memory | 72.75 MiB | 4.50 MiB |
| List 1M-element scan | 8.625436 ms | 8.164619 ms |
| Tuple 1M-element scan | 6.432003 ms | 6.221088 ms |
| List 256-element scan | 2.719 microseconds | 2.996 microseconds |
| Tuple 256-element scan | 2.015 microseconds | 2.149 microseconds |

The predeclared experiment gates (at least 50% incremental-memory reduction,
at most 10% long-scan slowdown) passed. The observed long scans were 5.34%
and 3.28% faster, respectively; five trials on a hosted VM do not establish
a general speedup. The short scans were slower by about 10.19% and 6.65%;
the absolute differences are small and require broader measurement.

For comparison, the separately recorded macOS arm64 opt-in matrix found
list incremental memory 96.890625 -> 6.109375 MiB and tuple
96.875 -> 6.09375 MiB, with long-scan slowdowns of about 3.60% and 4.10%.
These platform-specific medians are not pooled. Neither experiment proves
an application-wide memory bound or production benefit.

The Linux JSON was downloaded and independently replayed through
run_matrix.qualify: all 60 observations and qualification checks passed.
The raw measurements, build/configuration logs, job logs and API snapshots
are in [the result directory](results/linux-validation-2026-12-02).

## What remains before proposing upstream acceptance

The implemented scope stays limited to tier-one interpreter membership
for exact lists and tuples. Public C API dispatch, type slots, index/count,
subclasses and tier-two execution retain their previous entry paths.
Passing tests supports this prototype; it does not settle the whole-thread
quiescence contract, especially valid outer C frames.

The maintainer requested human design discussion first. The contributor's
[discussion draft](DISCUSSION_DRAFT_2026-12-02.md) is updated but unposted.
No new upstream message, issue or replacement PR was submitted.
The prior upstream PR remains closed.

A maintainer decision on the caller contract and useful scope, plus a
representative real-application workload, remain outstanding. This is
ready as a design-review packet, not represented as merge-ready or bug-free.
The historical macOS baseline/candidate proxy-auth fixture failure remains
documented separately; Linux success does not erase that platform result.

## Evidence preservation

completed-jobs.json preserves final runner summaries and uncompressed
job-log SHA-256 values. The run and artifact JSON files preserve GitHub
API metadata. Compressed logs retain the original bytes; terminal escapes
were stripped only when extracting readable summaries. manifest.json
hashes every evidence file in this new result directory. Workflow artifacts
have finite retention; the compact public record is committed separately.

Local disk pressure interrupted log saving twice, before atomic replacement
of existing evidence. Reproducible wheel-test environment and auxiliary
build binaries were removed; sources, Python executables, raw results and
historical logs were preserved. The completed remote CI verdicts were
checked directly, independently of local watcher exit codes.
