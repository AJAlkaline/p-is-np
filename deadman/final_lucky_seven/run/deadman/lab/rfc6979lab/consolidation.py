"""consolidation.py -- exact constraint factoring/consolidation.

The theorem implemented here is deliberately small and exact.

Let a *component* be a Boolean relation ``R(b, w)`` between a visible boundary
``b`` and internal variables ``w``.  Its *residual* is

    Res(R)(b)  ==  exists w, R(b, w).

Replacing a component by its residual inside any context C(b) preserves the
closed solution set:

    exists b w, C(b) and R(b, w)   <=>   exists b, C(b) and Res(R)(b).

If two components have independent internals, the existential factors out of
their conjunction.  Components that share an interface are consolidated by
eliminating the interface; the resulting relation is again an exact residual.
This is the semantic core of "constraint factoring / consolidation".  The open
complexity statement E1 is whether the target verifier has a polynomial-width
elimination order; that is *not* proved here.

Implementation choices
----------------------
* Relations are finite truth tables in canonical minimal-support scope order.
  Equal residuals therefore have identical keys and are hash-consed in a
  ``RelationStore`` (a truth-table normal form, without BDD compression).
* Independent factors are partitioned by connected components of the primal
  graph before their component-local elimination orders are chosen.
* The solver is exact bucket elimination in a min-fill order.  A bucket is the
  conjunction of all factors containing the eliminated variable; the derived
  factor is its existential projection.  Intermediate scope size is the
  elimination width.
* Every solve emits a ``ProofTrace``.  ``verify_trace`` replays the canonical
  relations and checks a SAT witness; a UNSAT result is certified by the final
  constant-0 relation.  The trace is independent of the chosen heuristic once
  it has been written down.

The companion Lean file ``deadman/proof/Consolidation.lean`` proves the
context-equivalence/factoring core.  This module implements it and adds the
truth-table canonicalization, width measurement and checkable trace.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Sequence


@dataclass(frozen=True)
class Relation:
    """A Boolean relation on ``scope``; bit ``i`` is the assignment ``i``.

    Variable values in assignment ``i`` are read LSB-first in ``scope`` order.
    ``scope`` must be sorted and duplicate-free.  The constants are represented
    canonically as ``Relation((), 0)`` and ``Relation((), 1)``.
    """

    scope: tuple[int, ...]
    table: int

    def __post_init__(self) -> None:
        if tuple(sorted(set(self.scope))) != self.scope:
            raise ValueError("scope must be sorted and duplicate-free")
        if any(v < 0 for v in self.scope):
            raise ValueError("variables must be non-negative")
        if self.table < 0 or self.table >= (1 << (1 << len(self.scope))):
            raise ValueError("table does not fit the scope")

    @property
    def arity(self) -> int:
        return len(self.scope)

    @property
    def is_false(self) -> bool:
        return self.scope == () and self.table == 0

    @property
    def is_true(self) -> bool:
        return self.scope == () and self.table == 1

    def evaluate(self, model: Sequence[bool]) -> bool:
        return evaluate_relation(self, model)


def _minimize_scope(scope: tuple[int, ...], table: int) -> tuple[tuple[int, ...], int]:
    """Remove variables on which the relation's truth table does not depend."""

    scope = list(scope)
    while scope:
        removed = False
        for pos in range(len(scope)):
            rest = scope[:pos] + scope[pos + 1:]
            old_positions = [j for j in range(len(scope)) if j != pos]
            new_table = 0
            independent = True
            for index in range(1 << len(rest)):
                base = 0
                for j, old_pos in enumerate(old_positions):
                    if (index >> j) & 1:
                        base |= 1 << old_pos
                bit0 = (table >> base) & 1
                bit1 = (table >> (base | (1 << pos))) & 1
                if bit0 != bit1:
                    independent = False
                    break
                if bit0:
                    new_table |= 1 << index
            if independent:
                scope = rest
                table = new_table
                removed = True
                break
        if not removed:
            break
    return tuple(scope), table


_CANONICAL_CACHE: dict[tuple[tuple[int, ...], int], Relation] = {}


def _canonical(scope: Iterable[int], table: int) -> Relation:
    """Canonicalize a relation, memoizing the canonical residual by (scope, table)."""

    scope = tuple(sorted(set(scope)))
    table = int(table)
    if table == 0:
        return Relation((), 0)
    if table == (1 << (1 << len(scope))) - 1:
        return Relation((), 1)
    key = (scope, table)
    cached = _CANONICAL_CACHE.get(key)
    if cached is not None:
        return cached
    scope, table = _minimize_scope(scope, table)
    if table == 0:
        result = Relation((), 0)
    elif table == (1 << (1 << len(scope))) - 1:
        result = Relation((), 1)
    else:
        result = Relation(scope, table)
    _CANONICAL_CACHE[key] = result
    return result


def _normalize_relation(relation: Relation) -> Relation:
    return _canonical(relation.scope, relation.table)


TRUE = Relation((), 1)
FALSE = Relation((), 0)


def table_cost(width: int) -> int:
    """Number of bits in a complete truth table on ``width`` variables."""

    if width < 0:
        raise ValueError("width must be non-negative")
    return 1 << width


def projection_cost(width: int) -> int:
    """Input-extension cost of one projection step at ``width`` boundary bits."""

    if width < 0:
        raise ValueError("width must be non-negative")
    return 2 << width


def schedule_cost(widths: Iterable[int]) -> int:
    """Total projection cost for a sequence of intermediate widths."""

    return sum(projection_cost(width) for width in widths)


def _coerce_relation(factor: Relation | tuple[Sequence[int], int]) -> Relation:
    if isinstance(factor, Relation):
        return factor
    scope, table = factor
    return Relation(tuple(scope), int(table))


class RelationStore:
    """Hash-consing store for canonical residuals."""

    def __init__(self) -> None:
        self._ids: dict[tuple[tuple[int, ...], int], int] = {}
        self._relations: list[Relation] = []

    def intern(self, relation: Relation) -> int:
        key = (relation.scope, relation.table)
        rid = self._ids.get(key)
        if rid is None:
            rid = len(self._relations)
            self._relations.append(relation)
            self._ids[key] = rid
        return rid

    def __getitem__(self, rid: int) -> Relation:
        return self._relations[rid]

    def __len__(self) -> int:
        return len(self._relations)

    @property
    def relations(self) -> tuple[Relation, ...]:
        return tuple(self._relations)


def evaluate_relation(relation: Relation, model: Sequence[bool]) -> bool:
    if not relation.scope:
        return bool(relation.table & 1)
    index = 0
    for j, var in enumerate(relation.scope):
        if var >= len(model):
            raise ValueError(f"model does not assign variable {var}")
        if model[var]:
            index |= 1 << j
    return bool((relation.table >> index) & 1)


def factor_relation(scope: Iterable[int], predicate: Callable[[dict[int, bool]], bool]) -> Relation:
    """Build a relation from a predicate on an assignment dictionary."""

    scope = tuple(sorted(set(scope)))
    table = 0
    for index in range(1 << len(scope)):
        assignment = {var: bool((index >> j) & 1) for j, var in enumerate(scope)}
        if predicate(assignment):
            table |= 1 << index
    return _canonical(scope, table)


def and_relation(a: Relation, b: Relation) -> Relation:
    if a.is_false or b.is_false:
        return FALSE
    if a.is_true:
        return b
    if b.is_true:
        return a
    scope = tuple(sorted(set(a.scope) | set(b.scope)))
    union_pos = {var: j for j, var in enumerate(scope)}
    a_pos = tuple(union_pos[var] for var in a.scope)
    b_pos = tuple(union_pos[var] for var in b.scope)
    table = 0
    for index in range(1 << len(scope)):
        ai = 0
        for j, p in enumerate(a_pos):
            ai |= ((index >> p) & 1) << j
        if not ((a.table >> ai) & 1):
            continue
        bi = 0
        for j, p in enumerate(b_pos):
            bi |= ((index >> p) & 1) << j
        if (b.table >> bi) & 1:
            table |= 1 << index
    return _canonical(scope, table)


def and_many(relations: Iterable[Relation]) -> Relation:
    out = TRUE
    for relation in relations:
        out = and_relation(out, relation)
        if out.is_false:
            return FALSE
    return out


def exists_relation(relation: Relation, var: int) -> Relation:
    """Existentially quantify ``var`` out of ``relation``."""

    if var not in relation.scope:
        return _normalize_relation(relation)
    out_scope = tuple(v for v in relation.scope if v != var)
    if relation.is_true:
        return TRUE
    if relation.is_false:
        return FALSE
    pos = {v: j for j, v in enumerate(relation.scope)}
    out_pos = tuple(pos[v] for v in out_scope)
    eliminated_bit = 1 << pos[var]
    table = 0
    for index in range(1 << len(out_scope)):
        base = 0
        for j, p in enumerate(out_pos):
            base |= ((index >> j) & 1) << p
        if ((relation.table >> base) & 1) or ((relation.table >> (base | eliminated_bit)) & 1):
            table |= 1 << index
    return _canonical(out_scope, table)


def choose_order(
    factors: Iterable[Relation],
    variables: Iterable[int] | None = None,
    method: str = "minfill",
) -> tuple[int, ...]:
    """Choose an elimination order using min-fill or min-degree.

    ``variables`` selects the subset to eliminate.  Variables outside that
    subset (for example a boundary) remain as neighbours while the order is
    chosen, so interface costs are visible to the heuristic.
    """

    factors = list(factors)
    all_vars = sorted({v for rel in factors for v in rel.scope})
    if variables is None:
        selected = set(all_vars)
    else:
        selected = set(variables)
        if not selected <= set(all_vars):
            unknown = sorted(selected - set(all_vars))
            raise ValueError(f"order variables not present in factors: {unknown}")
    if method not in ("minfill", "mindegree"):
        raise ValueError("method must be 'minfill' or 'mindegree'")

    adj: dict[int, set[int]] = {v: set() for v in all_vars}
    for rel in factors:
        for i, v in enumerate(rel.scope):
            for u in rel.scope[i + 1:]:
                adj[v].add(u)
                adj[u].add(v)

    remaining = set(selected)
    order: list[int] = []
    while remaining:
        def score(v: int) -> tuple[int, int, int]:
            neighbours = adj[v] - {v}
            missing = 0
            nb = list(neighbours)
            for i, u in enumerate(nb):
                for w in nb[i + 1:]:
                    if w not in adj[u]:
                        missing += 1
            if method == "minfill":
                return (missing, len(neighbours), v)
            return (len(neighbours), missing, v)

        v = min(remaining, key=score)
        neighbours = adj[v] - {v}
        for u in neighbours:
            adj[u].update(neighbours - {u})
            adj[u].discard(v)
        for u in neighbours:
            adj[u].discard(v)
        adj[v] = set()
        remaining.remove(v)
        order.append(v)
    return tuple(order)


def factor_components(
    factors: Iterable[Relation | tuple[Sequence[int], int]],
) -> tuple[tuple[Relation, ...], ...]:
    """Partition factors by connected components of the primal graph.

    Non-constant factors are grouped when they share a variable; constant
    factors (after canonicalization) are returned together as a final group.
    Components are ordered deterministically by their smallest variable.
    """

    relations = [_normalize_relation(_coerce_relation(f)) for f in factors]
    parent: dict[int, int] = {}

    def find(v: int) -> int:
        root = parent.setdefault(v, v)
        while root != parent[root]:
            root = parent[root]
        while parent[v] != root:
            parent[v], v = root, parent[v]
        return root

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for rel in relations:
        for v in rel.scope:
            find(v)
        for v in rel.scope[1:]:
            union(rel.scope[0], v)

    groups: dict[int, list[Relation]] = {}
    constants: list[Relation] = []
    for rel in relations:
        if rel.scope:
            groups.setdefault(find(rel.scope[0]), []).append(rel)
        else:
            constants.append(rel)

    result = [tuple(groups[root]) for root in sorted(groups)]
    if constants:
        result.append(tuple(constants))
    return tuple(result)


def _component_order(
    relations: Sequence[Relation],
    internal: set[int] | None,
    method: str,
) -> tuple[int, ...]:
    order: list[int] = []
    for group in factor_components(relations):
        group_vars = sorted({v for rel in group for v in rel.scope})
        wanted = [v for v in group_vars if internal is None or v in internal]
        if wanted:
            order.extend(choose_order(group, wanted, method=method))
    return tuple(order)


def _validate_order(order: Sequence[int], relevant: set[int]) -> tuple[int, ...]:
    order = tuple(order)
    if len(set(order)) != len(order):
        raise ValueError("order contains duplicate variables")
    if set(order) != relevant:
        raise ValueError("order must contain exactly the relevant variables")
    return order


@dataclass(frozen=True)
class Step:
    """One replayable derivation step.

    ``op == 'and'`` conjoins its inputs (no elimination).  ``op == 'elim'``
    conjoins its inputs and then exists-quantifies ``var``.  Input and output
    indices refer to ``ProofTrace.relations``.
    """

    op: str
    inputs: tuple[int, ...]
    var: int | None
    output: int


@dataclass(frozen=True)
class ProofTrace:
    """Replayable table solve trace.

    ``clause_inputs``/``circuit_specs`` optionally record the raw problem
    source (DIMACS clauses / circuit specs) so the trace is replayable from
    the source alone, mirroring ``BDDProofTrace``.
    """

    relations: tuple[Relation, ...]
    input_ids: tuple[int, ...]
    steps: tuple[Step, ...]
    result_id: int
    order: tuple[int, ...]
    nvars: int
    model: tuple[bool, ...] | None
    sat: bool
    clause_inputs: tuple[tuple[int, ...], ...] | None = None
    circuit_specs: tuple[tuple, ...] | None = None


@dataclass(frozen=True)
class ResidualTrace:
    """Replayable residual-consolidation trace with its measured schedule."""

    relations: tuple[Relation, ...]
    input_ids: tuple[int, ...]
    steps: tuple[Step, ...]
    result_id: int
    order: tuple[int, ...]
    step_widths: tuple[int, ...]
    schedule_cost: int


@dataclass(frozen=True)
class ConsolidateResult:
    relation: Relation
    trace: ResidualTrace


@dataclass(frozen=True)
class SolveResult:
    """Solve outcome; ``width`` is the maximum scope of any materialized
    relation (input factors and derived residuals), matching the BDD
    backend's support maximum; ``step_widths`` are derived-relation scopes and
    ``schedule_cost`` their projection cost."""

    sat: bool
    model: tuple[bool, ...] | None
    width: int
    order: tuple[int, ...]
    trace: ProofTrace
    nvars: int
    n_factors: int
    n_steps: int
    step_widths: tuple[int, ...]
    schedule_cost: int


def _eliminate(
    store: RelationStore,
    active: list[tuple[int, Relation]],
    order: Sequence[int],
    steps: list[Step],
) -> list[tuple[int, Relation]]:
    # Bucket elimination: one index per variable, each factor registered under
    # every variable of its scope.  Identical steps and deps order to the
    # linear scan (insertion order of the active entries), but linear index
    # work instead of O(V * |active|) scanning.
    entries: dict[int, tuple[int, Relation]] = {}
    buckets: dict[int, list[int]] = {}
    counter = 0
    for rid, rel in active:
        entries[counter] = (rid, rel)
        for v in rel.scope:
            buckets.setdefault(v, []).append(counter)
        counter += 1
    for var in order:
        bucket = buckets.get(var)
        if not bucket:
            continue
        idxs = [e for e in bucket if e in entries]
        if not idxs:
            continue
        deps = tuple(entries[e][0] for e in idxs)
        combined = and_many(entries[e][1] for e in idxs)
        out = exists_relation(combined, var)
        out_id = store.intern(out)
        steps.append(Step("elim", deps, var, out_id))
        for e in idxs:
            del entries[e]
        entries[counter] = (out_id, out)
        for v in out.scope:
            buckets.setdefault(v, []).append(counter)
        counter += 1
    return list(entries.values())


def _reconstruct_model(
    trace: ProofTrace,
    relations: Sequence[Relation],
    nvars: int,
) -> tuple[bool, ...]:
    model = [False] * nvars
    for step in reversed(trace.steps):
        if step.op != "elim":
            continue
        var = step.var
        assert var is not None
        combined = and_many(relations[i] for i in step.inputs)
        if var not in combined.scope:
            continue
        found = False
        for value in (False, True):
            model[var] = value
            if evaluate_relation(combined, model):
                found = True
                break
        if not found:
            raise RuntimeError(f"no extension for eliminated variable {var}")
    return tuple(model)


def solve(
    factors: Iterable[Relation | tuple[Sequence[int], int]],
    nvars: int | None = None,
    order: Sequence[int] | None = None,
    method: str = "minfill",
    verify: bool = True,
    clause_inputs: Sequence[Sequence[int]] | None = None,
    circuit_specs: Sequence[tuple] | None = None,
) -> SolveResult:
    """Solve a factor system by exact residual consolidation.

    ``clause_inputs``/``circuit_specs`` optionally record the raw source in
    the emitted trace so it stays replayable from the source alone.
    """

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

    store = RelationStore()
    input_ids = [store.intern(rel) for rel in relations]
    active = [(rid, store[rid]) for rid in input_ids]
    steps: list[Step] = []
    active = _eliminate(store, active, order, steps)

    if any(rel.scope for _, rel in active):
        raise RuntimeError("elimination left non-constant factors")
    final_inputs = tuple(rid for rid, _ in active)
    final_relation = and_many(store[rid] for rid in final_inputs)
    final_id = store.intern(final_relation)
    steps.append(Step("and", final_inputs, None, final_id))

    sat = final_relation.is_true
    if sat:
        model = _reconstruct_model(
            ProofTrace(
                relations=store.relations,
                input_ids=tuple(input_ids),
                steps=tuple(steps),
                result_id=final_id,
                order=tuple(order),
                nvars=nvars,
                model=None,
                sat=True,
                clause_inputs=None if clause_inputs is None else tuple(
                    tuple(int(lit) for lit in clause) for clause in clause_inputs
                ),
                circuit_specs=None if circuit_specs is None else tuple(circuit_specs),
            ),
            store.relations,
            nvars,
        )
        if not all(evaluate_relation(rel, model) for rel in relations):
            raise RuntimeError("reconstructed model does not satisfy the input factors")
    else:
        if not final_relation.is_false:
            raise RuntimeError("final relation is neither true nor false")
        model = None

    trace = ProofTrace(
        relations=store.relations,
        input_ids=tuple(input_ids),
        steps=tuple(steps),
        result_id=final_id,
        order=tuple(order),
        nvars=nvars,
        model=model,
        sat=sat,
        clause_inputs=None if clause_inputs is None else tuple(
            tuple(int(lit) for lit in clause) for clause in clause_inputs
        ),
        circuit_specs=None if circuit_specs is None else tuple(circuit_specs),
    )
    width = max((rel.arity for rel in trace.relations), default=0)
    step_widths = tuple(
        trace.relations[step.output].arity for step in trace.steps if step.op == "elim"
    )
    if verify and not verify_trace(trace, relations):
        raise RuntimeError("internal error: emitted proof trace failed verification")
    return SolveResult(
        sat=sat,
        model=model,
        width=width,
        order=tuple(order),
        trace=trace,
        nvars=nvars,
        n_factors=len(relations),
        n_steps=len(steps),
        step_widths=step_widths,
        schedule_cost=schedule_cost(step_widths),
    )


def verify_trace(
    trace: ProofTrace,
    factors: Sequence[Relation | tuple[Sequence[int], int]] | None = None,
) -> bool:
    """Independently replay a trace and check its SAT witness."""

    try:
        relations = trace.relations
        if not isinstance(relations, tuple):
            return False
        if not isinstance(trace.input_ids, tuple) or not isinstance(trace.steps, tuple):
            return False
        if not all(isinstance(rel, Relation) for rel in relations):
            return False
        nrel = len(relations)

        def valid_id(rid: int) -> bool:
            return isinstance(rid, int) and 0 <= rid < nrel

        def canonical_ok(rel: Relation) -> bool:
            if tuple(sorted(set(rel.scope))) != rel.scope:
                return False
            if any(not isinstance(v, int) or v < 0 for v in rel.scope):
                return False
            return 0 <= rel.table < (1 << (1 << len(rel.scope)))

        if not all(canonical_ok(rel) for rel in relations):
            return False
        if not valid_id(trace.result_id):
            return False
        if not isinstance(trace.nvars, int) or trace.nvars < 0:
            return False
        if len(set(trace.order)) != len(trace.order):
            return False
        if not all(valid_id(rid) for rid in trace.input_ids):
            return False

        if factors is not None:
            expected_keys = []
            for factor in factors:
                rel = _normalize_relation(_coerce_relation(factor))
                expected_keys.append((rel.scope, rel.table))
            got_keys = [(relations[i].scope, relations[i].table) for i in trace.input_ids]
            if sorted(expected_keys) != sorted(got_keys):
                return False

        if trace.clause_inputs is not None:
            if not isinstance(trace.clause_inputs, tuple):
                return False
            if len(trace.clause_inputs) != len(trace.input_ids):
                return False
            clause_keys = sorted(
                (rel.scope, rel.table) for rel in cnf_factors(trace.nvars, trace.clause_inputs)
            )
            got_keys = sorted((relations[i].scope, relations[i].table) for i in trace.input_ids)
            if clause_keys != got_keys:
                return False

        if trace.circuit_specs is not None:
            if not isinstance(trace.circuit_specs, tuple):
                return False
            if len(trace.circuit_specs) != len(trace.input_ids):
                return False
            for spec, rid in zip(trace.circuit_specs, trace.input_ids):
                if not isinstance(spec, tuple) or spec_relation(spec) != relations[rid]:
                    return False

        for step in trace.steps:
            if not isinstance(step, Step):
                return False
            if not all(valid_id(rid) for rid in step.inputs):
                return False
            if not valid_id(step.output):
                return False
            inputs = [relations[i] for i in step.inputs]
            if step.op == "and":
                if step.var is not None:
                    return False
                derived = and_many(inputs)
            elif step.op == "elim":
                if step.var is None:
                    return False
                derived = exists_relation(and_many(inputs), step.var)
            else:
                return False
            if derived != relations[step.output]:
                return False

        if not trace.steps or trace.steps[-1].output != trace.result_id:
            return False
        result = relations[trace.result_id]
        if result.scope != () or result.table not in (0, 1):
            return False
        if bool(result.table) != bool(trace.sat):
            return False

        if trace.sat:
            if trace.model is None or len(trace.model) != trace.nvars:
                return False
            if any(not isinstance(v, bool) for v in trace.model):
                return False
            for rid in trace.input_ids:
                rel = relations[rid]
                if any(v >= trace.nvars for v in rel.scope):
                    return False
                if not evaluate_relation(rel, trace.model):
                    return False
        else:
            if trace.model is not None:
                return False
        return True
    except (TypeError, ValueError, IndexError):
        return False


def verify_residual_trace(
    trace: ResidualTrace,
    factors: Sequence[Relation | tuple[Sequence[int], int]] | None = None,
    boundary: Iterable[int] | None = None,
) -> bool:
    """Replay a residual trace and check its canonical boundary result."""

    try:
        if not isinstance(trace, ResidualTrace):
            return False
        relations = trace.relations
        if not isinstance(relations, tuple) or not all(
            isinstance(rel, Relation) for rel in relations
        ):
            return False
        nrel = len(relations)

        def valid_id(rid: int) -> bool:
            return isinstance(rid, int) and 0 <= rid < nrel

        if not valid_id(trace.result_id):
            return False
        if not all(valid_id(rid) for rid in trace.input_ids):
            return False
        if len(set(trace.order)) != len(trace.order):
            return False

        if factors is not None:
            expected = sorted(
                (rel.scope, rel.table)
                for rel in (
                    _normalize_relation(_coerce_relation(factor)) for factor in factors
                )
            )
            got = sorted((relations[i].scope, relations[i].table) for i in trace.input_ids)
            if expected != got:
                return False

        replayed_widths: list[int] = []
        for step in trace.steps:
            if not isinstance(step, Step):
                return False
            if not all(valid_id(rid) for rid in step.inputs) or not valid_id(step.output):
                return False
            inputs = [relations[i] for i in step.inputs]
            if step.op == "and":
                if step.var is not None:
                    return False
                derived = and_many(inputs)
            elif step.op == "elim":
                if step.var is None:
                    return False
                derived = exists_relation(and_many(inputs), step.var)
                replayed_widths.append(derived.arity)
            else:
                return False
            if derived != relations[step.output]:
                return False

        if not isinstance(trace.step_widths, tuple) or not all(
            isinstance(w, int) and 0 <= w <= len(relations) for w in trace.step_widths
        ):
            return False
        if replayed_widths != list(trace.step_widths):
            return False
        if not isinstance(trace.schedule_cost, int) or trace.schedule_cost < 0:
            return False
        if trace.schedule_cost != schedule_cost(trace.step_widths):
            return False

        if not trace.steps or trace.steps[-1].output != trace.result_id:
            return False
        result = relations[trace.result_id]
        if boundary is not None and not set(result.scope) <= set(boundary):
            return False
        return True
    except (TypeError, ValueError, IndexError):
        return False


def consolidate(
    factors: Iterable[Relation | tuple[Sequence[int], int]],
    boundary: Iterable[int],
    *,
    method: str = "minfill",
) -> Relation:
    """Return the exact canonical residual of ``factors`` on ``boundary``.

    Internal variables (variables not in ``boundary``) are existentially
    eliminated.  The returned relation's scope is a subset of ``boundary``; a
    boundary variable absent from the result is unconstrained.
    """

    relations = [_normalize_relation(_coerce_relation(f)) for f in factors]
    boundary_set = set(boundary)
    all_vars = {v for rel in relations for v in rel.scope}
    order = _component_order(relations, all_vars - boundary_set, method)

    store = RelationStore()
    active = []
    for rel in relations:
        rid = store.intern(rel)
        active.append((rid, store[rid]))
    steps: list[Step] = []
    active = _eliminate(store, active, order, steps)
    final_rel = and_many(store[rid] for rid, _ in active)
    if any(v not in boundary_set for v in final_rel.scope):
        raise RuntimeError("consolidation left an internal variable")
    return final_rel


def consolidate_with_trace(
    factors: Iterable[Relation | tuple[Sequence[int], int]],
    boundary: Iterable[int],
    *,
    method: str = "minfill",
    verify: bool = True,
) -> ConsolidateResult:
    """Consolidate a factor system and return a replayable residual trace."""

    relations = [_normalize_relation(_coerce_relation(f)) for f in factors]
    boundary_set = set(boundary)
    all_vars = {v for rel in relations for v in rel.scope}
    order = _component_order(relations, all_vars - boundary_set, method)

    store = RelationStore()
    input_ids = tuple(store.intern(rel) for rel in relations)
    active = [(rid, store[rid]) for rid in input_ids]
    steps: list[Step] = []
    active = _eliminate(store, active, order, steps)
    if any(rel.scope and not set(rel.scope) <= boundary_set for _, rel in active):
        raise RuntimeError("consolidation left an internal variable")
    final_inputs = tuple(rid for rid, _ in active)
    final_rel = and_many(store[rid] for rid in final_inputs)
    final_id = store.intern(final_rel)
    steps.append(Step("and", final_inputs, None, final_id))
    step_widths = tuple(
        store[step.output].arity for step in steps if step.op == "elim"
    )
    trace = ResidualTrace(
        relations=store.relations,
        input_ids=input_ids,
        steps=tuple(steps),
        result_id=final_id,
        order=tuple(order),
        step_widths=step_widths,
        schedule_cost=schedule_cost(step_widths),
    )
    if any(v not in boundary_set for v in final_rel.scope):
        raise RuntimeError("consolidation left an internal variable")
    if verify and not verify_residual_trace(trace, relations, boundary):
        raise RuntimeError("internal error: emitted residual trace failed verification")
    return ConsolidateResult(relation=final_rel, trace=trace)


def literal_value(lit: int, assignment: Callable[[int], bool]) -> bool:
    if lit == 0:
        raise ValueError("literal 0 is not a variable")
    value = assignment(abs(lit) - 1)
    return value if lit > 0 else not value


_GATE_FNS: dict[str, Callable[..., bool]] = {
    "and": lambda x, y: x and y,
    "or": lambda x, y: x or y,
    "xor": lambda x, y: x != y,
    "ite": lambda c, t, e: t if c else e,
}


def gate_relation(op: str, out: int, args: Sequence[int]) -> Relation:
    """The defining relation of one gate spec: ``out`` equals the gate value."""

    out_var = out - 1
    if out <= 0:
        raise ValueError("gate output must be a positive literal")
    fn = _GATE_FNS[op]
    vars_in = sorted({abs(lit) - 1 for lit in (out, *args)})
    positions = {var: j for j, var in enumerate(vars_in)}
    table = 0
    for index in range(1 << len(vars_in)):
        def value(var: int) -> bool:
            return bool((index >> positions[var]) & 1)
        arg_values = [literal_value(lit, value) for lit in args]
        expected = fn(*arg_values)
        if value(out_var) == expected:
            table |= 1 << index
    return _canonical(vars_in, table)


def assert_relation(lit: int) -> Relation:
    """The defining relation of one assertion spec: the literal is true."""

    var = abs(lit) - 1
    if lit == 0:
        raise ValueError("literal 0 is not a variable")
    positive = lit > 0
    return Relation((var,), 2 if positive else 1)


def spec_relation(spec: tuple) -> Relation:
    """The defining relation of a single circuit spec."""

    kind = spec[0]
    if kind == "assert":
        return assert_relation(spec[1])
    if kind == "gate":
        _, op, out, args = spec
        return gate_relation(op, out, args)
    raise ValueError(f"unknown circuit spec {kind!r}")


class Circuit:
    """Small Tseitin circuit builder with 1-based DIMACS literals."""

    def __init__(self) -> None:
        self._nvars = 0
        self._factors: list[Relation] = []
        self._specs: list[tuple] = []

    @property
    def nvars(self) -> int:
        return self._nvars

    @property
    def factors(self) -> tuple[Relation, ...]:
        return tuple(self._factors)

    @property
    def specs(self) -> tuple[tuple, ...]:
        return tuple(self._specs)

    def new_var(self) -> int:
        self._nvars += 1
        return self._nvars

    def input(self) -> int:
        return self.new_var()

    def const(self, value: bool) -> int:
        var = self.new_var()
        lit = var if value else -var
        self.assert_(lit)
        return lit

    def assert_(self, lit: int) -> None:
        var = abs(lit) - 1
        if var >= self._nvars:
            raise ValueError("literal is not a circuit variable")
        self._factors.append(assert_relation(lit))
        self._specs.append(("assert", lit))

    def _add_gate(
        self,
        out: int,
        args: Sequence[int],
        fn: Callable[..., bool],
        op: str,
    ) -> int:
        if out <= 0:
            raise ValueError("gate output must be a positive literal")
        self._factors.append(gate_relation(op, out, args))
        self._specs.append(("gate", op, out, tuple(args)))
        return out

    def not_(self, lit: int) -> int:
        return -lit

    def and_(self, a: int, b: int) -> int:
        return self._add_gate(self.new_var(), (a, b), lambda x, y: x and y, "and")

    def or_(self, a: int, b: int) -> int:
        return self._add_gate(self.new_var(), (a, b), lambda x, y: x or y, "or")

    def xor_(self, a: int, b: int) -> int:
        return self._add_gate(self.new_var(), (a, b), lambda x, y: x != y, "xor")

    def ite(self, condition: int, then_lit: int, else_lit: int) -> int:
        return self._add_gate(
            self.new_var(),
            (condition, then_lit, else_lit),
            lambda c, t, e: t if c else e,
            "ite",
        )

    def solve(self, **kwargs) -> SolveResult:
        kwargs.setdefault("circuit_specs", self.specs)
        return solve(self.factors, nvars=self.nvars, **kwargs)

    def solve_bdd(self, **kwargs):
        from .bdd import solve_bdd_circuit

        return solve_bdd_circuit(self, **kwargs)


def cnf_factors(nvars: int, clauses: Iterable[Sequence[int]]) -> list[Relation]:
    """Convert DIMACS-style clauses (1-based literals) to factors."""

    factors: list[Relation] = []
    for clause in clauses:
        lits = tuple(int(lit) for lit in clause)
        if not lits:
            factors.append(FALSE)
            continue
        vars_in = sorted({abs(lit) - 1 for lit in lits})
        if any(v < 0 or v >= nvars for v in vars_in):
            raise ValueError("clause mentions a literal outside nvars")
        positions = {v: j for j, v in enumerate(vars_in)}
        table = 0
        for index in range(1 << len(vars_in)):
            def value(var: int) -> bool:
                return bool((index >> positions[var]) & 1)
            if any(literal_value(lit, value) for lit in lits):
                table |= 1 << index
        factors.append(_canonical(vars_in, table))
    return factors


def solve_cnf(
    nvars: int,
    clauses: Iterable[Sequence[int]],
    **kwargs,
) -> SolveResult:
    kwargs.setdefault(
        "clause_inputs",
        tuple(tuple(int(literal) for literal in clause) for clause in clauses),
    )
    return solve(cnf_factors(nvars, clauses), nvars=nvars, **kwargs)


def verify_assignments(factors: Iterable[Relation], model: Sequence[bool]) -> bool:
    return all(evaluate_relation(rel, model) for rel in factors)


def _tuplify(value):
    if isinstance(value, list):
        return tuple(_tuplify(item) for item in value)
    if isinstance(value, dict):
        return {key: _tuplify(item) for key, item in value.items()}
    return value


def proof_trace_to_dict(trace: ProofTrace) -> dict:
    """Serialize a table proof trace to a JSON-compatible dictionary."""

    return {
        "version": 1,
        "kind": "table",
        "relations": [{"scope": list(rel.scope), "table": rel.table} for rel in trace.relations],
        "input_ids": list(trace.input_ids),
        "steps": [
            {
                "op": step.op,
                "inputs": list(step.inputs),
                "var": step.var,
                "output": step.output,
            }
            for step in trace.steps
        ],
        "result_id": trace.result_id,
        "order": list(trace.order),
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


def proof_trace_from_dict(data: dict) -> ProofTrace:
    """Deserialize a table proof trace from a JSON-compatible dictionary."""

    if data.get("kind") != "table" or data.get("version") != 1:
        raise ValueError("not a version-1 table proof trace")
    relations = tuple(
        Relation(tuple(int(v) for v in item["scope"]), int(item["table"]))
        for item in data["relations"]
    )
    steps = tuple(
        Step(
            str(item["op"]),
            tuple(int(v) for v in item["inputs"]),
            None if item.get("var") is None else int(item["var"]),
            int(item["output"]),
        )
        for item in data["steps"]
    )
    model = None if data.get("model") is None else tuple(bool(v) for v in data["model"])
    clause_inputs = data.get("clause_inputs")
    if clause_inputs is not None:
        clause_inputs = tuple(tuple(int(v) for v in clause) for clause in clause_inputs)
    circuit_specs = data.get("circuit_specs")
    if circuit_specs is not None:
        circuit_specs = tuple(_tuplify(spec) for spec in circuit_specs)
    return ProofTrace(
        relations=relations,
        input_ids=tuple(int(v) for v in data["input_ids"]),
        steps=steps,
        result_id=int(data["result_id"]),
        order=tuple(int(v) for v in data["order"]),
        nvars=int(data["nvars"]),
        model=model,
        sat=bool(data["sat"]),
        clause_inputs=clause_inputs,
        circuit_specs=circuit_specs,
    )


def residual_trace_to_dict(trace: ResidualTrace) -> dict:
    """Serialize a residual trace to a JSON-compatible dictionary."""

    return {
        "version": 1,
        "kind": "residual",
        "relations": [{"scope": list(rel.scope), "table": rel.table} for rel in trace.relations],
        "input_ids": list(trace.input_ids),
        "steps": [
            {
                "op": step.op,
                "inputs": list(step.inputs),
                "var": step.var,
                "output": step.output,
            }
            for step in trace.steps
        ],
        "result_id": trace.result_id,
        "order": list(trace.order),
        "step_widths": list(trace.step_widths),
        "schedule_cost": trace.schedule_cost,
    }


def residual_trace_from_dict(data: dict) -> ResidualTrace:
    """Deserialize a residual trace from a JSON-compatible dictionary."""

    if data.get("kind") != "residual" or data.get("version") != 1:
        raise ValueError("not a version-1 residual trace")
    relations = tuple(
        Relation(tuple(int(v) for v in item["scope"]), int(item["table"]))
        for item in data["relations"]
    )
    steps = tuple(
        Step(
            str(item["op"]),
            tuple(int(v) for v in item["inputs"]),
            None if item.get("var") is None else int(item["var"]),
            int(item["output"]),
        )
        for item in data["steps"]
    )
    return ResidualTrace(
        relations=relations,
        input_ids=tuple(int(v) for v in data["input_ids"]),
        steps=steps,
        result_id=int(data["result_id"]),
        order=tuple(int(v) for v in data["order"]),
        step_widths=tuple(int(v) for v in data["step_widths"]),
        schedule_cost=int(data["schedule_cost"]),
    )
