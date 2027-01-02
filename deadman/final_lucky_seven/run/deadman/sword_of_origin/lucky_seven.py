"""lucky_seven: consolidated certified solver for arbitrary CNF (3SAT).

Sound and complete on arbitrary CNF.  The certified path applies exact
existential variable elimination under the seven-new-clause budget with
RUP and width-3 resolution redundancy cleanup, unit/pure-literal and
forced-literal 2SAT propagation.  Every returned verdict is sound and
every SAT model is verified against the input.

The certified path is polynomial in the input size.  When the
seven-new-clause / total limits cannot be met the elimination order is
relaxed (``relaxed_steps``) and the residual may grow -- worst-case
exponentially -- but no branching fallback is ever entered from
``solve()``.  ``dpll_solve`` is retained only as a standalone exact
utility for small experiments (see test_tiny_naf.py); it is NOT part of
the certified pipeline.  Universal polynomial-time completeness is not
claimed; see README.md.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Iterable, Sequence

try:
    from . import sat_prims as _sp
except ImportError:
    import sat_prims as _sp

try:
    from . import xor_consolidation as xc
except ImportError:
    import xor_consolidation as xc

SOLVER_NAME = "lucky_seven"

Clause = tuple[int, ...]
Model = dict[int, bool]


@dataclass(frozen=True)
class Elimination:
    before: tuple[Clause, ...]
    after: tuple[Clause, ...]
    target: int
    positive: int
    negative: int
    candidate_pairs: int
    new_clauses: int
    total_after: int
    max_width_after: int


@dataclass
class SolveResult:
    status: str
    model: Model | None
    certified: bool
    method: str
    steps: int
    max_new: int
    max_total: int
    max_width: int
    total_limit: int
    stats: dict[str, int] = field(default_factory=dict)
    records: list[dict[str, object]] = field(default_factory=list)
    fallback: dict[str, object] | None = None
    solver: str = SOLVER_NAME


# Clause primitives are consolidated in sat_prims; re-exported here so the
# existing import surface (lucky_seven.canon_clause etc.) is unchanged.
canon_clause = _sp.canon_clause
variables = _sp.variables
verify = _sp.verify
simplify = _sp.simplify
subsumption_reduce = _sp.subsumption_reduce
normalize = _sp.normalize


def _up_conflict_indexed(
    clause_list: Sequence[Clause] | list[Clause | None],
    occurrences: dict[int, list[int]],
    skip: int,
    assumptions: Sequence[int],
) -> bool:
    """Shared-index unit-propagation conflict test.

    `clause_list[skip]` (and any ``None`` tombstones) are treated as absent.
    This is the hot core of RUP checking: the occurrence index is built once
    per residual instead of once per candidate clause.
    """
    count = len(clause_list)
    assignment: dict[int, bool] = {}
    for literal in assumptions:
        var = abs(literal)
        value = literal > 0
        if var in assignment:
            if assignment[var] != value:
                return True
        else:
            assignment[var] = value
    satisfied = bytearray(count)
    unassigned_count = [0] * count
    pending: list[int] = []
    for index in range(count):
        if index == skip:
            continue
        clause = clause_list[index]
        if clause is None:
            continue
        if not clause:
            return True
        remaining = 0
        last_literal = 0
        is_satisfied = False
        for literal in clause:
            value = assignment.get(abs(literal))
            if value is None:
                remaining += 1
                last_literal = literal
            elif value == (literal > 0):
                is_satisfied = True
                break
        if is_satisfied:
            satisfied[index] = 1
        else:
            unassigned_count[index] = remaining
            if remaining == 0:
                return True
            if remaining == 1:
                pending.append(last_literal)
    while pending:
        literal = pending.pop()
        var = abs(literal)
        value = literal > 0
        current = assignment.get(var)
        if current is not None:
            if current != value:
                return True
            continue
        assignment[var] = value
        for index in occurrences.get(literal, ()):
            if index != skip and clause_list[index] is not None:
                satisfied[index] = 1
        for index in occurrences.get(-literal, ()):
            if index == skip or satisfied[index] or clause_list[index] is None:
                continue
            unassigned_count[index] -= 1
            if unassigned_count[index] == 0:
                return True
            if unassigned_count[index] == 1:
                clause = clause_list[index]
                assert clause is not None
                for other in clause:
                    if abs(other) not in assignment:
                        pending.append(other)
                        break
    return False


def unit_propagation_conflict(
    clauses: Iterable[Clause], assumptions: Sequence[int]
) -> bool:
    clause_list: list[Clause | None] = list(clauses)
    occurrences: dict[int, list[int]] = {}
    for index, clause in enumerate(clause_list):
        if clause is None:
            continue
        if not clause:
            return True
        for literal in clause:
            occurrences.setdefault(literal, []).append(index)
    return _up_conflict_indexed(clause_list, occurrences, -1, assumptions)


def rup_reduce(
    clauses: Iterable[Clause]
) -> tuple[tuple[Clause, ...], list[Clause]]:
    """RUP redundancy elimination: one occurrence index, one pass.

    Soundness/order note: if a clause is not RUP-derivable from the current
    set, removing other clauses cannot make it derivable (unit propagation
    over fewer clauses derives fewer implications).  A single left-to-right
    pass with tombstones therefore reaches exactly the same fixpoint as the
    former repeated full passes, at a fraction of the cost.
    """
    residual: list[Clause | None] = list(clauses)
    removed: list[Clause] = []
    occurrences: dict[int, list[int]] = {}
    for index, clause in enumerate(residual):
        for literal in clause:
            occurrences.setdefault(literal, []).append(index)
    for index, clause in enumerate(residual):
        if clause is None:
            continue
        if _up_conflict_indexed(residual, occurrences, index,
                                [-lit for lit in clause]):
            removed.append(clause)
            residual[index] = None
    kept = [clause for clause in residual if clause is not None]
    return tuple(kept), removed


@dataclass(frozen=True)
class Derivation:
    clause: Clause
    left: int
    right: int
    pivot: int


@dataclass
class ResolutionClosure:
    initial: tuple[Clause, ...]
    clauses: list[Clause]
    derivations: list[Derivation]
    empty_index: int | None
    budget_exhausted: bool


def resolve_at(left: Clause, right: Clause, pivot: int) -> Clause | None:
    if pivot not in left or -pivot not in right:
        raise AssertionError("invalid resolution pivot")
    return canon_clause(
        tuple(lit for lit in left if lit != pivot)
        + tuple(lit for lit in right if lit != -pivot)
    )


def resolution_closure(
    clauses: Iterable[Clause], max_derived: int, max_width: int
) -> ResolutionClosure:
    initial_list: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = canon_clause(raw)
        if clause is not None and clause not in seen:
            seen.add(clause)
            initial_list.append(clause)
    initial = tuple(initial_list)
    all_clauses = list(initial)
    derivations: list[Derivation] = []
    empty_index = next((i for i, c in enumerate(all_clauses) if not c), None)
    exhausted = False

    def try_add(
        resolvent: Clause | None,
        left_index: int,
        right_index: int,
        pivot: int,
    ) -> bool:
        nonlocal empty_index, exhausted
        if resolvent is None or resolvent in seen:
            return False
        size = len(resolvent)
        if size > max_width:
            return False
        if size <= 8:
            literals_list = list(resolvent)
            for mask in range(1 << size):
                if mask == 0:
                    subset: Clause = ()
                else:
                    subset = tuple(
                        sorted(
                            (literals_list[b] for b in range(size) if mask & (1 << b)),
                            key=lambda x: (abs(x), x < 0),
                        )
                    )
                if subset in seen:
                    return False
        else:
            target_set = set(resolvent)
            for length in range(size + 1):
                if any(existing <= target_set for existing in by_len.get(length, ())):
                    return False
        index = len(all_clauses)
        all_clauses.append(resolvent)
        seen.add(resolvent)
        clause_sets.append(set(resolvent))
        by_len.setdefault(len(resolvent), []).append(set(resolvent))
        if max_width != 3 or len(resolvent) <= 4:
            for literal in resolvent:
                occurrences.setdefault(literal, []).append(index)
            literals_list = list(resolvent)
            for x in range(len(literals_list)):
                for y in range(x + 1, len(literals_list)):
                    a, b = literals_list[x], literals_list[y]
                    key = (a, b) if a < b else (b, a)
                    pair_occ.setdefault(key, []).append(index)
        derivations.append(Derivation(resolvent, left_index, right_index, pivot))
        if not resolvent:
            empty_index = index
        elif len(derivations) >= max_derived:
            exhausted = True
        return True

    clause_sets: list[set[int]] = [set(clause) for clause in all_clauses]
    by_len: dict[int, list[set[int]]] = {}
    for clause in all_clauses:
        by_len.setdefault(len(clause), []).append(set(clause))
    occurrences: dict[int, list[int]] = {}
    pair_occ: dict[tuple[int, int], list[int]] = {}
    for index, clause in enumerate(all_clauses):
        if max_width != 3 or len(clause) <= 4:
            for literal in clause:
                occurrences.setdefault(literal, []).append(index)
            literals_list = list(clause)
            for x in range(len(literals_list)):
                for y in range(x + 1, len(literals_list)):
                    a, b = literals_list[x], literals_list[y]
                    key = (a, b) if a < b else (b, a)
                    pair_occ.setdefault(key, []).append(index)

    processed = 0
    while processed < len(all_clauses) and empty_index is None and not exhausted:
        i = processed
        processed += 1
        left = all_clauses[i]
        if max_width == 3:
            if len(left) > 4:
                continue
            left_rest_len = len(left) - 1
            for pivot in left:
                others = [literal for literal in left if literal != pivot]
                for right_width in range(1, 5):
                    right_rest_len = right_width - 1
                    needed = left_rest_len + right_rest_len - 3
                    if needed < 0:
                        needed = 0
                    if needed > min(left_rest_len, right_rest_len):
                        continue
                    if needed == 0:
                        for j in occurrences.get(-pivot, ()):
                            if j >= i:
                                break
                            right = all_clauses[j]
                            if len(right) != right_width:
                                continue
                            resolvent = resolve_at(left, right, pivot)
                            if try_add(resolvent, i, j, pivot):
                                if empty_index is not None or exhausted:
                                    break
                        if empty_index is not None or exhausted:
                            break
                    else:
                        for combo in combinations(others, needed):
                            first_key = (-pivot, combo[0])
                            if first_key[0] > first_key[1]:
                                first_key = (first_key[1], first_key[0])
                            for j in pair_occ.get(first_key, ()):
                                if j >= i:
                                    break
                                right = all_clauses[j]
                                if len(right) != right_width:
                                    continue
                                right_set = clause_sets[j]
                                if any(literal not in right_set for literal in combo[1:]):
                                    continue
                                resolvent = resolve_at(left, right, pivot)
                                if try_add(resolvent, i, j, pivot):
                                    if empty_index is not None or exhausted:
                                        break
                            if empty_index is not None or exhausted:
                                break
                        if empty_index is not None or exhausted:
                            break
                if empty_index is not None or exhausted:
                    break
        else:
            for pivot in left:
                for j in occurrences.get(-pivot, ()):
                    if j >= i:
                        break
                    right = all_clauses[j]
                    resolvent = resolve_at(left, right, pivot)
                    if try_add(resolvent, i, j, pivot):
                        if empty_index is not None or exhausted:
                            break
                if empty_index is not None or exhausted:
                    break
    return ResolutionClosure(initial, all_clauses, derivations, empty_index, exhausted)


def verify_closure(closure: ResolutionClosure) -> bool:
    available = list(closure.initial)
    for derivation in closure.derivations:
        if derivation.left >= len(available) or derivation.right >= len(available):
            return False
        expected = resolve_at(
            available[derivation.left], available[derivation.right], derivation.pivot
        )
        if expected != derivation.clause:
            return False
        if len(available) >= len(closure.clauses) or closure.clauses[len(available)] != expected:
            return False
        available.append(expected)
    return available == closure.clauses


def target_witness(closure: ResolutionClosure, target: Clause) -> int | None:
    target_literals = set(target)
    for index, clause in enumerate(closure.clauses):
        if set(clause) <= target_literals:
            return index
    return None


def combined_reduce(
    clauses: Iterable[Clause],
    max_derived: int = 20000,
    max_width: int = 3,
) -> tuple[tuple[Clause, ...], list[dict[str, object]]]:
    residual = tuple(clauses)
    certificates: list[dict[str, object]] = []
    while True:
        residual, rup_removed = rup_reduce(residual)
        for clause in rup_removed:
            certificates.append({"clause": clause, "method": "RUP"})
        changed = False
        for index, clause in enumerate(residual):
            rest = residual[:index] + residual[index + 1:]
            closure = resolution_closure(rest, max_derived, max_width)
            if not verify_closure(closure):
                raise AssertionError("resolution closure failed replay")
            witness = target_witness(closure, clause)
            if witness is None:
                continue
            certificates.append({
                "clause": clause,
                "method": f"width-{max_width} resolution",
                "derivations": len(closure.derivations),
                "budget_exhausted": closure.budget_exhausted,
                "witness_clause": closure.clauses[witness],
            })
            residual = rest
            changed = True
            break
        if not changed:
            break
    return residual, certificates


def eliminate(clauses: Iterable[Clause], target: int) -> Elimination:
    """Exact Davis-Putnam elimination of `target` with LOCAL subsumption.

    Equivalent output to the former ``subsumption_reduce(rest | resolvents)``,
    but instead of re-reducing the whole residual it checks each resolvent
    only against clauses that share its rarest literal: a clause that
    subsumes (or is subsumed by) a resolvent must contain all of the
    resolvent's literals, so the rarest-literal occurrence list is a
    complete candidate set.  Equal-width "subsumption" is exact equality and
    is handled by set membership, so forward-order ties cannot diverge from
    the old global reduce.
    """
    before = tuple(clauses)
    positive = [clause for clause in before if target in clause]
    negative = [clause for clause in before if -target in clause]
    rest: list[Clause] = []
    for clause in before:
        for lit in clause:
            if abs(lit) == target:
                break
        else:
            rest.append(clause)
    resolvents: set[Clause] = set()
    for left in positive:
        left_rest = tuple(lit for lit in left if lit != target)
        for right in negative:
            resolvent = canon_clause(
                left_rest + tuple(lit for lit in right if lit != -target)
            )
            if resolvent is not None:
                resolvents.add(resolvent)
    # occurrence index over the untouched remainder
    occ: dict[int, list[int]] = {}
    exact: set[Clause] = set()
    for index, clause in enumerate(rest):
        exact.add(clause)
        for lit in clause:
            occ.setdefault(lit, []).append(index)
    dropped_rest: set[int] = set()
    kept_resolvents: list[Clause] = []
    for resolvent in subsumption_reduce(tuple(resolvents)):
        if resolvent in exact:
            continue
        if not resolvent:
            # an empty resolvent subsumes the entire remainder
            after = ((),)
            return Elimination(
                before=before,
                after=after,
                target=target,
                positive=len(positive),
                negative=len(negative),
                candidate_pairs=len(positive) * len(negative),
                new_clauses=0 if () in before else 1,
                total_after=1,
                max_width_after=0,
            )
        rset = set(resolvent)
        rwidth = len(resolvent)
        rare = min(resolvent, key=lambda lit: len(occ.get(lit, ())))
        subsumed = False
        for index in occ.get(rare, ()):
            if index in dropped_rest:
                continue
            other = rest[index]
            if len(other) < rwidth and set(other) <= rset:
                subsumed = True
                break
        if subsumed:
            continue
        for index in occ.get(rare, ()):
            if index in dropped_rest:
                continue
            other = rest[index]
            if len(other) > rwidth and rset <= set(other):
                dropped_rest.add(index)
        kept_resolvents.append(resolvent)
    after_list = [clause for index, clause in enumerate(rest)
                  if index not in dropped_rest]
    after_list.extend(kept_resolvents)
    after = tuple(sorted(after_list, key=lambda clause: (len(clause), clause)))
    return Elimination(
        before=before,
        after=after,
        target=target,
        positive=len(positive),
        negative=len(negative),
        candidate_pairs=len(positive) * len(negative),
        new_clauses=len(set(after) - set(before)),
        total_after=len(after),
        max_width_after=max((len(clause) for clause in after), default=0),
    )


def two_sat(clauses: Iterable[Clause]) -> bool:
    radical = tuple(clauses)
    if any(len(clause) > 2 for clause in radical):
        raise ValueError("two_sat received a clause wider than two")
    if any(len(clause) == 0 for clause in radical):
        return False
    ordered = sorted(variables(radical))
    index = {var: i for i, var in enumerate(ordered)}
    size = 2 * len(ordered)
    graph: list[list[int]] = [[] for _ in range(size)]
    reverse: list[list[int]] = [[] for _ in range(size)]

    def node(lit: int) -> int:
        return 2 * index[abs(lit)] + int(lit < 0)

    def implication(source: int, target: int) -> None:
        graph[source].append(target)
        reverse[target].append(source)

    for clause in radical:
        if len(clause) == 1:
            a = clause[0]
            implication(node(-a), node(a))
        else:
            a, b = clause
            implication(node(-a), node(b))
            implication(node(-b), node(a))

    visited = [False] * size
    finish: list[int] = []
    for start in range(size):
        if visited[start]:
            continue
        visited[start] = True
        stack = [(start, 0)]
        while stack:
            current, offset = stack[-1]
            if offset < len(graph[current]):
                nxt = graph[current][offset]
                stack[-1] = (current, offset + 1)
                if not visited[nxt]:
                    visited[nxt] = True
                    stack.append((nxt, 0))
            else:
                finish.append(current)
                stack.pop()

    component = [-1] * size
    label = 0
    for start in reversed(finish):
        if component[start] != -1:
            continue
        component[start] = label
        stack = [start]
        while stack:
            current = stack.pop()
            for nxt in reverse[current]:
                if component[nxt] == -1:
                    component[nxt] = label
                    stack.append(nxt)
        label += 1

    return all(component[2 * i] != component[2 * i + 1] for i in range(len(ordered)))


def centered_block_sides(block: Sequence[Clause], var: int) -> tuple[bool, bool]:
    sides: list[bool] = []
    for value in (False, True):
        residual = simplify(block, var, value)
        if any(len(clause) > 2 for clause in residual):
            raise ValueError("fixing the center did not leave a 2CNF")
        sides.append(two_sat(residual))
    return sides[0], sides[1]


def incident_block(clauses: Iterable[Clause], var: int) -> tuple[Clause, ...]:
    return tuple(clause for clause in clauses if var in clause or -var in clause)


def dpll_solve(clauses: Iterable[Clause], stats: dict[str, int]) -> Model | None:
    def recurse(
        current: tuple[Clause, ...], assignment: Model
    ) -> Model | None:
        stats["nodes"] = stats.get("nodes", 0) + 1
        while True:
            if any(len(clause) == 0 for clause in current):
                return None
            if not current:
                return dict(assignment)
            unit = next((clause[0] for clause in current if len(clause) == 1), None)
            if unit is not None:
                var = abs(unit)
                value = unit > 0
                assignment = {**assignment, var: value}
                current = simplify(current, var, value)
                continue
            pure: tuple[int, bool] | None = None
            for var in sorted(variables(current)):
                positive = any(var in clause for clause in current)
                negative = any(-var in clause for clause in current)
                if positive != negative:
                    pure = (var, positive)
                    break
            if pure is not None:
                var, value = pure
                assignment = {**assignment, var: value}
                current = simplify(current, var, value)
                continue
            break
        if any(len(clause) == 0 for clause in current):
            return None
        if not current:
            return dict(assignment)
        counts: dict[int, int] = {}
        for clause in current:
            for lit in clause:
                counts[abs(lit)] = counts.get(abs(lit), 0) + 1
        var = max(sorted(counts), key=lambda item: counts[item])
        stats["branches"] = stats.get("branches", 0) + 1
        for value in (False, True):
            reduced = simplify(current, var, value)
            result = recurse(reduced, {**assignment, var: value})
            if result is not None:
                return result
        return None

    present = variables(clauses)
    solution = recurse(tuple(clauses), {})
    if solution is None:
        return None
    for var in present:
        solution.setdefault(var, False)
    return solution


def lift_model(
    history: Sequence[Elimination],
    base: Model,
    assignments: Model,
    nvars: int,
) -> Model:
    model: Model = dict(assignments)
    model.update(base)
    for step in reversed(history):
        other_vars = variables(step.before) - {step.target}
        missing = other_vars - set(model)
        if missing:
            raise AssertionError(("lift missing variables", step.target, sorted(missing)))
        chosen: bool | None = None
        for value in (False, True):
            extended = {**model, step.target: value}
            if verify(step.before, extended):
                chosen = value
                break
        if chosen is None:
            raise AssertionError(("exact elimination lifting failed", step.target))
        model[step.target] = chosen
    for var in range(1, nvars + 1):
        model.setdefault(var, False)
    return model


def _empty_result(
    status: str,
    nvars: int,
    total_limit: int,
    *,
    certified: bool,
    method: str,
    stats: dict[str, int],
) -> SolveResult:
    return SolveResult(
        status=status,
        model=None,
        certified=certified,
        method=method,
        steps=0,
        max_new=0,
        max_total=0,
        max_width=0,
        total_limit=total_limit,
        stats=stats,
    )


def solve(
    nvars: int | None,
    clauses: Sequence[Sequence[int]],
    *,
    max_new: int = 7,
    total_factor: int = 7,
    closure_budget: int = 20000,
    closure_width: int = 3,
    width_schedule: Sequence[int] | None = None,
    use_block_forcing: bool = True,
    use_pure_literals: bool = True,
) -> SolveResult:
    raw_clauses = tuple(tuple(int(lit) for lit in clause) for clause in clauses)
    if nvars is None:
        nvars = max((abs(lit) for clause in raw_clauses for lit in clause), default=0)
    if nvars < 0:
        raise ValueError("nvars must be non-negative")
    for clause in raw_clauses:
        for lit in clause:
            if lit == 0:
                raise ValueError("DIMACS-style zero terminator inside clause")
            if abs(lit) > nvars:
                raise ValueError(("literal outside variable range", lit, nvars))

    normalized = normalize(raw_clauses)
    initial_count = len(normalized)
    total_limit = max(total_factor * nvars, initial_count)
    stats: dict[str, int] = {
        "rup_removed": 0,
        "width3_removed": 0,
        "resolution_derivations": 0,
        "unit_assignments": 0,
        "pure_assignments": 0,
        "block_forcing_assignments": 0,
        "eliminations": 0,
        "preprocessing_calls": 0,
        "candidate_eliminations": 0,
        "relaxed_steps": 0,
        "xor_groups": 0,
        "xor_equations": 0,
        "xor_covered": 0,
        "xor_forced": 0,
        "xor_linear_forcing": 0,
    }

    if any(len(clause) == 0 for clause in normalized):
        return _empty_result(
            "UNSAT", nvars, total_limit, certified=True, method="empty_clause", stats=stats
        )
    if not normalized:
        model = {var: False for var in range(1, nvars + 1)}
        return SolveResult(
            status="SAT",
            model=model,
            certified=True,
            method="empty_formula",
            steps=0,
            max_new=0,
            max_total=0,
            max_width=0,
            total_limit=total_limit,
            stats=stats,
        )

    xor_info = xc.consolidate_xors(nvars, normalized)
    linear_basis = list(xor_info.basis or [])
    stats["xor_groups"] = xor_info.groups
    stats["xor_equations"] = xor_info.equations
    stats["xor_covered"] = xor_info.covered_clauses
    stats["xor_forced"] = len(xor_info.assignments or {})
    if xor_info.status == "UNSAT":
        return SolveResult(
            status="UNSAT",
            model=None,
            certified=True,
            method="counting_unsat" if xor_info.reason == "counting_contradiction"
            else "xor_linear_unsat",
            steps=0,
            max_new=0,
            max_total=0,
            max_width=0,
            total_limit=total_limit,
            stats=stats,
        )
    if xor_info.status == "SAT":
        model = xor_info.model
        assert model is not None and verify(raw_clauses, model), "XOR model failed verification"
        return SolveResult(
            status="SAT",
            model=model,
            certified=True,
            method="xor_linear_sat",
            steps=0,
            max_new=0,
            max_total=0,
            max_width=0,
            total_limit=total_limit,
            stats=stats,
        )

    original = normalized
    residual: tuple[Clause, ...] = normalized
    remaining = set(range(1, nvars + 1))
    assignments: Model = dict(xor_info.assignments or {})
    if assignments:
        for var, value in assignments.items():
            residual = simplify(residual, var, value)
        residual = normalize(residual)
        remaining -= set(assignments)
        max_total_seen = max(initial_count, len(residual))
        if any(len(clause) == 0 for clause in residual):
            return SolveResult(
                status="UNSAT",
                model=None,
                certified=True,
                method="xor_forced_empty",
                steps=0,
                max_new=0,
                max_total=len(residual),
                max_width=0,
                total_limit=total_limit,
                stats=stats,
                records=[],
            )
    history: list[Elimination] = []
    records: list[dict[str, object]] = []
    max_new_seen = 0
    max_total_seen = initial_count
    max_width_seen = max((len(clause) for clause in residual), default=0)

    def record_cleanup(certificates: list[dict[str, object]]) -> None:
        for certificate in certificates:
            if certificate["method"] == "RUP":
                stats["rup_removed"] += 1
            else:
                stats["width3_removed"] += 1
                stats["resolution_derivations"] += int(certificate.get("derivations", 0))

    def best_candidate(
        current: tuple[Clause, ...],
        cleanup: str,
        width: int | None = None,
    ) -> tuple[
        dict[str, object] | None,
        dict[str, object] | None,
        dict[str, object] | None,
    ]:
        qualified: dict[str, object] | None = None
        qualified_key: tuple[int, int, int, int] | None = None
        relaxed: dict[str, object] | None = None
        relaxed_key: tuple[int, int, int, int] | None = None
        unbounded: dict[str, object] | None = None
        unbounded_key: tuple[int, int, int, int] | None = None
        for target in sorted(remaining):
            raw = eliminate(current, target)
            stats["candidate_eliminations"] += 1
            if cleanup == "rup":
                cleaned, removed = rup_reduce(raw.after)
                record_cleanup([{"clause": c, "method": "RUP"} for c in removed])
            else:
                effective_width = closure_width if width is None else width
                cleaned, certificates = combined_reduce(
                    raw.after, closure_budget, effective_width
                )
                record_cleanup(certificates)
            new_count = len(set(cleaned) - set(current))
            total_count = len(cleaned)
            width = max((len(clause) for clause in cleaned), default=0)
            key = (new_count, total_count, width, target)
            entry = {
                "target": target,
                "raw": raw,
                "cleaned": cleaned,
                "new": new_count,
                "total": total_count,
                "width": width,
                "cleanup": cleanup,
            }
            if total_count <= total_limit:
                if relaxed_key is None or key < relaxed_key:
                    relaxed_key = key
                    relaxed = entry
            elif unbounded_key is None or key < unbounded_key:
                unbounded_key = key
                unbounded = entry
            if new_count <= max_new and total_count <= total_limit:
                if qualified_key is None or key < qualified_key:
                    qualified_key = key
                    qualified = entry
        return qualified, relaxed, unbounded

    while True:
        if not remaining:
            break
        if any(len(clause) == 0 for clause in residual):
            return SolveResult(
                status="UNSAT",
                model=None,
                certified=True,
                method="certified_empty_clause",
                steps=len(history),
                max_new=max_new_seen,
                max_total=max_total_seen,
                max_width=max_width_seen,
                total_limit=total_limit,
                stats=stats,
                records=records,
            )

        while True:
            present = variables(residual)
            unit = next((clause[0] for clause in residual if len(clause) == 1), None)
            if unit is not None:
                var = abs(unit)
                value = unit > 0
                assignments[var] = value
                remaining.discard(var)
                residual = simplify(residual, var, value)
                stats["unit_assignments"] += 1
                if any(len(clause) == 0 for clause in residual):
                    return SolveResult(
                        status="UNSAT",
                        model=None,
                        certified=True,
                        method="certified_unit_conflict",
                        steps=len(history),
                        max_new=max_new_seen,
                        max_total=max_total_seen,
                        max_width=max_width_seen,
                        total_limit=total_limit,
                        stats=stats,
                        records=records,
                    )
                continue
            pure: tuple[int, bool] | None = None
            if use_pure_literals:
                for var in sorted(present):
                    if var not in remaining:
                        continue
                    positive = any(var in clause for clause in residual)
                    negative = any(-var in clause for clause in residual)
                    if positive != negative:
                        pure = (var, positive)
                        break
            if pure is not None:
                var, value = pure
                assignments[var] = value
                remaining.discard(var)
                residual = simplify(residual, var, value)
                stats["pure_assignments"] += 1
                continue
            forced: tuple[int, bool] | None = None
            block_unsat = False
            if use_block_forcing:
                for var in sorted(present):
                    if var not in remaining:
                        continue
                    block = incident_block(residual, var)
                    if not block or any(len(clause) > 3 for clause in block):
                        continue
                    false_side, true_side = centered_block_sides(block, var)
                    if not false_side and not true_side:
                        block_unsat = True
                        break
                    if false_side != true_side:
                        forced = (var, true_side)
                        break
            if block_unsat:
                return SolveResult(
                    status="UNSAT",
                    model=None,
                    certified=True,
                    method="certified_block_unsat",
                    steps=len(history),
                    max_new=max_new_seen,
                    max_total=max_total_seen,
                    max_width=max_width_seen,
                    total_limit=total_limit,
                    stats=stats,
                    records=records,
                )
            if forced is not None:
                var, value = forced
                assignments[var] = value
                remaining.discard(var)
                residual = simplify(residual, var, value)
                stats["block_forcing_assignments"] += 1
                continue
            if linear_basis:
                forced_linear = xc.linear_forced(linear_basis, nvars, assignments)
                if forced_linear is None:
                    return SolveResult(
                        status="UNSAT",
                        model=None,
                        certified=True,
                        method="linear_propagation_unsat",
                        steps=len(history),
                        max_new=max_new_seen,
                        max_total=max_total_seen,
                        max_width=max_width_seen,
                        total_limit=total_limit,
                        stats=stats,
                        records=records,
                    )
                new_linear = {
                    var: value for var, value in forced_linear.items()
                    if var in remaining and var not in assignments
                }
                if new_linear:
                    for var, value in sorted(new_linear.items()):
                        assignments[var] = value
                        remaining.discard(var)
                        residual = simplify(residual, var, value)
                        stats["xor_linear_forcing"] += 1
                    if any(len(clause) == 0 for clause in residual):
                        return SolveResult(
                            status="UNSAT",
                            model=None,
                            certified=True,
                            method="linear_propagation_unsat",
                            steps=len(history),
                            max_new=max_new_seen,
                            max_total=max_total_seen,
                            max_width=max_width_seen,
                            total_limit=total_limit,
                            stats=stats,
                            records=records,
                        )
                    continue
            break

        if not remaining:
            break

        residual, rup_removed = rup_reduce(residual)
        record_cleanup([{"clause": c, "method": "RUP"} for c in rup_removed])
        if any(len(clause) == 0 for clause in residual):
            return SolveResult(
                status="UNSAT",
                model=None,
                certified=True,
                method="certified_rup_empty",
                steps=len(history),
                max_new=max_new_seen,
                max_total=max_total_seen,
                max_width=max_width_seen,
                total_limit=total_limit,
                stats=stats,
                records=records,
            )

        chosen, relaxed_choice, unbounded_choice = best_candidate(residual, "rup")
        used_preprocessing = False
        if chosen is None:
            combined, certificates = combined_reduce(residual, closure_budget, closure_width)
            stats["preprocessing_calls"] += 1
            record_cleanup(certificates)
            residual = combined
            used_preprocessing = True
            if any(len(clause) == 0 for clause in residual):
                return SolveResult(
                    status="UNSAT",
                    model=None,
                    certified=True,
                    method="certified_preprocessing_empty",
                    steps=len(history),
                    max_new=max_new_seen,
                    max_total=max_total_seen,
                    max_width=max_width_seen,
                    total_limit=total_limit,
                    stats=stats,
                    records=records,
                )
            chosen, relaxed_choice, unbounded_choice = best_candidate(residual, "rup")
        if chosen is None and width_schedule is not None:
            def candidate_key(candidate: dict[str, object]) -> tuple[int, int, int, int]:
                return (
                    int(candidate["new"]),
                    int(candidate["total"]),
                    int(candidate["width"]),
                    int(candidate["target"]),
                )

            best_relaxed = relaxed_choice
            best_unbounded = unbounded_choice
            for width_cap in width_schedule:
                qualified_width, relaxed_width, unbounded_width = best_candidate(
                    residual, "combined", width=width_cap
                )
                if qualified_width is not None:
                    chosen = qualified_width
                    break
                if relaxed_width is not None and (
                    best_relaxed is None
                    or candidate_key(relaxed_width) < candidate_key(best_relaxed)
                ):
                    best_relaxed = relaxed_width
                if unbounded_width is not None and (
                    best_unbounded is None
                    or candidate_key(unbounded_width) < candidate_key(best_unbounded)
                ):
                    best_unbounded = unbounded_width
            if chosen is None:
                chosen = best_relaxed if best_relaxed is not None else best_unbounded
        elif chosen is None:
            if relaxed_choice is not None:
                chosen = relaxed_choice
            else:
                chosen, combined_relaxed, combined_unbounded = best_candidate(
                    residual, "combined"
                )
                if chosen is None:
                    chosen = (
                        combined_relaxed
                        if combined_relaxed is not None
                        else combined_unbounded
                    )
        if chosen is None:
            raise AssertionError("exact elimination has no candidate")

        target = int(chosen["target"])
        raw: Elimination = chosen["raw"]
        history.append(raw)
        remaining.discard(target)
        residual = chosen["cleaned"]
        stats["eliminations"] += 1
        relaxed_step = int(chosen["new"]) > max_new or int(chosen["total"]) > total_limit
        if relaxed_step:
            stats["relaxed_steps"] += 1
        max_new_seen = max(max_new_seen, int(chosen["new"]))
        max_total_seen = max(max_total_seen, int(chosen["total"]))
        max_width_seen = max(max_width_seen, int(chosen["width"]))
        records.append({
            "step": len(history),
            "target": target,
            "raw_new": raw.new_clauses,
            "new": chosen["new"],
            "total": chosen["total"],
            "width": chosen["width"],
            "cleanup": chosen["cleanup"],
            "preprocessing": used_preprocessing,
            "relaxed": relaxed_step,
        })

    if any(len(clause) == 0 for clause in residual):
        return SolveResult(
            status="UNSAT",
            model=None,
            certified=True,
            method="certified_empty_residual",
            steps=len(history),
            max_new=max_new_seen,
            max_total=max_total_seen,
            max_width=max_width_seen,
            total_limit=total_limit,
            stats=stats,
            records=records,
        )
    if residual:
        raise AssertionError("nonempty residual after all variables eliminated")
    model = lift_model(history, {}, assignments, nvars)
    if not verify(raw_clauses, model):
        raise AssertionError("lifted model failed original verification")
    method = (
        "certified_relaxed_bound"
        if stats["relaxed_steps"] > 0
        else "certified_seven_new"
    )
    return SolveResult(
        status="SAT",
        model=model,
        certified=True,
        method=method,
        steps=len(history),
        max_new=max_new_seen,
        max_total=max_total_seen,
        max_width=max_width_seen,
        total_limit=total_limit,
        stats=stats,
        records=records,
    )


def parse_dimacs(text: str) -> tuple[int, tuple[Clause, ...]]:
    nvars: int | None = None
    clauses: list[Clause] = []
    current: list[int] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("c"):
            continue
        if stripped.startswith("%"):
            break
        if stripped.startswith("p"):
            parts = stripped.split()
            if len(parts) < 4 or parts[1] != "cnf":
                raise ValueError("bad DIMACS header")
            nvars = int(parts[2])
            continue
        for token in stripped.split():
            lit = int(token)
            if lit == 0:
                clauses.append(tuple(current))
                current = []
            else:
                current.append(lit)
    if current:
        clauses.append(tuple(current))
    if nvars is None:
        nvars = max((abs(lit) for clause in clauses for lit in clause), default=0)
    return nvars, tuple(clauses)


def read_dimacs(path: str | Path) -> tuple[int, tuple[Clause, ...]]:
    return parse_dimacs(Path(path).read_text(encoding="utf-8"))


def format_dimacs(nvars: int, clauses: Sequence[Sequence[int]]) -> str:
    lines = [f"p cnf {nvars} {len(clauses)}"]
    for clause in clauses:
        lines.append(" ".join(str(int(lit)) for lit in clause) + (" 0" if clause else "0"))
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("usage: lucky_seven.py <file.cnf> [--quiet]")
        return 0
    quiet = "--quiet" in args
    paths = [arg for arg in args if not arg.startswith("--")]
    if len(paths) != 1:
        print("usage: lucky_seven.py <file.cnf> [--quiet]")
        return 2
    nvars, clauses = read_dimacs(paths[0])
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4 * nvars + 1000))
    result = solve(nvars, clauses)
    if not quiet:
        print(f"solver: {result.solver}")
        print(f"status: {result.status}")
        print(f"method: {result.method} (certified={result.certified}, steps={result.steps})")
        print(f"max_new={result.max_new}, max_total={result.max_total}, "
              f"max_width={result.max_width}, total_limit={result.total_limit}")
        if result.fallback is not None:
            print(f"fallback: {result.fallback}")
        if result.model is not None:
            literals = " ".join(
                str(var if result.model[var] else -var) for var in range(1, nvars + 1)
            )
            print(f"v {literals}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
