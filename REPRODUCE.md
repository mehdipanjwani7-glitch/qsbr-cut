# Reproduce the experiment

Tested on macOS arm64 with Apple Clang 21, using CPython 3.16 development
sources at the pinned commit. The optimizer/parser runs under Python 3.12+.
The native experiments require a separately built free-threaded CPython.
Linux compilation of the native probe is supported by its driver but was not
validated in the published measurements. Windows is not currently supported.

Do not apply this to a Python installation used by another application.
Use a separate checkout and build directory. The commands below use macOS's
`python.exe` executable name on its usual case-insensitive filesystem.

## Tool and source

From the QSBR Cut checkout:

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m unittest -v
git clone --depth 1 https://github.com/python/cpython.git ../cpython-qsbr
git -C ../cpython-qsbr fetch --depth 1 origin d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0
git -C ../cpython-qsbr checkout --detach d0a6d4da5009a2faa47f4c0a8b5a60065f8b32b0
mkdir ../cpython-qsbr/build-experiment
```

In `../cpython-qsbr/build-experiment`:

```sh
../configure --disable-gil --without-static-libpython --with-ensurepip=no
make -j2 > build.log 2>&1
cp python.exe python.baseline.exe
```

On systems where `gcc` is GNU GCC, configure with `CC=clang`: the source driver
needs Clang AST output and reads the actual compilation command from
`build.log`. The baseline must be built before applying the patch.

## Generate, inspect, apply and build

Back in the QSBR Cut checkout:

```sh
.venv/bin/python experiment.py ../cpython-qsbr ../cpython-qsbr/build-experiment --output .local/generated
.venv/bin/python verify.py ../cpython-qsbr .local/generated/certificates.json
git -C ../cpython-qsbr apply --check ../qsbr-cut/.local/generated/cpython.patch
```

Adjust the last patch path if your checkout is not named `qsbr-cut`. Read the
patch and [entry/API assumptions](DESIGN.md) before applying it. Then:

```sh
git -C ../cpython-qsbr apply ../qsbr-cut/.local/generated/cpython.patch
make -C ../cpython-qsbr/build-experiment -j2 > .local/patched-build.log 2>&1
../cpython-qsbr/build-experiment/python.exe native_correctness.py
../cpython-qsbr/build-experiment/python.baseline.exe native_correctness.py
../cpython-qsbr/build-experiment/python.exe -m test -j2 test_list test_tuple test_sort test_gc test_threading test_free_threading.test_qsbr test_free_threading.test_list test_free_threading.test_races test_free_threading.test_threading
```

The generator can apply its own patch with `--apply`; this happens only after
all source and contract preimages have been checked. Generation on a modified
checkout is intentionally refused. The report verifier reads the pinned Git
objects, so it can replay a report even after that patch has been applied.
It checks source/model/patch consistency, not the authenticity of a claimed
benchmark run or compiler invocation.

## Native progress probe

```sh
.venv/bin/python build_probe.py ../cpython-qsbr ../cpython-qsbr/build-experiment --output .local/probe
../cpython-qsbr/build-experiment/python.baseline.exe progress_probe.py .local/probe > .local/progress-baseline.json
../cpython-qsbr/build-experiment/python.exe progress_probe.py .local/probe --expect-progress > .local/progress-patched.json
```

The probe advances the epoch after preparing its arguments, runs a native
scan, and observes the thread's read sequence before returning to Python.
It uses the exact inline atomic operation from the pinned runtime's
`_Py_qsbr_advance`; it is not a public or production extension API. It does
not test memory reclamation with timing-sensitive RSS assertions.

## Paired measurements

Stop other build/test commands before timing. Run each subprocess sequentially
as the runner does, preserving the same fixed work in both arms:

```sh
.venv/bin/python run_matrix.py ../cpython-qsbr/build-experiment/python.baseline.exe ../cpython-qsbr/build-experiment/python.exe --output .local/matrix.json
.venv/bin/python integration_check.py ../cpython-qsbr results/release-generated/certificates.json
```

The matrix makes 180 fresh-process observations: five paired trials, six
operations, memory pressure plus two timing sizes, and two binaries. Each
timing observation contains five samples after three warmups. It alternates
which binary runs first between trials.

Memory trials use an 8-million-pointer input and 64 MiB of retired array
payload across two workers. Allocator size classes and runtime state add to
that payload. The worker loops end after fixed work; they do not allocate
unboundedly until a scan returns. The standalone script caps retirement work
at 128 MiB and rejects excessive arguments. Check that both workers completed
inside every measured scan. An incomplete overlap cannot support the claimed
same-work memory comparison.

Peak RSS is the process high-water mark (`resource.ru_maxrss`), with platform
unit conversion. Incremental peak is after minus before, not a live heap-size
measurement. The small-scan timings are close to clock and call overhead;
interpret them cautiously. The 10% long-scan gate was selected before the
published matrices, not fitted after observing them.

For the debug matrix, add `--with-pydebug` to configure in another build.
The recorded debug matrix is exploratory; a short correctness run overlapped
the beginning of its first trial. Optimized measurements were run after the
native and CPython correctness checks had finished, with no concurrent build.

The package does not claim that a passing local matrix establishes production
safety or performance. Sanitizers, PGO builds, other architectures and a broad
application benchmark suite remain outside this release's validation.

## Current native qualification

The current runner exits unsuccessfully unless every expected observation is
present, both arms use matching build settings and work, and both retirement
workers start and finish within their scan. It rejects nonfinite data and
incorrect timing medians. It also enforces this experiment's 10% maximum
long-scan slowdown and 50% minimum incremental-memory reduction for all six
paths. Failure records and timeouts remain in the output. Those thresholds
are local experiment criteria, not CPython's approval requirements.

The old published matrices predate this qualification format and are retained
unchanged. The [readiness review](RUNTIME_READINESS.md) links the new matrix
and documents the coverage corrections and outstanding upstream questions.

The manual `Native runtime qualification` workflow builds the refined
upstream candidate on Linux in three configurations and runs native controls
and the complete default test suite. It uses the separate, hash-checked
`results/upstream-2026-12-01/upstream.patch` against its recorded base; it does
not silently substitute the original generator's patch. The probe driver
accepts Linux's preserved `python.baseline` executable name as well as
macOS's `python.baseline.exe`.
