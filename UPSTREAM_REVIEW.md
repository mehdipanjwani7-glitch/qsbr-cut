# Prepared CPython review material

**Status: local tested candidate; not submitted or accepted upstream.**

Project author: Muhammad Mehdi. Implementation, investigation and experiments
were performed with Codex assistance. The retention problem and proposed
manual-reporting approach come from CPython issue #162705; this work extends
that proposal with checked placement and native experiments for six scans.

## Proposed title

`gh-162705: Report QSBR progress during list and tuple scans`

## Proposed description

Long list and tuple membership, index and count scans stay attached while
executing C code. In a free-threaded interpreter, they can delay reclamation
of arrays retired by unrelated worker threads until the scan returns.

Report a quiescent state at loop entrances every 1,024 iterations. At the
list sites, no raw backing-array pointer is held, and each subsequently
loaded element is acquired as a strong reference. Tuple storage is held by
the immutable receiver. Existing comparison, bounds, identity and error
handling remain in place. The current QSBR record is reloaded at each report.
The added code is guarded by `Py_GIL_DISABLED`.

On the measured macOS arm64 optimized non-PGO build, five paired fixed-work
trials reduced incremental peak RSS from approximately 97 to 6 MiB across
the six paths. Total peak was approximately 178 to 88 MiB. Separate large-scan
median timing changes ranged from −0.4% to +7.8%. An earlier debug run showed
a +16.8% `tuple.index` slowdown; the full data is retained. This is a local
microbenchmark result, not a claim about arbitrary applications.

Nine CPython test modules passed (465 tests run, 13 skipped). Separate native
checks cover exceptions, reentrant comparisons, finalization, concurrent list
resizing and randomized index bounds. A C-only epoch probe distinguishes the
unchanged and modified binaries without depending on scheduler timing or RSS:
0/160 baseline progress observations versus 160/160 after the patch.

## What the author must review before proposing it

Read the [46-line generated patch](results/release-generated/cpython.patch),
the [design and trusted entry/API contracts](DESIGN.md), and the full results.
Be able to explain, in your own words:

1. Why keeping a list object alive does not keep an old backing array alive.
2. Why these particular loop entrances permit a quiescent report, including
   assumptions about callers and immutable tuple receivers.
3. What the native probe and pressure benchmark establish, and what they do
   not establish. In particular, other stalled threads or opaque comparisons
   can still block global progress.
4. Whether the measured overhead and limited platform coverage are acceptable
   for a focused performance proposal, and what further review is needed.

CPython's root [AGENTS.md](https://github.com/python/cpython/blob/d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0/AGENTS.md)
requires following its [AI tools policy](https://devguide.python.org/getting-started/ai-tools/).
The policy says authors must review AI work in detail before proposing a PR
and be able to explain the change themselves. Blanket authorization to use
the account does not establish that this new technical work was reviewed.

No issue has been generated automatically. The existing issue should be
rechecked for a competing implementation before any submission. A runtime
expert should assess caller quiescence assumptions and placement. The
project's local checker is not a substitute for that review.

The test-only native epoch probe is supplied as reproducible evidence. Moving
it into CPython's internal test module, or choosing another upstream
regression-test interface, is a maintainer review question; no new supported
extension API is proposed by this patch.
