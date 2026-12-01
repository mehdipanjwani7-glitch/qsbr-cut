# Caller-contract investigation

This is a source audit of candidate
`eff3200025a1252bbc1e81b4f965aa9aa2271452`, not a whole-program proof or a new
runtime patch. The [inventory](results/native-qualification-2026-12-01/caller-inventory.json)
records all six function-name occurrences in the target files and hashes of
twelve inspected files. The inspected local files match that Git revision.

## Entry paths

| Candidate function | Direct entry found in the pinned source |
| --- | --- |
| `list_contains` | List type's `sq_contains` slot |
| `tuple_contains` | Tuple type's `sq_contains` slot |
| `list_index_impl` | Generated `list_index` Clinic wrapper, `METH_FASTCALL` |
| `tuple_index_impl` | Generated `tuple_index` Clinic wrapper, `METH_FASTCALL` |
| `list_count_impl` | Generated `list_count` Clinic wrapper, `METH_O` |
| `tuple_count_impl` | Generated `tuple_count` Clinic wrapper, `METH_O` |

The static functions are not arbitrary public entrypoints. Membership reaches
the slot through
[`PySequence_Contains`](https://github.com/mehdipanjwani7-glitch/cpython/blob/eff3200025a1252bbc1e81b4f965aa9aa2271452/Objects/abstract.c#L2251).
The Clinic wrappers pass the receiver and value to their implementations;
the index wrappers normalize optional arguments first. The wrappers themselves
do not acquire strong references on behalf of an invalid native caller.

Importantly, the public C APIs `PySequence_Count` and `PySequence_Index` use
`_PySequence_IterSearch`. They are **not** the list/tuple method implementations
in this proposal. Nor does the proposal cover `sum`, sorting or serialization.

## Interpreter operands remain live through the call

For the normal membership bytecode, the
[generated interpreter](https://github.com/mehdipanjwani7-glitch/cpython/blob/eff3200025a1252bbc1e81b4f965aa9aa2271452/Python/generated_cases.c.h#L5599)
retrieves the operands from live stack references, publishes/validates the
frame stack pointer, and calls `PySequence_Contains`. It closes operand stack
references after the call. This supports receiver/value liveness for that
entry path; it says nothing about unrelated storage held by a native caller.

The optimized method-descriptor bytecodes similarly call the method with
receiver/argument stack references still live. The pinned free-threaded
[`_PyStackRef` implementation](https://github.com/mehdipanjwani7-glitch/cpython/blob/eff3200025a1252bbc1e81b4f965aa9aa2271452/Include/internal/pycore_stackref.h)
can use deferred reference counting for GC-managed objects. A borrowed
`PyObject *` extracted from a live stack reference is therefore not evidence
of either a dangling pointer or a literal extra refcount increment. The
distinction must be kept when reviewing argument ownership.

## Local storage at the report

`list_get_item_ref` loads the backing array only inside the helper and returns
an element reference or NULL. No array pointer is retained in the scan's
locals. On continuing list membership/index paths, the element is released
before the inserted report; the count report precedes the next acquisition.
Tuple item storage is tied to the live immutable tuple receiver.

That agrees with the documented distinction between
[mutable-container borrowed references and immutable tuple storage](https://github.com/mehdipanjwani7-glitch/cpython/blob/eff3200025a1252bbc1e81b4f965aa9aa2271452/Doc/howto/free-threading-extensions.rst#L143).
It does not establish the absence of an unrelated unprotected pointer in an
outer C frame. Keeping a list object alive also does not pin a previously
loaded backing array after a concurrent resize.

## Reentrancy is evidence, not an inferred universal contract

All six scans call `PyObject_RichCompareBool`. In the pinned implementation,
that can reach type comparison methods and truth conversion, which can run
Python. List paths also release temporary references, which can finalize
objects. These are not generally callback-free APIs. CPython's
[borrowed-reference discussion](https://github.com/mehdipanjwani7-glitch/cpython/blob/eff3200025a1252bbc1e81b4f965aa9aa2271452/Doc/extending/extending.rst#L769)
explains why intervening callbacks require care.

This gives a compatibility argument for callers that already permit Python
reentry and keep their data valid across it. It does **not** prove that every
core optimization or external C caller has that contract, including callers
that specialize on types known to take non-callback paths. Also, reporting
QSBR progress is not itself a Python callback: it updates the thread's
sequence and can permit other threads to reclaim retired storage sooner.

The outstanding question is whether the intended contract of these entry
paths permits that report at the selected sites. The source checker cannot
answer it by inspecting only the callee's local references. No broad caller
permission is added to its model as a result of this audit. That is the
technical scope question raised on the existing closed PR before any renewed
runtime proposal.
