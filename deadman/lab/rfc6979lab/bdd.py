"""bdd.py -- reduced ordered BDD backend for compressed canonical residuals.

A ``BDDManager`` stores a canonical reduced ordered binary decision diagram
with hash-consed nodes and complement edges.  The fixed variable order is the
elimination order; equality of roots is canonical equality for that order.

``solve_bdd`` performs the same exact bucket elimination as
``consolidation.solve`` -- conjoin all factors containing a variable, then
existentially quantify -- but keeps every intermediate residual as a BDD
instead of an uncompressed truth table.  The final result is checked against a
reconstructed model, so the backend is an independent implementation of the
same residual semantics.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

try:
    from .consolidation import (
        Relation,
        _coerce_relation,
        _component_order,
        _normalize_relation,
        _validate_order,
        cnf_factors,
        evaluate_relation,
        schedule_cost,
    )
except ImportError:
    from consolidation import (
        Relation,
        _coerce_relation,
        _component_order,
        _normalize_relation,
        _validate_order,
        cnf_factors,
        evaluate_relation,
        schedule_cost,
    )

_TERMINAL = 1 << 60


def _norm_edge(edge: int) -> int:
    return 0 if edge == -1 else edge


class BDDManager:
    """Canonical ROBDD manager with complement edges.

    Edges are signed integers: ``0`` is false, ``1`` is true, positive IDs
    >= 2 are nonterminal nodes, and ``-u`` denotes the complement of edge
    ``u``.  Every node is stored in complement-normalized form (low edge
    nonnegative), so a function has a unique edge for a fixed variable order.
    """

    def __init__(self, variables: Sequence[int] | None = None) -> None:
        self._variables: list[int] = []
        self._var_level: dict[int, int] = {}
        self._var_of_level: list[int] = []
        self._nodes: list[tuple[int, int, int] | None] = [None, None]
        self._unique: dict[tuple[int, int, int], int] = {}
        self._apply_cache: dict[tuple[str, int, int], int] = {}
        self._exists_cache: dict[tuple[int, int], int] = {}
        self._support_cache: dict[int, frozenset[int]] = {}
        self._relation_cache: dict[tuple[tuple[int, ...], int], int] = {}
        for var in variables or ():
            self.ensure_var(var)

    @property
    def variables(self) -> tuple[int, ...]:
        return tuple(self._variables)

    @property
    def node_count(self) -> int:
        return len(self._nodes) - 2

    def ensure_var(self, var: int) -> None:
        if var in self._var_level:
            return
        level = len(self._variables)
        self._variables.append(var)
        self._var_level[var] = level
        self._var_of_level.append(var)

    def level_of(self, var: int) -> int:
        if var not in self._var_level:
            self.ensure_var(var)
        return self._var_level[var]

    def _neg(self, edge: int) -> int:
        edge = _norm_edge(edge)
        if edge == 0:
            return 1
        if edge == 1:
            return 0
        return -edge

    def _level(self, edge: int) -> int:
        if edge == 0 or edge == 1:
            return _TERMINAL
        return self._nodes[abs(edge)][0]  # type: ignore[index]

    def mk(self, level: int, low: int, high: int) -> int:
        low, high = _norm_edge(low), _norm_edge(high)
        if low == high:
            return low
        if low > high:
            low = self._neg(low)
            high = self._neg(high)
            sign = -1
        else:
            sign = 1
        key = (level, low, high)
        uid = self._unique.get(key)
        if uid is None:
            uid = len(self._nodes)
            self._nodes.append(key)
            self._unique[key] = uid
        return sign * uid

    def var(self, var: int) -> int:
        return self.mk(self.level_of(var), 0, 1)

    def neg(self, root: int) -> int:
        return self._neg(root)

    def _cofactors(self, edge: int) -> tuple[int, int, int]:
        edge = _norm_edge(edge)
        if edge == 0 or edge == 1:
            return _TERMINAL, edge, edge
        level, low, high = self._nodes[abs(edge)]  # type: ignore[misc]
        if edge < 0:
            return level, self._neg(low), self._neg(high)
        return level, low, high

    def _apply(self, op: str, u: int, v: int) -> int:
        u, v = _norm_edge(u), _norm_edge(v)
        if u > v:
            u, v = v, u
        if op == "and":
            if u == 0 or v == 0:
                return 0
            if u == 1:
                return v
            if v == 1:
                return u
            if u == v:
                return u
            if v == self._neg(u):
                return 0
        elif op == "or":
            if u == 1 or v == 1:
                return 1
            if u == 0:
                return v
            if u == v:
                return u
            if v == self._neg(u):
                return 1
        elif op == "xor":
            if u == 0:
                return v
            if v == 0:
                return u
            if u == 1:
                return self._neg(v)
            if v == 1:
                return self._neg(u)
            if u == v:
                return 0
            if v == self._neg(u):
                return 1
        else:
            raise ValueError(f"unknown apply op {op}")

        key = (op, u, v)
        cached = self._apply_cache.get(key)
        if cached is not None:
            return cached

        lu, u0, u1 = self._cofactors(u)
        lv, v0, v1 = self._cofactors(v)
        top = min(lu, lv)
        if top == _TERMINAL:
            raise RuntimeError("terminal apply was not simplified")
        low = self._apply(op, u0 if lu == top else u, v0 if lv == top else v)
        high = self._apply(op, u1 if lu == top else u, v1 if lv == top else v)
        result = self.mk(top, low, high)
        self._apply_cache[key] = result
        return result

    def and_(self, u: int, v: int) -> int:
        return self._apply("and", u, v)

    def or_(self, u: int, v: int) -> int:
        return self._apply("or", u, v)

    def xor_(self, u: int, v: int) -> int:
        return self._apply("xor", u, v)

    def ite(self, condition: int, then_edge: int, else_edge: int) -> int:
        return self.or_(
            self.and_(condition, then_edge),
            self.and_(self.neg(condition), else_edge),
        )

    def exists_var(self, root: int, var: int) -> int:
        target = self.level_of(var)
        key = (root, target)
        cached = self._exists_cache.get(key)
        if cached is not None:
            return cached

        def rec(edge: int) -> int:
            edge = _norm_edge(edge)
            if edge == 0 or edge == 1:
                return edge
            level, low, high = self._cofactors(edge)
            if level > target:
                return edge
            if level == target:
                return self.or_(rec(low), rec(high))
            return self.mk(level, rec(low), rec(high))

        result = rec(root)
        self._exists_cache[key] = result
        return result

    def support_levels(self, root: int) -> frozenset[int]:
        edge = abs(root)
        if edge <= 1:
            return frozenset()
        cached = self._support_cache.get(edge)
        if cached is not None:
            return cached
        level, low, high = self._nodes[edge]  # type: ignore[misc]
        out = {level} | self.support_levels(low) | self.support_levels(high)
        result = frozenset(out)
        self._support_cache[edge] = result
        return result

    def support_vars(self, root: int) -> frozenset[int]:
        return frozenset(self._var_of_level[level] for level in self.support_levels(root))

    def evaluate(self, root: int, model: dict[int, bool]) -> bool:
        edge = _norm_edge(root)
        if edge == 0:
            return False
        if edge == 1:
            return True
        if edge < 0:
            return not self.evaluate(-edge, model)
        level, low, high = self._nodes[edge]  # type: ignore[misc]
        var = self._var_of_level[level]
        return self.evaluate(high if model.get(var, False) else low, model)

    def model(self, root: int) -> dict[int, bool] | None:
        if root == 0:
            return None
        if root == 1:
            return {}
        result: dict[int, bool] = {}

        def rec(edge: int) -> bool:
            edge = _norm_edge(edge)
            if edge == 0:
                return False
            if edge == 1:
                return True
            c = self._cofactors(edge)
            level, low, high = c
            var = self._var_of_level[level]
            if low != 0:
                result[var] = False
                return rec(low)
            result[var] = True
            return rec(high)

        if not rec(root):
            return None
        return result

    def from_relation(self, relation: Relation) -> int:
        relation = _normalize_relation(relation)
        if relation.is_false:
            return 0
        if relation.is_true:
            return 1
        key = (relation.scope, relation.table)
        cached = self._relation_cache.get(key)
        if cached is not None:
            return cached
        for var in relation.scope:
            self.ensure_var(var)
        scope = relation.scope
        pos = min(range(len(scope)), key=lambda i: self.level_of(scope[i]))
        var = scope[pos]
        level = self.level_of(var)
        rest = scope[:pos] + scope[pos + 1:]
        old_positions = [j for j in range(len(scope)) if j != pos]
        low_table = 0
        high_table = 0
        for index in range(1 << len(rest)):
            base = 0
            for j, old_pos in enumerate(old_positions):
                if (index >> j) & 1:
                    base |= 1 << old_pos
            if (relation.table >> base) & 1:
                low_table |= 1 << index
            if (relation.table >> (base | (1 << pos))) & 1:
                high_table |= 1 << index
        low = self.from_relation(Relation(rest, low_table))
        high = self.from_relation(Relation(rest, high_table))
        root = self.mk(level, low, high)
        self._relation_cache[key] = root
        return root

    def from_literal(self, literal: int) -> int:
        """Build a BDD edge directly from a 1-based DIMACS literal."""

        literal = int(literal)
        if literal == 0:
            raise ValueError("literal 0 is not a variable")
        root = self.var(abs(literal) - 1)
        return root if literal > 0 else self.neg(root)

    def from_clause(self, clause: Sequence[int]) -> int:
        """Build a clause BDD directly, without a truth-table intermediate."""

        root = 0
        for literal in clause:
            root = self.or_(root, self.from_literal(int(literal)))
            if root == 1:
                break
        return root

    def from_cnf(self, nvars: int, clauses: Iterable[Sequence[int]]) -> tuple[int, ...]:
        """Build clause roots directly from a CNF."""

        roots = []
        for clause in clauses:
            for literal in clause:
                variable = abs(int(literal)) - 1
                if int(literal) == 0 or variable >= nvars:
                    raise ValueError(f"literal {literal} is outside nvars={nvars}")
            roots.append(self.from_clause(clause))
        return tuple(roots)

    def from_circuit(self, circuit) -> tuple[int, ...]:
        """Build gate-definition and assertion roots directly from a Circuit."""

        return self.from_specs(circuit.specs)

    def from_specs(self, specs: Iterable[tuple]) -> tuple[int, ...]:
        """Build gate-definition and assertion roots directly from specs."""

        roots: list[int] = []
        for spec in specs:
            kind = spec[0]
            if kind == "assert":
                roots.append(self.from_literal(spec[1]))
                continue
            if kind != "gate":
                raise ValueError(f"unknown circuit spec {kind!r}")
            _, op, out, args = spec
            args_roots = [self.from_literal(literal) for literal in args]
            if op == "and":
                value = self.and_(args_roots[0], args_roots[1])
            elif op == "or":
                value = self.or_(args_roots[0], args_roots[1])
            elif op == "xor":
                value = self.xor_(args_roots[0], args_roots[1])
            elif op == "ite":
                value = self.ite(args_roots[0], args_roots[1], args_roots[2])
            else:
                raise ValueError(f"unknown gate op {op!r}")
            out_root = self.from_literal(out)
            roots.append(self.ite(out_root, value, self.neg(value)))
        return tuple(roots)


@dataclass(frozen=True)
class BDDStep:
    """One replayable BDD bucket-elimination step.

    All root IDs refer to the manager whose variable order is trace.order.
    ``op == 'and'`` conjoins inputs; ``op == 'elim'`` conjoins inputs and then
    existentially eliminates ``var``.
    """

    op: str
    inputs: tuple[int, ...]
    var: int | None
    output: int


@dataclass(frozen=True)
class BDDProofTrace:
    order: tuple[int, ...]
    inputs: tuple[Relation, ...]
    input_roots: tuple[int, ...]
    steps: tuple[BDDStep, ...]
    result_root: int
    nvars: int
    model: tuple[bool, ...] | None
    sat: bool
    clause_inputs: tuple[tuple[int, ...], ...] | None = None
    circuit_specs: tuple[tuple, ...] | None = None


@dataclass(frozen=True)
class BDDSolveResult:
    """Solve outcome; ``width`` is the maximum support of any materialized BDD
    (input roots and derived residuals), matching the table backend's scope
    maximum; ``node_count`` is the number of distinct manager nodes."""

    sat: bool
    model: tuple[bool, ...] | None
    width: int
    order: tuple[int, ...]
    nvars: int
    n_factors: int
    n_steps: int
    node_count: int
    trace: BDDProofTrace
    step_widths: tuple[int, ...]
    schedule_cost: int


def _and_roots(manager: BDDManager, roots: Sequence[int]) -> int:
    out = 1
    for root in roots:
        out = manager.and_(out, root)
    return out


def verify_bdd_trace(
    trace: BDDProofTrace,
    factors: Sequence[Relation | tuple[Sequence[int], int]] | None = None,
) -> bool:
    """Replay a BDD trace in a fresh manager and check its model."""

    try:
        if not isinstance(trace, BDDProofTrace):
            return False
        if not isinstance(trace.order, tuple) or len(set(trace.order)) != len(trace.order):
            return False
        if not isinstance(trace.inputs, tuple) or not all(
            isinstance(rel, Relation) for rel in trace.inputs
        ):
            return False
        if not isinstance(trace.input_roots, tuple) or not isinstance(trace.steps, tuple):
            return False
        if not isinstance(trace.nvars, int) or trace.nvars < 0:
            return False

        inputs = [_normalize_relation(rel) for rel in trace.inputs]
        if factors is not None:
            expected = sorted(
                (rel.scope, rel.table)
                for rel in (
                    _normalize_relation(_coerce_relation(factor)) for factor in factors
                )
            )
            got = sorted((rel.scope, rel.table) for rel in inputs)
            if expected != got:
                return False

        manager = BDDManager(trace.order)
        if trace.clause_inputs is not None:
            clauses = trace.clause_inputs
            if not isinstance(clauses, tuple) or len(clauses) != len(inputs):
                return False
            clause_relations = [_normalize_relation(rel) for rel in cnf_factors(trace.nvars, clauses)]
            if clause_relations != inputs:
                return False
            roots = tuple(manager.from_cnf(trace.nvars, clauses))
        elif trace.circuit_specs is not None:
            specs = trace.circuit_specs
            if not isinstance(specs, tuple):
                return False
            roots = tuple(manager.from_specs(specs))
            expected_roots = tuple(manager.from_relation(rel) for rel in inputs)
            if roots != expected_roots:
                return False
        else:
            roots = tuple(manager.from_relation(rel) for rel in inputs)
        if roots != trace.input_roots:
            return False
        known = set(roots)
        for step in trace.steps:
            if not isinstance(step, BDDStep):
                return False
            if not isinstance(step.inputs, tuple) or any(root not in known for root in step.inputs):
                return False
            inputs_root = _and_roots(manager, step.inputs)
            if step.op == "and":
                if step.var is not None:
                    return False
                derived = inputs_root
            elif step.op == "elim":
                if step.var is None or step.var not in manager._var_level:
                    return False
                derived = manager.exists_var(inputs_root, step.var)
            else:
                return False
            if derived != step.output:
                return False
            known.add(derived)

        if not trace.steps or trace.steps[-1].output != trace.result_root:
            return False
        if trace.result_root not in (0, 1):
            return False
        if bool(trace.result_root) != bool(trace.sat):
            return False

        if trace.sat:
            if trace.model is None or len(trace.model) != trace.nvars:
                return False
            if any(not isinstance(v, bool) for v in trace.model):
                return False
            for rel in inputs:
                if any(v >= trace.nvars for v in rel.scope):
                    return False
                if not evaluate_relation(rel, trace.model):
                    return False
        else:
            if trace.model is not None:
                return False
        return True
    except (TypeError, ValueError, IndexError, KeyError, AttributeError):
        return False


def _tuplify(value):
    if isinstance(value, list):
        return tuple(_tuplify(item) for item in value)
    if isinstance(value, dict):
        return {key: _tuplify(item) for key, item in value.items()}
    return value


def bdd_trace_to_dict(trace: BDDProofTrace) -> dict:
    """Serialize a BDD proof trace to a JSON-compatible dictionary."""

    return {
        "version": 1,
        "kind": "bdd",
        "order": list(trace.order),
        "inputs": [{"scope": list(rel.scope), "table": rel.table} for rel in trace.inputs],
        "input_roots": list(trace.input_roots),
        "steps": [
            {
                "op": step.op,
                "inputs": list(step.inputs),
                "var": step.var,
                "output": step.output,
            }
            for step in trace.steps
        ],
        "result_root": trace.result_root,
        "nvars": trace.nvars,
        "model": None if trace.model is None else list(trace.model),
        "sat": trace.sat,
        "clause_inputs": None
        if trace.clause_inputs is None
        else [list(clause) for clause in trace.clause_inputs],
        "circuit_specs": None
        if trace.circuit_specs is None
        else _tuplify(trace.circuit_specs),
    }


def bdd_trace_from_dict(data: dict) -> BDDProofTrace:
    """Deserialize a BDD proof trace from a JSON-compatible dictionary."""

    if data.get("kind") != "bdd" or data.get("version") != 1:
        raise ValueError("not a version-1 BDD proof trace")
    inputs = tuple(
        Relation(tuple(int(v) for v in item["scope"]), int(item["table"]))
        for item in data["inputs"]
    )
    steps = tuple(
        BDDStep(
            str(item["op"]),
            tuple(int(v) for v in item["inputs"]),
            None if item.get("var") is None else int(item["var"]),
            int(item["output"]),
        )
        for item in data["steps"]
    )
    clause_inputs = data.get("clause_inputs")
    if clause_inputs is not None:
        clause_inputs = tuple(tuple(int(v) for v in clause) for clause in clause_inputs)
    circuit_specs = data.get("circuit_specs")
    if circuit_specs is not None:
        circuit_specs = tuple(_tuplify(spec) for spec in circuit_specs)
    model = None if data.get("model") is None else tuple(bool(v) for v in data["model"])
    return BDDProofTrace(
        order=tuple(int(v) for v in data["order"]),
        inputs=inputs,
        input_roots=tuple(int(v) for v in data["input_roots"]),
        steps=steps,
        result_root=int(data["result_root"]),
        nvars=int(data["nvars"]),
        model=model,
        sat=bool(data["sat"]),
        clause_inputs=clause_inputs,
        circuit_specs=circuit_specs,
    )


def _solve_bdd_roots(
    manager: BDDManager,
    roots: Sequence[int],
    relations: Sequence[Relation],
    order: Sequence[int],
    nvars: int,
    *,
    clause_inputs: tuple[tuple[int, ...], ...] | None = None,
    circuit_specs: tuple[tuple, ...] | None = None,
    verify: bool = True,
) -> BDDSolveResult:
    roots = [int(root) for root in roots]
    active: list[tuple[int, set[int]]] = [
        (root, set(manager.support_vars(root))) for root in roots
    ]
    trace_steps: list[BDDStep] = []
    step_widths: list[int] = []
    width = max((len(scope) for _, scope in active), default=0)
    for var in order:
        idxs = [i for i, (root, scope) in enumerate(active) if var in scope]
        if not idxs:
            continue
        input_roots = tuple(active[i][0] for i in idxs)
        combined = _and_roots(manager, input_roots)
        out = manager.exists_var(combined, var)
        out_scope = set(manager.support_vars(out))
        width = max(width, len(out_scope))
        step_widths.append(len(out_scope))
        trace_steps.append(BDDStep("elim", input_roots, var, out))
        chosen = set(idxs)
        active = [pair for i, pair in enumerate(active) if i not in chosen]
        active.append((out, out_scope))

    if any(scope for _, scope in active):
        raise RuntimeError("BDD elimination left non-constant factors")
    final_inputs = tuple(root for root, _ in active)
    final = _and_roots(manager, final_inputs)
    if final not in (0, 1):
        raise RuntimeError("BDD final relation is not a terminal")
    trace_steps.append(BDDStep("and", final_inputs, None, final))

    sat = final == 1
    if sat:
        all_root = _and_roots(manager, roots)
        bdd_model = manager.model(all_root)
        if bdd_model is None:
            raise RuntimeError("saturated BDD has no model")
        model_list = [False] * nvars
        for var, value in bdd_model.items():
            if var >= nvars:
                raise RuntimeError("BDD model mentions an out-of-range variable")
            model_list[var] = value
        model = tuple(model_list)
        if not all(evaluate_relation(rel, model) for rel in relations):
            raise RuntimeError("BDD model does not satisfy the input factors")
    else:
        model = None

    trace = BDDProofTrace(
        order=tuple(order),
        inputs=tuple(relations),
        input_roots=tuple(roots),
        steps=tuple(trace_steps),
        result_root=final,
        nvars=nvars,
        model=model,
        sat=sat,
        clause_inputs=clause_inputs,
        circuit_specs=circuit_specs,
    )
    if verify and not verify_bdd_trace(trace, relations):
        raise RuntimeError("internal error: BDD trace failed verification")

    return BDDSolveResult(
        sat=sat,
        model=model,
        width=width,
        order=tuple(order),
        nvars=nvars,
        n_factors=len(relations),
        n_steps=len(trace_steps),
        node_count=manager.node_count,
        trace=trace,
        step_widths=tuple(step_widths),
        schedule_cost=schedule_cost(step_widths),
    )


def solve_bdd(
    factors: Iterable[Relation | tuple[Sequence[int], int]],
    nvars: int | None = None,
    order: Sequence[int] | None = None,
    method: str = "minfill",
    verify: bool = True,
) -> BDDSolveResult:
    """Solve a factor system by exact BDD bucket elimination."""

    relations = [_normalize_relation(_coerce_relation(f)) for f in factors]
    relevant = sorted({v for rel in relations for v in rel.scope})
    max_var = max(relevant) + 1 if relevant else 0
    if nvars is None:
        nvars = max_var
    if nvars < max_var:
        raise ValueError("nvars is smaller than the largest variable in the factors")
    if order is None:
        order = _component_order(relations, None, method)
    else:
        order = _validate_order(order, set(relevant))

    manager = BDDManager(order)
    roots = [manager.from_relation(rel) for rel in relations]
    return _solve_bdd_roots(manager, roots, relations, order, nvars, verify=verify)


def solve_bdd_cnf(
    nvars: int,
    clauses: Iterable[Sequence[int]],
    order: Sequence[int] | None = None,
    method: str = "minfill",
    verify: bool = True,
) -> BDDSolveResult:
    """Solve a CNF using direct clause-to-BDD construction."""

    clause_list = tuple(tuple(int(literal) for literal in clause) for clause in clauses)
    relations = [_normalize_relation(rel) for rel in cnf_factors(nvars, clause_list)]
    relevant = sorted({v for rel in relations for v in rel.scope})
    max_var = max(relevant) + 1 if relevant else 0
    if nvars < max_var:
        raise ValueError("nvars is smaller than the largest variable in the clauses")
    if order is None:
        order = _component_order(relations, None, method)
    else:
        order = _validate_order(order, set(relevant))

    manager = BDDManager(order)
    roots = list(manager.from_cnf(nvars, clause_list))
    return _solve_bdd_roots(
        manager,
        roots,
        relations,
        order,
        nvars,
        clause_inputs=clause_list,
        verify=verify,
    )


def solve_bdd_circuit(
    circuit,
    order: Sequence[int] | None = None,
    method: str = "minfill",
    verify: bool = True,
) -> BDDSolveResult:
    """Solve a Circuit using direct gate-definition BDD construction."""

    relations = [_normalize_relation(rel) for rel in circuit.factors]
    relevant = sorted({v for rel in relations for v in rel.scope})
    if order is None:
        order = _component_order(relations, None, method)
    else:
        order = _validate_order(order, set(relevant))
    manager = BDDManager(order)
    roots = list(manager.from_circuit(circuit))
    return _solve_bdd_roots(
        manager,
        roots,
        relations,
        order,
        circuit.nvars,
        circuit_specs=circuit.specs,
        verify=verify,
    )
