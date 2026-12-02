"""Execute emitted C against an observable reporting stub, not just its model."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from frontier import FrontierPlan
from source_plan import SourcePlan


STUB = """
#include <stdint.h>
#include <stddef.h>
#include <assert.h>
#define Py_GIL_DISABLED 1
typedef long Py_ssize_t;
typedef struct { void *qsbr; } _PyThreadStateImpl;
static _PyThreadStateImpl state;
static unsigned reports;
static _PyThreadStateImpl *_PyThreadState_GetCurrent(void) { return &state; }
#define _PyThreadState_GET _PyThreadState_GetCurrent
static void _Py_qsbr_quiescent_state(void *record) { (void)record; ++reports; }
"""


@unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
class NativeEmissionTests(unittest.TestCase):
    def run_source(self, source, edits, assertions):
        for offset, text in sorted(edits, reverse=True):
            source = source[:offset] + text + source[offset:]
        with tempfile.TemporaryDirectory(prefix="qsbr-cut-native-") as temp:
            root = Path(temp)
            cfile, executable = root / "probe.c", root / "probe"
            cfile.write_text(STUB + source + "\nint main(void) {\n" + assertions + "\n}\n")
            compiled = subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    str(cfile),
                    "-o",
                    str(executable),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            subprocess.run([str(executable)], check=True, capture_output=True, timeout=10)

    def test_real_early_returns_and_interval_boundaries(self):
        source = """static int list_probe(int limit, int stop) {
    for(Py_ssize_t i=0;i<limit;i++) {
        if(i==stop) return i;
    }
    return -1;
}
"""
        edits, _ = FrontierPlan(source, "list_probe").edits()
        self.run_source(
            source,
            edits,
            """
    assert(list_probe(0, -1) == -1 && reports == 0);
    assert(list_probe(4096, 0) == 0 && reports == 0);
    assert(list_probe(4096, 1023) == 1023 && reports == 0);
    assert(list_probe(4096, 1024) == 1024 && reports == 1);
    reports = 0;
    assert(list_probe(4096, -1) == -1 && reports == 4);
""",
        )

    def test_real_restarted_inner_index(self):
        source = """static int list_probe(int limit) {
    for(Py_ssize_t i=0;i<limit;i++) {
        for(Py_ssize_t j=1;;j++) { (void)j; break; }
    }
    return 0;
}
"""
        plan = SourcePlan(source, "list_probe")
        inner = next(
            i
            for i, node in enumerate(plan.nodes)
            if node.poll_allowed and node.anchor == source.index("{ (void)j;") + 1
        )
        edits, _ = plan.edits(selected_points=[inner])
        self.run_source(source, edits, "assert(list_probe(4096) == 0 && reports == 4);")

    def test_callback_can_reset_a_nonlocal_index(self):
        source = """static int list_probe(PyObject *a, PyObject *b, int limit) {
    int rounds = 0;
    for(i=0;rounds<limit;i++) {
        PyObject_RichCompareBool(a, b, 0);
        rounds++;
    }
    return rounds;
}
"""
        edits, _ = SourcePlan(source, "list_probe").edits()
        support = """
typedef struct { int unused; } PyObject;
static Py_ssize_t i;
static int PyObject_RichCompareBool(void *a, void *b, int op) {
    (void)a; (void)b; (void)op; i=0; return 0;
}
"""
        # Add support after planning so offsets remain relative to the input.
        for offset, text in sorted(edits, reverse=True):
            source = source[:offset] + text + source[offset:]
        self.run_source(
            support + source,
            [],
            "PyObject a, b; assert(list_probe(&a, &b, 4096) == 4096 && reports == 4);",
        )


if __name__ == "__main__":
    unittest.main()
