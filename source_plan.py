"""Conservative source adapter for ordinary list/tuple scan implementations.

Explicit entry assumption: the caller permits Python reentry/quiescence and
keeps object arguments alive. Contracts bind CPython APIs, not arbitrary C.
Unknown pointer storage, calls, macros and control flow are rejected.
"""

import hashlib
import re

from tree_sitter import Language, Parser
import tree_sitter_c

from cut import Node, Unsupported, check_lifetimes, digest, plan, verify_progress


def walk(n):
    yield n
    for child in n.named_children:
        yield from walk(child)


def name_of(n, text):
    if n.type == "identifier":
        return text(n)
    child = n.child_by_field_name("declarator")
    return name_of(child, text) if child else None


class SourcePlan:
    APIS = {
        "list_get_item_ref",
        "Py_DECREF",
        "PyObject_RichCompareBool",
        "Py_SIZE",
        "PyTuple_GET_SIZE",
        "PyTuple_GET_ITEM",
        "_PyTuple_CAST",
        "PyLong_FromSsize_t",
        "PyErr_SetString",
    }
    OBJECT_ARGUMENTS = {
        "list_get_item_ref": (0,),
        "Py_DECREF": (0,),
        "PyObject_RichCompareBool": (0, 1),
        "Py_SIZE": (0,),
        "PyTuple_GET_SIZE": (0,),
        "PyTuple_GET_ITEM": (0,),
        "_PyTuple_CAST": (0,),
        "PyErr_SetString": (0,),
    }
    # Runtime-owned singleton/exception references used by the pinned adapter.
    # Other globals do not inherit the caller's parameter-liveness contract.
    OBJECT_GLOBALS = {"Py_None", "Py_True", "Py_False", "PyExc_ValueError"}

    def __init__(self, source, function):
        self.raw = source if isinstance(source, bytes) else source.encode()
        tree = Parser(Language(tree_sitter_c.language())).parse(self.raw)
        found = [
            n
            for n in walk(tree.root_node)
            if n.type == "function_definition"
            and name_of(n.child_by_field_name("declarator"), self.text) == function
        ]
        if len(found) != 1:
            raise Unsupported("Expected exactly one function definition")
        self.fn = found[0]
        self.body = self.fn.child_by_field_name("body")
        self.function = function
        if self.body.has_error:
            raise Unsupported("Function body has a parse error")
        self.held = set()
        self.immutable = set()
        self.scalar_parameters = set()
        self.slots = []
        declarator = self.fn.child_by_field_name("declarator")
        while declarator.type != "function_declarator":
            declarator = declarator.child_by_field_name("declarator")
        parameters = declarator.child_by_field_name("parameters")
        receiver = None
        for parameter_index, p in enumerate(parameters.named_children):
            if p.type != "parameter_declaration":
                raise Unsupported("Unknown parameter form")
            typ = self.text(p.child_by_field_name("type"))
            d = p.child_by_field_name("declarator")
            name = name_of(d, self.text)
            if typ in {"PyObject", "PyListObject", "PyTupleObject"}:
                if d.type != "pointer_declarator":
                    raise Unsupported("Expected object pointer parameter")
                self.held.add(name)
                if parameter_index == 0:
                    receiver = name
                if typ == "PyTupleObject":
                    self.immutable.add(name)
            elif typ not in {"Py_ssize_t", "int", "long"}:
                raise Unsupported("Unmodeled parameter type")
            elif d.type != "identifier":
                raise Unsupported("Non-object pointer/array parameters are not modeled")
            else:
                self.scalar_parameters.add(name)
        if function.startswith("tuple_") and receiver is not None:
            # This must additionally be bound to the actual tuple method/slot by
            # the driver. A function name alone is not an immutable-type proof.
            self.immutable.add(receiver)
        self.acquisitions = {}
        for declaration in [n for n in walk(self.body) if n.type == "declaration"]:
            for d in declaration.named_children:
                if d.type not in {"init_declarator", "pointer_declarator", "array_declarator"}:
                    continue
                decl = d.child_by_field_name("declarator") if d.type == "init_declarator" else d
                if decl.type == "array_declarator":
                    raise Unsupported("Local array storage is not modeled")
                if decl.type != "pointer_declarator":
                    continue
                name = name_of(decl, self.text)
                value = d.child_by_field_name("value")
                if value is None or value.type != "call_expression":
                    raise Unsupported("Unknown pointer provenance")
                callee = self.text(value.child_by_field_name("function"))
                if (
                    callee == "list_get_item_ref"
                    and self.text(declaration.child_by_field_name("type")) == "PyObject"
                ):
                    if name in self.slots:
                        raise Unsupported("Shadowed owned slot")
                    if declaration.start_byte in self.acquisitions:
                        raise Unsupported(
                            "Multiple acquisitions in one declaration are not modeled"
                        )
                    self.slots.append(name)
                    self.acquisitions[declaration.start_byte] = name
                elif callee == "_PyTuple_CAST":
                    args = value.child_by_field_name("arguments").named_children
                    if len(args) != 1 or self.text(args[0]) not in self.immutable:
                        raise Unsupported("Unproved immutable tuple alias")
                    self.held.add(name)
                    self.immutable.add(name)
                else:
                    raise Unsupported("Unknown pointer-producing API")
        for n in walk(self.body):
            if n.type.startswith("preproc") or n.type in {
                "goto_statement",
                "switch_statement",
                "do_statement",
                "labeled_statement",
                "ERROR",
            }:
                raise Unsupported("Unmodeled source control flow or macro")
            if n.type == "call_expression":
                call = self.text(n.child_by_field_name("function"))
                if call not in self.APIS:
                    raise Unsupported("Missing API contract: " + call)
                args = n.child_by_field_name("arguments").named_children
                for index in self.OBJECT_ARGUMENTS.get(call, ()):
                    if index >= len(args) or not self.object_operand(args[index]):
                        raise Unsupported("Unproved object argument to " + call)
                parent = n.parent
                if call == "Py_DECREF" and (
                    parent.type != "expression_statement" or parent.named_children != [n]
                ):
                    raise Unsupported("Reference release must be a standalone statement")
                if call == "list_get_item_ref" and (
                    parent.type != "init_declarator"
                    or parent.child_by_field_name("value") != n
                    or parent.parent.type != "declaration"
                    or parent.parent.start_byte not in self.acquisitions
                ):
                    raise Unsupported("Reference acquisition must be a tracked declaration")
                if call == "PyLong_FromSsize_t" and (
                    parent.type != "return_statement" or parent.named_children != [n]
                ):
                    raise Unsupported("The modeled integer factory must return its owned result")
            if n.type == "field_expression":
                receiver = n.child_by_field_name("argument")
                field = n.child_by_field_name("field")
                if self.text(receiver) not in self.immutable or self.text(field) != "ob_item":
                    raise Unsupported("Raw mutable/native storage is not certified")
            if n.type == "pointer_expression":
                raise Unsupported("Address taking or pointer dereference is not modeled")
            if n.type == "assignment_expression":
                left = n.child_by_field_name("left")
                if self.text(left) in self.held | set(self.slots):
                    raise Unsupported("Pointer reassignment is not modeled")
            if n.type == "update_expression" and any(
                self.text(child) in self.held | set(self.slots) for child in n.named_children
            ):
                raise Unsupported("Object pointer increments/decrements are not modeled")
        self.nodes = []
        self.breaks = []
        self.continues = []
        self.loop_indices = {}
        self.tail = self.add(Node("exit"))
        self.entry = self.lower(self.body, self.tail)

    def text(self, n):
        return self.raw[n.start_byte : n.end_byte].decode()

    def add(self, n):
        self.nodes.append(n)
        return len(self.nodes) - 1

    @staticmethod
    def unwrap_operand(n):
        while n.type in {"cast_expression", "parenthesized_expression"}:
            n = n.child_by_field_name("value") or n.named_children[0]
        return n

    def immutable_operand(self, n):
        n = self.unwrap_operand(n)
        return n.type == "identifier" and self.text(n) in self.immutable

    def object_operand(self, n):
        """Require a known lifetime origin; the CFG checks owned-slot state."""
        n = self.unwrap_operand(n)
        if n.type == "identifier":
            return self.text(n) in self.held | set(self.slots) | self.OBJECT_GLOBALS
        if n.type == "call_expression":
            if self.text(n.child_by_field_name("function")) == "PyTuple_GET_ITEM":
                args = n.child_by_field_name("arguments").named_children
                return len(args) == 2 and self.immutable_operand(args[0])
        if n.type == "subscript_expression":
            array = self.unwrap_operand(n.child_by_field_name("argument"))
            return (
                array.type == "field_expression"
                and self.text(array.child_by_field_name("field")) == "ob_item"
                and self.immutable_operand(array.child_by_field_name("argument"))
            )
        return False

    def uses(self, n):
        return tuple(
            sorted(
                {
                    self.text(x)
                    for x in walk(n)
                    if x.type == "identifier" and self.text(x) in self.slots
                }
            )
        )

    def simple(self, n, following):
        if n.start_byte in self.acquisitions:
            slot = self.acquisitions[n.start_byte]
            initializer = next(
                child.child_by_field_name("value")
                for child in n.named_children
                if child.type == "init_declarator"
                and name_of(child.child_by_field_name("declarator"), self.text) == slot
            )
            return self.add(
                Node("acquire", (following,), slot=slot, required=self.uses(initializer))
            )
        if n.type == "expression_statement" and len(n.named_children) == 1:
            expression = n.named_children[0]
            if (
                expression.type == "call_expression"
                and self.text(expression.child_by_field_name("function")) == "Py_DECREF"
            ):
                args = expression.child_by_field_name("arguments").named_children
                if len(args) != 1 or self.text(args[0]) not in self.slots:
                    raise Unsupported("Unmodeled DECREF target")
                return self.add(Node("release", (following,), slot=self.text(args[0])))
        return self.add(Node("normal", (following,), required=self.uses(n)))

    def local_scalar_index(self, loop, candidate):
        """Resolve an automatic scalar binding, rather than trusting its name.

        A callback can change a global/static counter without a visible write
        in this function. Its mask would not be an aggregate visit counter.
        """

        def binding(declaration):
            if declaration is None or declaration.type != "declaration":
                return None
            for child in declaration.named_children:
                declarator = child.child_by_field_name("declarator") or child
                if name_of(declarator, self.text) != candidate:
                    continue
                return (
                    declarator.type == "identifier"
                    and self.text(declaration.child_by_field_name("type"))
                    in {"Py_ssize_t", "int", "long"}
                    and not any(
                        n.type == "storage_class_specifier" for n in declaration.named_children
                    )
                )
            return None

        own = binding(loop.child_by_field_name("initializer"))
        if own is not None:
            return own
        current = loop
        while current.parent is not None and current != self.body:
            parent = current.parent
            if parent.type == "compound_statement":
                for sibling in reversed(parent.named_children):
                    if sibling.start_byte >= current.start_byte:
                        continue
                    found = binding(sibling)
                    if found is not None:
                        return found
            current = parent
        return candidate in self.scalar_parameters

    def lower(self, n, following):
        if n.type == "comment":
            return following
        if n.type == "compound_statement":
            cursor = following
            for child in reversed(n.named_children):
                cursor = self.lower(child, cursor)
            return cursor
        if n.type == "return_statement":
            return self.add(Node("exit", required=self.uses(n)))
        if n.type == "if_statement":
            condition = n.child_by_field_name("condition")
            yes = self.lower(n.child_by_field_name("consequence"), following)
            alternative = n.child_by_field_name("alternative")
            no = self.lower(alternative, following) if alternative else following
            compact = re.sub(r"\s+", "", self.text(condition)).strip("()")
            for slot in self.slots:
                if compact in {f"!{slot}", f"{slot}==NULL", f"NULL=={slot}"}:
                    return self.add(Node("null-branch", (yes, no), slot=slot))
                if compact in {slot, f"{slot}!=NULL", f"NULL!={slot}"}:
                    return self.add(Node("null-branch", (no, yes), slot=slot))
            return self.add(Node("branch", (yes, no), required=self.uses(condition)))
        if n.type == "else_clause":
            return self.lower(n.named_children[-1], following)
        if n.type in {"for_statement", "while_statement"}:
            body = n.child_by_field_name("body")
            if body.type != "compound_statement":
                raise Unsupported("Loop body must be braced")
            head = self.add(Node("normal"))
            update = n.child_by_field_name("update")
            back = self.simple(update, head) if update else head
            self.breaks.append(following)
            self.continues.append(back)
            contents = self.lower(body, back)
            self.breaks.pop()
            self.continues.pop()
            point = self.add(
                Node("normal", (contents,), anchor=body.start_byte + 1, poll_allowed=True)
            )
            index = None
            if (
                update is not None
                and update.type == "update_expression"
                and len(update.named_children) == 1
            ):
                child = update.named_children[0]
                if child.type == "identifier" and self.text(update) in {
                    self.text(child) + "++",
                    "++" + self.text(child),
                }:
                    candidate = self.text(child)
                    writes = [
                        x
                        for x in walk(body)
                        if (
                            x.type == "assignment_expression"
                            and self.text(x.child_by_field_name("left")) == candidate
                        )
                        or (
                            x.type == "update_expression"
                            and any(self.text(y) == candidate for y in x.named_children)
                        )
                    ]
                    shadows = [
                        x
                        for x in walk(body)
                        if x.type == "declaration"
                        and any(
                            name_of(y.child_by_field_name("declarator") or y, self.text)
                            == candidate
                            for y in x.named_children
                            if y.type in {"identifier", "init_declarator", "pointer_declarator"}
                        )
                    ]
                    # An enclosing loop can restart this index before the mask
                    # ever reaches its reporting phase, even in a one-site plan.
                    if (
                        not writes
                        and not shadows
                        and not self.breaks
                        and self.local_scalar_index(n, candidate)
                    ):
                        index = candidate
            self.loop_indices[point] = index
            condition = n.child_by_field_name("condition")
            self.nodes[head] = (
                Node("branch", (point, following), required=self.uses(condition))
                if condition
                else Node("normal", (point,))
            )
            initializer = n.child_by_field_name("initializer")
            return self.simple(initializer, head) if initializer else head
        if n.type == "break_statement":
            if not self.breaks:
                raise Unsupported("Unbound break")
            return self.add(Node("normal", (self.breaks[-1],)))
        if n.type == "continue_statement":
            if not self.continues:
                raise Unsupported("Unbound continue")
            return self.add(Node("normal", (self.continues[-1],)))
        if n.type not in {"declaration", "expression_statement"}:
            raise Unsupported("Unmodeled statement: " + n.type)
        return self.simple(n, following)

    def certificate(self, selected_points=None):
        if selected_points is None:
            result = plan(self.nodes, self.entry, self.slots)
        else:
            result = {
                "graph_sha256": digest(self.nodes),
                "selected_points": sorted(selected_points),
                "tracked_slots": self.slots,
                "lifetime_states": len(check_lifetimes(self.nodes, self.entry, self.slots)),
                "progress": verify_progress(self.nodes, self.entry, set(selected_points)),
            }
        result.update(
            {
                "function": self.function,
                "source_sha256": hashlib.sha256(self.raw).hexdigest(),
                "function_sha256": hashlib.sha256(
                    self.raw[self.fn.start_byte : self.fn.end_byte]
                ).hexdigest(),
                "entry_assumptions": [
                    "Caller permits reentry/quiescence and keeps object parameters alive",
                    "Tuple entrypoints receive an immutable tuple as their receiver",
                ],
                "trusted_api_contracts": sorted(self.APIS),
                "scope": "Local source lifetime and abstract cycle-progress checks; not arbitrary C verification or a wall-time/RSS bound",
            }
        )
        return result

    def edits(self, interval=1024, selected_points=None):
        if interval < 1 or interval > 1048576 or interval & (interval - 1):
            raise Unsupported("Interval must be a power of two, 1..1048576")
        cert = self.certificate(selected_points)
        points = cert["selected_points"]
        # Independently reset loop indices do not count aggregate candidate
        # visits in nested or sequential loops. Use one unsigned shared budget
        # for multi-point plans rather than claiming a false global bound.
        reused = {i: self.loop_indices[i] if len(points) == 1 else None for i in points}
        variable = "_qsbr_cut_budget"
        if variable.encode() in self.raw:
            raise Unsupported("Instrumentation variable already exists")
        edits = []
        if any(reused[i] is None for i in points):
            edits.append(
                (
                    self.body.start_byte + 1,
                    f"\n#ifdef Py_GIL_DISABLED\n    uint32_t {variable} = 0;\n#endif\n",
                )
            )
        for i in points:
            counter = "(size_t)" + reused[i] if reused[i] else "++" + variable
            code = f"\n#ifdef Py_GIL_DISABLED\n        if (({counter} & {interval - 1}u) == 0) {{\n            _PyThreadStateImpl *tstate = (_PyThreadStateImpl *)_PyThreadState_GET();\n            _Py_qsbr_quiescent_state(tstate->qsbr);\n        }}\n#endif\n"
            edits.append((self.nodes[i].anchor, code))
        cert.update(
            {
                "poll_interval_candidate_visits": interval,
                "maximum_abstract_steps_between_reports": interval
                * max(1, len(points))
                * cert["progress"]["maximum_abstract_steps_between_candidate_visits"],
                "insertion_offsets": [offset for offset, _ in edits],
                "reused_monotone_loop_indices": {str(i): reused[i] for i in points},
            }
        )
        return edits, cert
