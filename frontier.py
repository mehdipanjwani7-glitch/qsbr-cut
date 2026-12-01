"""Bounded placement search over statement boundaries in supported scan bodies.

The cost is an unweighted abstract prefix score, not measured frequency or a
runtime-performance guarantee. SourcePlan's caller/API assumptions still apply.
This separate adapter leaves schema-1 release artifact replay unchanged.
"""

from itertools import combinations

from cut import Node, Unsupported, check_lifetimes, verify_progress
from source_plan import SourcePlan


def prefixes(nodes, entry):
    """Enumerate paths until exit or the first repeated node, with hard limits."""
    if len(nodes) > 256:
        raise Unsupported("Frontier node budget exceeded")
    pending = [(entry, ())]
    paths = []
    steps = 0
    while pending:
        steps += 1
        if steps > 50_000 or len(paths) >= 2048:
            raise Unsupported("Frontier prefix budget exceeded")
        i, path = pending.pop()
        if i in path:
            paths.append((path, False))
        elif nodes[i].op == "exit":
            paths.append((path + (i,), True))
        else:
            pending.extend((j, path + (i,)) for j in sorted(set(nodes[i].next)))
    return paths


def score(paths, points):
    costs = [(sum(i in points for i in path), exited) for path, exited in paths]
    exits = [cost for cost, exited in costs if exited]
    all_costs = [cost for cost, _ in costs]
    return (
        len(points),
        max(exits, default=0),
        sum(exits),
        max(all_costs, default=0),
        sum(all_costs),
    )


def choose(nodes, entry, slots):
    """Exhaustively select at most two sites; reject larger search spaces.

    Cardinality wins first, then worst/total checks on exit prefixes, then
    worst/total checks on all prefixes. Offset order only breaks equal scores.
    The optimality claim is restricted to this candidate set and score.
    """
    check_lifetimes(nodes, entry, slots)
    paths = prefixes(nodes, entry)
    reachable = {i for path, _ in paths for i in path}
    candidates = [i for i in sorted(reachable) if nodes[i].poll_allowed]
    if len(candidates) > 64:
        raise Unsupported("Frontier candidate budget exceeded")
    for count in range(3):
        valid = []
        for subset in combinations(candidates, count):
            try:
                verify_progress(nodes, entry, set(subset))
            except Unsupported:
                continue
            valid.append(
                (score(paths, set(subset)), tuple(-nodes[i].anchor for i in subset), subset)
            )
        if valid:
            best, _, points = min(valid)
            return list(points), list(best), len(paths)
    raise Unsupported("No plan within the two-site frontier search budget")


class FrontierPlan(SourcePlan):
    def __init__(self, source, function):
        self.frontier_owners = {}
        super().__init__(source, function)
        indices_by_anchor = {self.nodes[i].anchor: index for i, index in self.loop_indices.items()}
        for i, owner in self.frontier_owners.items():
            self.loop_indices[i] = indices_by_anchor[owner]

    def enclosing_loop(self, n):
        current = n.parent
        while current is not None and current != self.fn:
            if current.type in {"for_statement", "while_statement"}:
                return current
            current = current.parent
        return None

    def line_boundary(self, offset):
        start = self.raw.rfind(b"\n", 0, offset) + 1
        return start if not self.raw[start:offset].strip() else None

    def boundary(self, following, offset, owner):
        point = self.add(Node("normal", (following,), anchor=offset, poll_allowed=True))
        self.frontier_owners[point] = owner.child_by_field_name("body").start_byte + 1
        return point

    def lower(self, n, following):
        owner = self.enclosing_loop(n)
        if n.type == "compound_statement":
            cursor = following
            tail = self.line_boundary(n.end_byte - 1)
            if owner is not None and tail is not None:
                cursor = self.boundary(cursor, tail, owner)
            for child in reversed(n.named_children):
                cursor = self.lower(child, cursor)
            return cursor
        entry = super().lower(n, following)
        before = self.line_boundary(n.start_byte)
        if (
            owner is not None
            and n.parent.type == "compound_statement"
            and n.type != "comment"
            and before is not None
        ):
            entry = self.boundary(entry, before, owner)
        return entry

    def certificate(self, selected_points=None):
        optimal, objective, count = choose(self.nodes, self.entry, self.slots)
        if selected_points is None:
            selected_points = optimal
        elif sorted(selected_points) != optimal:
            raise Unsupported("Frontier selection does not match exhaustive replay")
        result = super().certificate(selected_points)
        result.update(
            {
                "placement_policy": "statement-frontier-v1",
                "prefix_objective": objective,
                "abstract_prefixes": count,
                "objective_scope": "Unweighted entry-to-exit/first-repeat prefixes; not measured frequency",
            }
        )
        return result

    def edits(self, interval=1024, selected_points=None):
        edits, cert = super().edits(interval, selected_points)
        # Do not report at index zero, and do not encourage Clang to hoist a
        # platform TLS resolver onto every short scan's entry path.
        rewritten = []
        for offset, text in edits:
            text = text.replace("_PyThreadState_GET()", "_PyThreadState_GetCurrent()")
            if "(size_t)" in text:
                text = text.replace(
                    f"& {interval - 1}u) == 0", f"& {interval - 1}u) == {interval - 1}u"
                )
            rewritten.append((offset, text))
        cert["index_report_phase"] = interval - 1
        cert["thread_state_getter"] = "_PyThreadState_GetCurrent"
        return rewritten, cert
