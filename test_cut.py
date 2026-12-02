import itertools
import unittest

from cut import Node, Unsupported, check_lifetimes, plan, verify_progress
from source_plan import SourcePlan


class KernelTests(unittest.TestCase):
    def test_nullable_acquisition_loop(self):
        graph = [
            Node("acquire", (1,), slot="x"),
            Node("null-branch", (4, 2), slot="x"),
            Node("normal", (3,), required=("x",)),
            Node("release", (5,), slot="x"),
            Node("exit"),
            Node("normal", (0,), anchor=1, poll_allowed=True),
        ]
        self.assertEqual(plan(graph, 0, ["x"])["selected_points"], [5])
        for i, node in [
            (2, Node("release", (3,), slot="x")),
            (3, Node("normal", (5,))),
            (1, Node("branch", (4, 2))),
        ]:
            with self.subTest(i=i), self.assertRaises(Unsupported):
                bad = graph.copy()
                bad[i] = node
                check_lifetimes(bad, 0, ["x"])

    def test_no_poll_and_forged_poll(self):
        graph = [Node("normal", (1,)), Node("normal", (0,), anchor=2, poll_allowed=True)]
        self.assertEqual(plan(graph, 0, [])["selected_points"], [1])
        with self.assertRaises(Unsupported):
            verify_progress(graph, 0, set())
        with self.assertRaises(Unsupported):
            verify_progress(graph, 0, {0})

    def test_solver_matches_exhaustive_cycle_cut(self):
        # Includes joined cycles where one candidate can cover both loops, and
        # disjoint cycles where selecting two is necessary.
        for edges in [((1,), (0, 2), (1,)), ((1, 2), (1,), (2,)), ((1,), (2,), (0,))]:
            graph = [Node("normal", (i + 3,), anchor=i, poll_allowed=True) for i in range(3)]
            graph += [Node("branch" if len(e) == 2 else "normal", e) for e in edges]
            valid = []
            for k in range(4):
                for points in itertools.combinations(range(3), k):
                    try:
                        verify_progress(graph, 0, set(points))
                    except Unsupported:
                        continue
                    valid.append(len(points))
            self.assertEqual(len(plan(graph, 0, [])["selected_points"]), min(valid))

    def test_invalid_graphs_rejected(self):
        for graph, slots in [
            ([Node("normal", (99,))], []),
            ([Node("null-branch", (0,), slot="x")], ["x"]),
            ([Node("acquire", (0,), slot="x")], []),
            ([Node("exit", (0,))], []),
        ]:
            with self.subTest(graph=graph), self.assertRaises(Unsupported):
                plan(graph, 0, slots)

    def test_acyclic_graph_needs_no_poll(self):
        self.assertEqual(plan([Node("exit")], 0, [])["selected_points"], [])

    def test_unreachable_cycle_does_not_create_a_poll_requirement(self):
        graph = [Node("exit"), Node("normal", (1,))]
        self.assertEqual(plan(graph, 0, [])["selected_points"], [])


class SourceTests(unittest.TestCase):
    SOURCE = """static int list_probe(PyObject *self, PyObject *value) {
    for (Py_ssize_t i=0; ; i++) {
        PyObject *obj=list_get_item_ref((PyListObject *)self,i);
        if (obj == NULL) return 0;
        int cmp=PyObject_RichCompareBool(obj,value,Py_EQ);
        Py_DECREF(obj);
        if (cmp) return cmp;
    }
    }"""

    def test_safe_loop_and_counter_reuse(self):
        edits, cert = SourcePlan(self.SOURCE, "list_probe").edits()
        self.assertEqual(set(cert["reused_monotone_loop_indices"].values()), {"i"})
        self.assertTrue(any("(size_t)i" in text for _, text in edits))

    def test_unknown_object_arguments_are_not_treated_as_live_parameters(self):
        variants = {
            "comparison operand": "extern PyObject *foreign;\n"
            + self.SOURCE.replace(
                "PyObject_RichCompareBool(obj,value,Py_EQ)",
                "PyObject_RichCompareBool(obj,foreign,Py_EQ)",
            ),
            "acquisition receiver": "extern PyObject *foreign;\n"
            + self.SOURCE.replace("(PyListObject *)self,i", "(PyListObject *)foreign,i"),
            "array operand": "extern PyObject **foreign_items;\n"
            + self.SOURCE.replace(
                "PyObject_RichCompareBool(obj,value,Py_EQ)",
                "PyObject_RichCompareBool(foreign_items[i],value,Py_EQ)",
            ),
        }
        for name, source in variants.items():
            with self.subTest(argument=name), self.assertRaises(Unsupported):
                SourcePlan(source, "list_probe").edits()

    def test_tuple_receiver_contract_does_not_cover_other_object_parameters(self):
        source = """static int tuple_probe(PyObject *self, PyObject *other) {
        for(Py_ssize_t i=0; i<Py_SIZE(other); i++) {
            int cmp=PyObject_RichCompareBool(PyTuple_GET_ITEM(other,i), self, Py_EQ);
            if(cmp) return cmp;
        }
        return 0;
        }"""
        with self.assertRaises(Unsupported):
            SourcePlan(source, "tuple_probe").edits()
        typed = source.replace("PyObject *other", "PyTupleObject *other")
        SourcePlan(typed, "tuple_probe").edits()

    def test_counter_write_uses_separate_budget(self):
        text = self.SOURCE.replace("int cmp=", "if(i<0) i=0; int cmp=")
        edits, cert = SourcePlan(text, "list_probe").edits()
        self.assertEqual(set(cert["reused_monotone_loop_indices"].values()), {None})
        self.assertTrue(any("uint32_t _qsbr_cut_budget" in text for _, text in edits))

    def test_nonlocal_counter_is_not_assumed_immune_to_callbacks(self):
        global_counter = "static Py_ssize_t i;\n" + self.SOURCE.replace("Py_ssize_t i=0", "i=0")
        variants = [
            global_counter,
            self.SOURCE.replace("for (Py_ssize_t i=0;", "static Py_ssize_t i;\n    for (i=0;"),
            global_counter.replace("    for (i=0;", "    { int i=0; (void)i; }\n    for (i=0;"),
        ]
        for text in variants:
            with self.subTest(source=text):
                edits, cert = SourcePlan(text, "list_probe").edits()
                self.assertEqual(set(cert["reused_monotone_loop_indices"].values()), {None})
                self.assertTrue(any("++_qsbr_cut_budget" in s for _, s in edits))

    def test_scalar_pointer_parameters_are_not_scalar_indices(self):
        text = """static int list_probe(int *i) {
        for(;;i++) { int scalar=0; }
        }"""
        with self.assertRaises(Unsupported):
            SourcePlan(text, "list_probe").edits()

    def test_unsafe_variants_rejected(self):
        variants = [
            self.SOURCE.replace("if (obj == NULL) return 0;", ""),
            self.SOURCE.replace("Py_DECREF(obj);", ""),
            self.SOURCE.replace("int cmp=", "Py_DECREF(obj); int cmp="),
            self.SOURCE.replace("int cmp=", "obj++; int cmp="),
            self.SOURCE.replace("int cmp=", "self++; int cmp="),
            self.SOURCE.replace("int cmp=", "unknown_native_call(); int cmp="),
            self.SOURCE.replace("int cmp=", "PyObject *alias=obj; int cmp="),
            self.SOURCE.replace("int cmp=", "PyObject **raw=self->ob_item; int cmp="),
        ]
        for text in variants:
            with self.subTest(text=text), self.assertRaises(Unsupported):
                SourcePlan(text, "list_probe").edits()

    def test_ownership_effects_cannot_hide_in_unmodeled_expressions(self):
        variants = {
            "nested release": self.SOURCE.replace(
                "Py_DECREF(obj);", "(Py_DECREF(obj), 0); Py_DECREF(obj);"
            ),
            "nested acquisition": self.SOURCE.replace(
                "PyObject_RichCompareBool(obj,value,Py_EQ)",
                "PyObject_RichCompareBool(list_get_item_ref((PyListObject *)self,i),value,Py_EQ)",
            ),
            "multiple acquisitions": self.SOURCE.replace(
                "PyObject *obj=", "PyObject *spare=list_get_item_ref((PyListObject *)self,i), *obj="
            ),
            "discarded owned result": self.SOURCE.replace(
                "int cmp=", "PyLong_FromSsize_t(i); int cmp="
            ),
        }
        for name, source in variants.items():
            with self.subTest(name=name), self.assertRaises(Unsupported):
                SourcePlan(source, "list_probe").edits()

    def test_continue_keeps_progress_and_ownership(self):
        text = self.SOURCE.replace(
            "int cmp=", "if(obj==value) { Py_DECREF(obj); continue; } int cmp="
        )
        self.assertEqual(len(SourcePlan(text, "list_probe").certificate()["selected_points"]), 1)

    def test_acquisition_arguments_require_live_references(self):
        consumed = """static int list_probe(PyObject *self, PyObject *value) {
        for(Py_ssize_t i=0;;i++) {
            PyObject *prior=list_get_item_ref((PyListObject *)self,i);
            if(prior==NULL) return 0;
            Py_DECREF(prior);
            PyObject *obj=list_get_item_ref((PyListObject *)prior,i);
            if(obj==NULL) return 0;
            Py_DECREF(obj);
        }
        }"""
        variants = {
            "uninitialized receiver": self.SOURCE.replace(
                "(PyListObject *)self,i", "(PyListObject *)obj,i"
            ),
            "consumed receiver": consumed,
            "consumed index argument": consumed.replace(
                "list_get_item_ref((PyListObject *)prior,i)",
                "list_get_item_ref((PyListObject *)self,"
                "PyObject_RichCompareBool(prior,value,Py_EQ))",
            ),
        }
        for name, source in variants.items():
            with self.subTest(case=name), self.assertRaises(Unsupported):
                SourcePlan(source, "list_probe").edits()

        # A live owned receiver is allowed. The acquisition must inspect its
        # inputs before replacing its output slot, then release both references.
        valid = consumed.replace("            Py_DECREF(prior);\n", "").replace(
            "            if(obj==NULL)", "            Py_DECREF(prior);\n            if(obj==NULL)"
        )
        SourcePlan(valid, "list_probe").edits()

    def test_nested_loops_cannot_reset_the_reporting_budget(self):
        text = """static int list_probe(PyObject *self, PyObject *value) {
        for(Py_ssize_t i=1;i<3000;i++) {
            for(Py_ssize_t j=1;j<1000;j++) { int scalar=0; }
        }
        return 0;
        }"""
        edits, cert = SourcePlan(text, "list_probe").edits()
        self.assertEqual(len(cert["selected_points"]), 2)
        self.assertEqual(set(cert["reused_monotone_loop_indices"].values()), {None})
        self.assertEqual(sum("++_qsbr_cut_budget" in s for _, s in edits), 2)

    def test_single_inner_point_cannot_reuse_a_restarted_index(self):
        text = """static int list_probe(PyObject *self, PyObject *value) {
        for(Py_ssize_t i=0;;i++) {
            for(Py_ssize_t j=1;;j++) { break; }
        }
        }"""
        source = SourcePlan(text, "list_probe")
        inner = next(
            i
            for i, node in enumerate(source.nodes)
            if node.poll_allowed and node.anchor == text.index("{ break;") + 1
        )
        # This single site cuts the outer cycle, but j is always one there.
        # A mask of j would never report, regardless of how often it is visited.
        edits, cert = source.edits(selected_points=[inner])
        self.assertEqual(cert["reused_monotone_loop_indices"], {str(inner): None})
        self.assertTrue(any("uint32_t _qsbr_cut_budget" in s for _, s in edits))
        self.assertEqual(sum("++_qsbr_cut_budget" in s for _, s in edits), 1)


if __name__ == "__main__":
    unittest.main()
