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

The new tier-one opt-in prototype has its own measurements. Its macOS
membership-only matrix reduced median incremental peak memory from about
96.9 to 6.1 MiB, with long-scan slowdowns of about 3.6% and 4.1% for lists
and tuples. A separate Linux matrix found 72.75 to 4.5 MiB for both types,
with no observed long-scan slowdown but higher short-scan medians.[2][3]

All six candidate Linux jobs and both matched baseline MSan controls
passed. The original external-inspection fixture was unchanged and passed
in these runs; the separate proposed fixture correction was not applied.[3]

These results support further review of the limited prototype. I’d still
want a representative real application with overlapping scans and updates,
broader short-search measurements, and agreement on the whole-thread caller
contract. Passing the checker and sanitizers does not establish that contract.

## Source

[1]: https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/LOCAL_REVIEW_2026-12-02.md

[1] [Python review packet, 2 December 2026](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/LOCAL_REVIEW_2026-12-02.md).

[2] [Opt-in implementation and fresh macOS measurements](https://github.com/mehdipanjwani7-glitch/qsbr-cut/blob/1ace153f03690ae4a1700f195c46bfd04281bf81/OPTIN_REVIEW_2026-12-02.md)
are separate from the original six-loop candidate.

[3] [Linux and sanitizer qualification, including limitations](LINUX_VALIDATION_2026-12-02.md).
