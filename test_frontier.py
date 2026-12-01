import unittest

from cut import Node, Unsupported
from frontier import FrontierPlan, choose, prefixes
import test_cut


class FrontierTests(unittest.TestCase):
    def test_contains_reports_only_on_the_continuing_path(self):
        source = test_cut.SourceTests.SOURCE
        plan = FrontierPlan(source, "list_probe")
        edits, cert = plan.edits()
        self.assertEqual(cert["prefix_objective"][:3], [1, 0, 0])
        self.assertEqual(len(edits), 1)
        self.assertGreater(edits[0][0], source.index("if (cmp) return cmp;"))
        self.assertIn("== 1023u", edits[0][1])
        self.assertIn("_PyThreadState_GetCurrent()", edits[0][1])

    def test_identity_continue_still_has_progress(self):
        source = test_cut.SourceTests.SOURCE.replace(
            "int cmp=", "if(obj==value) { Py_DECREF(obj); continue; }\n        int cmp="
        )
        plan = FrontierPlan(source, "list_probe")
        edits, cert = plan.edits()
        self.assertEqual(len(cert["selected_points"]), 1)
        # A tail-only site would be bypassed by the identity continue.
        self.assertLess(edits[0][0], source.index("if(obj==value)"))
        self.assertEqual(cert["prefix_objective"][1], 1)

    def test_a_better_frontier_cannot_be_forged_in_a_report(self):
        plan = FrontierPlan(test_cut.SourceTests.SOURCE, "list_probe")
        _, cert = plan.edits()
        entry = next(i for i in plan.loop_indices if i not in plan.frontier_owners)
        self.assertNotEqual(cert["selected_points"], [entry])
        with self.assertRaisesRegex(Unsupported, "exhaustive replay"):
            plan.edits(selected_points=[entry])
        with self.assertRaisesRegex(Unsupported, "exhaustive replay"):
            plan.edits(selected_points=cert["selected_points"] * 2)

    def test_single_line_if_has_no_unguarded_insertion(self):
        source = test_cut.SourceTests.SOURCE
        plan = FrontierPlan(source, "list_probe")
        return_offset = source.index("return cmp;")
        self.assertNotIn(return_offset, [n.anchor for n in plan.nodes if n.poll_allowed])

    def test_budgets_fail_closed(self):
        with self.assertRaisesRegex(Unsupported, "node budget"):
            prefixes([Node("normal", (0,))] * 257, 0)
        # Three disjoint loops need three sites, beyond the configured search.
        nodes = [
            Node("branch", (1, 2)),
            Node("normal", (1,), anchor=1, poll_allowed=True),
            Node("branch", (3, 4)),
            Node("normal", (3,), anchor=3, poll_allowed=True),
            Node("normal", (4,), anchor=4, poll_allowed=True),
        ]
        with self.assertRaisesRegex(Unsupported, "two-site"):
            choose(nodes, 0, [])


if __name__ == "__main__":
    unittest.main()
