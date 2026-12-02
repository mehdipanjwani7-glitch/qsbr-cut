# Proposed direction for the QSBR scan discussion

Discussion draft. Not sent or submitted to Python maintainers. The source
references are now permanent public links. The implemented tier-one-only
prototype and current validation status are described in the
[published review](PUBLISHED_REVIEW.md).

I’d favour **explicit internal opt-in** for now. The audit makes a good case
that periodic reports can reduce temporary memory buildup. It makes a
narrower case for safety: the search loop can be ready to report even when
the C code that called it isn’t. An opt-in flag would not establish safety by
itself; the selected caller and relevant outer frames would need review.[1]

1. **Why can a long search delay freeing memory?** In free-threaded CPython,
   when a list grows and replaces its array of element pointers, the old
   array can’t be freed until threads that might still be reading it have
   passed a safe point. A long search can go a while without reporting one.
   Meanwhile, other threads can keep adding old arrays to the queue. The
   searching thread doesn’t have to be using those arrays: even a search
   through an immutable tuple can hold up reclamation of an unrelated list’s
   old storage. That’s a delay, not necessarily a leak.[1]

2. **Why check the outer C caller?** The report is a promise about the whole
   thread, not just the search loop. Releasing the loop’s temporary references
   and keeping the search arguments alive addresses what the loop itself
   uses. It doesn’t tell us whether an outer C function still needs an
   unrelated pointer into storage waiting to be freed. If the caller is
   allowed to hold that pointer across the search, a new report could let
   another thread free the storage before the caller uses it again. The open
   question is what valid callers are allowed to assume. The fact that some
   comparisons can already run Python is relevant, but it doesn’t settle the
   contract for paths that don’t run callbacks.[1]

3. **Why opt in rather than report in all six operations?** I’d start with a
   reviewed internal entry path where the caller’s permission to report is
   explicit, rather than make reporting an unconditional property of list
   and tuple membership, `.index()`, and `.count()`. That means less coverage
   and more plumbing. If maintainers establish that the existing entry-point
   contract already permits these reports, I’d reconsider: putting them in
   the shared loops could be simpler than maintaining separate paths.[1]

## What would justify going further

The drop from about **96.9 to 6.1 MiB** in median incremental peak memory shows
the mechanism matters in the tested stress workload. That measurement is for
the existing six-loop candidate, not an opt-in implementation. I’d want to
see whether an opted-in path captures that benefit in a real application
where long scans overlap with concurrent container updates, and measure
short-search overhead on another platform. An opt-in implementation would
need its own correctness and performance measurements.[1]

The checker fixes improve confidence in what the checker validates, but they
don’t answer the caller-contract question. Likewise, reproducing the fixture
failure on the baseline is useful evidence, not a substitute for an MSan
rerun.[1]

## Source

[1]: https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/LOCAL_REVIEW_2026-12-02.md

[1] [Python review packet, 2 December 2026](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/LOCAL_REVIEW_2026-12-02.md).

The later [opt-in implementation and fresh measurements](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/OPTIN_REVIEW_2026-12-02.md)
are separate from the original six-loop candidate. Linux and sanitizer runs
are linked from the published review; their results remain pending.
