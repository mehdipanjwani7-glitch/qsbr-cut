"""Small, explicit safety/progress kernel for cooperative QSBR experiments.

The source adapter and its API/entry contracts remain trusted. This kernel is
not a proof about arbitrary C, scheduling fairness, or peak process memory.
"""

from collections import deque
from dataclasses import asdict, dataclass
import hashlib
import json

import z3


class Unsupported(ValueError):
    pass


@dataclass(frozen=True)
class Node:
    op: str
    next: tuple[int, ...] = ()
    slot: str = ""
    required: tuple[str, ...] = ()
    anchor: int = -1
    poll_allowed: bool = False


def digest(nodes):
    return hashlib.sha256(
        json.dumps([asdict(n) for n in nodes], sort_keys=True).encode()
    ).hexdigest()


def validate(nodes, entry, slots=()):
    if not 1 <= len(nodes) <= 1024 or type(entry) is not int or not 0 <= entry < len(nodes):
        raise Unsupported("Invalid graph size or entry")
    if len(slots) > 8 or len(set(slots)) != len(slots):
        raise Unsupported("Invalid tracked-slot budget")
    for n in nodes:
        if n.op not in {"normal", "branch", "null-branch", "acquire", "release", "exit"}:
            raise Unsupported("Unknown abstract operation")
        if len(n.next) > 2 or any(type(j) is not int or not 0 <= j < len(nodes) for j in n.next):
            raise Unsupported("Invalid successor")
        arity = 0 if n.op == "exit" else 2 if n.op in {"branch", "null-branch"} else 1
        if len(n.next) != arity:
            raise Unsupported("Invalid operation arity")
        if slots and (
            set(n.required) - set(slots)
            or n.op in {"acquire", "release", "null-branch"}
            and n.slot not in slots
        ):
            raise Unsupported("Unknown tracked slot")
        if n.poll_allowed and (n.anchor < 0 or n.op != "normal"):
            raise Unsupported("Invalid poll candidate")


def check_lifetimes(nodes, entry, slots):
    """Fixed-point check: each tracked slot is absent, NULL, owned or consumed."""
    validate(nodes, entry, slots)
    if any(
        set(n.required) - set(slots)
        or n.op in {"acquire", "release", "null-branch"}
        and n.slot not in slots
        for n in nodes
    ):
        raise Unsupported("Unknown tracked slot")
    indices = {name: i for i, name in enumerate(slots)}
    pending = deque([(entry, tuple("absent" for _ in slots))])
    seen = set()
    while pending:
        i, state = pending.popleft()
        if (i, state) in seen:
            continue
        seen.add((i, state))
        if len(seen) > 100_000:
            raise Unsupported("Lifetime state budget exceeded")
        n = nodes[i]
        if any(state[indices[name]] != "owned" for name in n.required):
            raise Unsupported(f"An API can use an unowned or NULL slot at node {i}")
        outputs = [state]
        if n.op == "acquire":
            k = indices[n.slot]
            if state[k] == "owned":
                raise Unsupported("A loop overwrites an unreleased owned reference")
            outputs = [
                tuple(value if j == k else old for j, old in enumerate(state))
                for value in ("null", "owned")
            ]
        elif n.op == "release":
            k = indices[n.slot]
            if state[k] != "owned":
                raise Unsupported("DECREF can consume an unowned or NULL reference")
            outputs = [tuple("consumed" if j == k else old for j, old in enumerate(state))]
        elif n.op == "exit":
            if "owned" in state:
                raise Unsupported("An exit leaks a tracked reference")
        elif n.op not in {"normal", "branch", "null-branch"}:
            raise Unsupported("Unknown abstract operation")
        for out in outputs:
            successors = n.next
            if n.op == "null-branch":
                value = state[indices[n.slot]]
                if value not in ("null", "owned"):
                    raise Unsupported("Null guard observes an uninitialized or consumed slot")
                successors = (n.next[0 if value == "null" else 1],)
            pending.extend((j, out) for j in successors)
    return sorted(seen)


def verify_progress(nodes, entry, selected):
    """Remove outgoing poll edges and prove the remaining graph is a DAG.

    The maximum remaining path length bounds abstract steps between candidate
    visits, not elapsed time. Opaque unbounded calls need separate contracts.
    """
    validate(nodes, entry)
    reachable = set()
    todo = [entry]
    while todo:
        i = todo.pop()
        if i in reachable:
            continue
        reachable.add(i)
        todo.extend(nodes[i].next)
    if not set(selected) <= {i for i in reachable if nodes[i].poll_allowed}:
        raise Unsupported("An unauthorized poll location was selected")
    degrees = {i: 0 for i in reachable}
    for i in reachable:
        if i not in selected:
            for j in set(nodes[i].next):
                degrees[j] += 1
    queue = deque(i for i in reachable if not degrees[i])
    order = []
    distance = {i: 1 for i in reachable}
    while queue:
        i = queue.popleft()
        order.append(i)
        if i in selected:
            continue
        for j in set(nodes[i].next):
            distance[j] = max(distance[j], distance[i] + 1)
            degrees[j] -= 1
            if not degrees[j]:
                queue.append(j)
    if len(order) != len(reachable):
        raise Unsupported("A reachable cycle can avoid every selected point")
    return {
        "topological_order": order,
        "maximum_abstract_steps_between_candidate_visits": max(distance.values()),
        "reachable_nodes": len(reachable),
    }


def plan(nodes, entry, slots):
    lifetimes = check_lifetimes(nodes, entry, slots)
    reachable = set()
    pending = [entry]
    while pending:
        i = pending.pop()
        if i not in reachable:
            reachable.add(i)
            pending.extend(nodes[i].next)
    candidates = [i for i in sorted(reachable) if nodes[i].poll_allowed]
    solver = z3.Optimize()
    solver.set(timeout=5000)
    selected = {i: z3.Bool(f"poll:{i}") for i in candidates}
    ranks = [z3.Int(f"rank:{i}") for i in range(len(nodes))]
    for rank in ranks:
        solver.add(rank >= 0, rank < len(nodes))
    for i in sorted(reachable):
        for j in nodes[i].next:
            solver.add(z3.Or(selected.get(i, z3.BoolVal(False)), ranks[j] > ranks[i]))
    objective = solver.minimize(
        z3.Sum([z3.IntVal(0), *[z3.If(flag, 1, 0) for flag in selected.values()]])
    )
    if solver.check() != z3.sat or str(objective.lower()) != str(objective.upper()):
        raise Unsupported("No completed progress plan")
    model = solver.model()
    points = {i for i, f in selected.items() if z3.is_true(model.eval(f, model_completion=True))}
    progress = verify_progress(nodes, entry, points)
    return {
        "graph_sha256": digest(nodes),
        "selected_points": sorted(points),
        "tracked_slots": slots,
        "lifetime_states": len(lifetimes),
        "progress": progress,
    }
