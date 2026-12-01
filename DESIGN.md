# What the checker establishes

QSBR Cut is an experiment by Muhammad Mehdi, developed with Codex assistance.
Its purpose is to make a small set of native reclamation-point proposals
auditable, reproducible and measurable. It is not a general C verifier.

## Why a strong object reference is not enough

In free-threaded CPython, a list object and its backing array have different
lifetimes. A reference keeps the list object alive; it does not pin an old
array after another thread resizes that list. QSBR delays reclaiming the old
array until every relevant attached thread reports that it no longer holds
an unprotected pointer into retired storage.

A long native scan can stop that progress for the whole reclamation domain,
even while other threads retire unrelated arrays. This problem and the idea
of adding manual reporting points were described in
[CPython issue #162705](https://github.com/python/cpython/issues/162705).
That report predates this project.

## The experiment

The source adapter builds a control-flow graph, including early returns,
breaks and continues. A fixed-point checker explores nullable acquisitions,
uses, ownership consumption and exits. It rejects a possible use without a
strong reference, double release, overwrite of an owned reference or leak
of a tracked local reference.

Candidate reporting sites are loop-body entrances. Z3 selects the minimum
number of authorized sites whose removal breaks all modeled cycles. A
separate topological traversal checks the result without using Z3's ranks.
The checker also records a conservative abstract path-length bound. Calls
to opaque code are individual abstract steps: the bound says nothing about
their duration.

A reporting point executes every 1,024 iterations. A single monotone loop
can reuse its index. Plans with multiple selected loops use one unsigned
budget, so resetting an inner loop index cannot defeat the reporting rate.
The native CPython experiment currently contains six single-loop scans.

## What is trusted

These checks require explicit assumptions:

* The caller is attached, permits quiescence/reentry and keeps arguments alive.
  This is a necessary entry contract, not a whole-program inference.
* `list_get_item_ref` completes its transient array access and returns a
  strong element reference or NULL. The helper's source is included in the
  pinned full-file hash.
* A held, initialized tuple keeps its element pointers valid. Its receiver
  identity is bound to the actual tuple type's slot and Clinic wrappers,
  covered by the source and wrapper hashes.
* API contracts match the reviewed CPython revision. Real Clang AST expansion
  from the actual configured build is checked for unexpected direct calls.
  It is an additional check; it does not make Clang a concurrency verifier.

The public driver accepts exactly one source revision and checks the entire
target files plus relevant headers and generated wrappers against that Git
revision before writing anything. It refuses already modified sources.
The driver does not discover arbitrary extension entry contracts.

The experimental source adapter alone is not a safe patching interface for
unreviewed C. For example, it does not prove the absence of caller-held raw
pointers or establish arbitrary API contracts. Use the pinned driver.

## Safety of the six proposed sites

The list sites precede acquiring an element. The previous iteration released
its element on every continuing path, and no backing-array pointer escapes
the getter. The tuple sites hold the immutable receiver and do not rely on
replaceable array storage. None of these sites intentionally runs arbitrary
Python code: reporting updates the current thread's QSBR sequence.

The generated code reloads the thread's QSBR record at each report. It does
not retain a QSBR-record pointer across comparisons that can invoke Python.
The existing comparison, identity, exception and index-bound logic is left
in place. Instrumentation is guarded by `Py_GIL_DISABLED`.

## Progress limits

Another attached thread can still block global reclamation. So can an opaque
comparison that runs for a long time without cooperating. This does not
provide a global RSS ceiling, a wall-clock deadline, lock-free reclamation,
or a solution for all CPython C code and third-party extensions.

The fixed-point checker and cycle-cut optimizer solve bounded models.
Tracked slots, graph size, state count and solver time have explicit limits;
exceeding a limit rejects a plan. Source hashes attest to the input, not to
the truth of a manual contract or a claim of production safety.
