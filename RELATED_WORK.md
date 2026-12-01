# Attribution and novelty assessment

This project does **not** claim to invent QSBR, automatic memory reclamation,
compiler safepoints, ownership analysis, SAT/SMT-based repair, or feedback
vertex sets. It also does not claim to discover the CPython retention issue.

| Existing work | Relationship to this experiment |
| --- | --- |
| [CPython #162705](https://github.com/python/cpython/issues/162705), opened by John (`johng`) | Describes long native calls blocking reclamation, reports examples, and proposes manually placed quiescent reports. This is the direct problem statement and starting proposal, not our discovery. |
| [CPython QSBR design](https://github.com/python/cpython/blob/d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0/InternalDocs/qsbr.md) | Supplies the existing reclamation mechanism and its safety contract. QSBR Cut uses that mechanism unchanged. |
| [Free Access — Nachshon Cohen, 2018](https://arxiv.org/abs/1808.06348) | Already provides automatic memory-management support through a compiler plugin for lock-free data structures. Our experiment does not supersede that contribution or claim compiler-driven reclamation is new. |
| [Turning Manual Concurrent Memory Reclamation into Automatic Reference Counting — Anderson, Blelloch and Wei, PLDI 2022](https://www.cs.cmu.edu/~blelloch/papers/3519939.3523730.pdf) | Already automates manual reclamation schemes using reference-counting abstractions. This project instead keeps CPython's existing scheme and examines cooperative reporting placement. |
| [PyRefcon](https://github.com/SQUARE-RG/PyRefcon) | Existing reference-count analysis for Python C extensions; the local ownership analysis here is a deliberately smaller bounded checker. |

The specific work in this repository is the pinned source adapter, local
ownership/progress checks, generated six-scan patch, and reproducible paired
native experiments. Its usefulness and limitations are supported by the
artifacts. Historical originality of that combination has not been
established. It is not presented as a solution that previously did not exist
in any form.

There is public evidence of a real CPython problem and a plausible audience
among runtime developers and memory-sensitive free-threaded services. There
is no verified evidence of millions of waiting users, paying customers,
company adoption, or guaranteed demand for this tool. Stars and publicity
are not technical validation.
