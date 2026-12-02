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

## Direct membership callers — follow-up audit, 2 December 2026

The new [textual inventory](results/local-audit-2026-12-02/membership-callers.json)
records 34 raw matches at the same candidate revision. This number includes
a declaration, a definition, a comment, dispatch and slot-inheritance
metadata; it is not a count of 34 independent runtime callers. The inventory
also retains the broader slot search and hashes of supplementary source
files. Line numbers below belong to that pinned revision.

| Source / caller | Lifetime evidence and reachability |
| --- | --- |
| `Objects/abstract.c:2251,2268` | `PySequence_Contains` dispatches the type slot; `PySequence_In` delegates. Their caller must keep arguments valid. The dispatch does not acquire references to make an invalid caller safe. |
| `Objects/typeobject.c:10187` | `wrap_objobjproc` calls the stored slot with `self` and an item borrowed from its live argument tuple. The `__contains__` descriptor is an additional indirect path beyond calls spelled `PySequence_Contains`. Slot inheritance and `PyType_GetSlot` metadata can expose the same function pointer. |
| `Python/bytecodes.c:3314`, generated interpreter/executor cases | Live operand stack references; generated execution cases publish/validate the frame stack pointer before the call and retain operands until afterward. Generated test cases repeat that interpreter code. |
| `Python/optimizer_cases.c.h:3243` | The constant-evaluation branch requires both operands to satisfy `sym_is_safe_const`. `Python/optimizer_symbols.c:269` allows exact compact ints, strings, floats, None, bools, frozen dicts and frozen sets, excluding lists and tuples. This particular branch therefore cannot directly enter the six candidate scans. This is different from saying all JIT execution is excluded. |
| `Modules/_operator.c:504` | Direct delegate with live method arguments; no separate raw backing-array local. |
| `Objects/genericaliasobject.c:827` | `dir` is the owned result of `PyObject_Dir`; `dir_entry` is a new Unicode reference, cleared after the call. Its outer C string loop traverses the static attribute-exceptions table. |
| `Objects/weakrefobject.c:762` | `_PyWeakref_GET_REF` obtains a strong reference to the referent, decremented after membership. The search value remains a caller argument. |
| `Objects/descrobject.c:1134` | The proxy owns its underlying mapping. Exact dicts take a separate dict path; other mappings are delegated. This does not establish arbitrary custom mapping implementation safety. |
| `Objects/dictobject.c:6725` | The iterator is owned; `PyIter_Next` returns the owned `next` item released after membership. `other` is a caller argument. |
| `Objects/dictobject.c:7164` | The target is a dict view, or a set/dict view after the guarded swap. It cannot directly select a list/tuple slot. User methods invoked further down a different slot remain separate nested calls. |
| `Objects/unionobject.c:87,97,180` | Equality searches union-owned immutable tuples and borrows their items. The builder owns its fresh unhashable-arguments list. Its input argument must remain valid under the caller's contract. No borrowed list backing-array pointer is retained in these call-site locals. |
| `Objects/lazyimportobject.c:329` | Exception, note and optional notes are held references. `filename`/`funcname` point into immutable Unicode owned by the live lazy-import code object, not a retired mutable array. The lazy import owns that code reference. This describes the local ownership chain, not every possible outer caller. |
| `Python/ceval.c:3153` | `lazy_modules` and `abs_name` are new references, both released after the call. |
| `Objects/moduleobject.c:1205` | Optional attribute lookup returns an owned `value`, decremented afterward; `name` is an input argument. |
| `Python/Python-ast.c:1580,1608` | `fields`/`attributes` are owned attribute results. `key`/`value` are borrowed while iterating keyword arguments. Their argument-parsing privacy/liveness contract is required; owning the dict alone would not protect borrowed values from concurrent mutation. No dict-entry address is kept in the loop state, only the scalar iteration index. |
| `Python/getargs.c:1586` | Parser-owned immutable keyword tuple; keyword comes from live `kwnames` or an effectively private kwargs dict. The pinned free-threading guide explicitly distinguishes this private parsing case from concurrently mutated dicts. This is a conditional privacy contract, not general permission to share a mutable kwargs dict unsafely. |
| `Python/codegen.c:6056,6556` | Compiler-owned private `pc->stores` lists. The OR-pattern control list is held with `Py_NewRef` and is not mutated while its item is borrowed for membership. The AST/arena owns identifier inputs. These are internal compiler structures, not published mutable lists. |
| `Python/import.c:3067` | `names` is a fresh owned list and `nameobj` a new Unicode reference. The outer `p` traverses the frozen-module table, whose native lifetime is an embedding contract, not QSBR-retired list storage. |
| `Modules/_uuidmodule.c:1659` | `state` is a live method argument and the key is a static identifier. Built-in mapping inputs select their mapping slots; custom objects can delegate. A plain list fails the preceding string-key lookup, so ordinary UUID restoration is not a long-list workload. |
| `Objects/odictobject.c:1063` | Receiver is an OrderedDict subtype, not a list or tuple. It does not directly select a candidate slot; a subtype's arbitrary Python implementation is a separate nested path. |
| Test-only callers | `_testcapi/heaptype.c` holds its created objects; `_testlimitedcapi/abstract.c` borrows from its live argument tuple; the generated deprecated-Clinic test uses live `kwnames` and a static character. The candidate's `_testinternalcapi.c:3527` epoch probe deliberately calls the slot directly with a held test argument and `Py_False`. The latter is proposal instrumentation, not an independent production workload. |

These entries give local ownership evidence for direct core call sites. They
do not prove all transitive native frames safe. Indirect calls through C API
method invocation and retrieved slot pointers are not exhaustively enumerable
by this text search; third-party extension callers are outside its source
universe. No unsafe access permitted by neither the C API nor free-threading
rules is used as a purported supported counterexample.

The outstanding question is whether the intended contract of these entry
paths permits that report at the selected sites. The source checker cannot
answer it by inspecting only the callee's local references. No broad caller
permission is added to its model as a result of this audit. That is the
technical scope question raised on the existing closed PR before any renewed
runtime proposal.
