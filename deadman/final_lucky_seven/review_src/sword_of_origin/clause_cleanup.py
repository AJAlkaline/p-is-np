"""Polynomial cleanup transforms: full subsumption, self-subsuming resolution,
and blocked-clause elimination with model reconstruction."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass, field
from typing import Iterable, Sequence

try:
    from . import lucky_seven as _core
except ImportError:
    import lucky_seven as _core

Clause = tuple[int, ...]


@dataclass
class CleanupMeta:
    bce_stack: list[tuple[Clause, int]] = field(default_factory=list)
    var_map: dict[int, tuple[int, bool]] = field(default_factory=dict)
    assignments: dict[int, bool] = field(default_factory=dict)


def _canonical_clause(literals: Iterable[int]) -> Clause | None:
    lits = set(int(lit) for lit in literals)
    if any(-lit in lits for lit in lits):
        return None
    return tuple(sorted(lits, key=lambda x: (abs(x), x < 0)))


def canonicalize(clauses: Sequence[Sequence[int]]) -> list[Clause]:
    result: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = _canonical_clause(raw)
        if clause is None or clause in seen:
            continue
        seen.add(clause)
        result.append(clause)
    return result


def subsumption_reduce(clauses: Sequence[Sequence[int]]) -> list[Clause]:
    ordered = sorted(canonicalize(clauses), key=lambda clause: (len(clause), clause))
    kept: list[Clause] = []
    seen: set[Clause] = set()
    occ: dict[int, list[int]] = {}
    for clause in ordered:
        width = len(clause)
        subsumed = clause in seen or () in seen
        if not subsumed and width <= 10:
            for mask in range(1, (1 << width) - 1):
                sub = tuple(clause[i] for i in range(width) if mask & (1 << i))
                if sub in seen:
                    subsumed = True
                    break
        if not subsumed and width > 10:
            clause_set = set(clause)
            for literal in clause:
                for kid in occ.get(literal, ()):
                    other = kept[kid]
                    if len(other) < width and set(other) <= clause_set:
                        subsumed = True
                        break
                if subsumed:
                    break
        if subsumed:
            continue
        kid = len(kept)
        kept.append(clause)
        seen.add(clause)
        for literal in clause:
            occ.setdefault(literal, []).append(kid)
    return kept


def self_subsume_resolution(
    clauses: Sequence[Sequence[int]],
) -> list[Clause]:
    current = subsumption_reduce(clauses)
    while True:
        changed = False
        literal_sets = [set(clause) for clause in current]
        occurrences: dict[int, set[int]] = {}
        for index, literals in enumerate(literal_sets):
            for literal in literals:
                occurrences.setdefault(literal, set()).add(index)
        for index in range(len(current)):
            while True:
                clause_set = literal_sets[index]
                shrink: int | None = None
                for literal in clause_set:
                    cprime = (clause_set - {literal}) | {-literal}
                    for other_index in occurrences.get(-literal, ()):
                        if other_index == index:
                            continue
                        other_set = literal_sets[other_index]
                        if len(other_set) > len(clause_set):
                            continue
                        if other_set <= cprime:
                            shrink = literal
                            break
                    if shrink is not None:
                        break
                if shrink is None:
                    break
                clause_set.discard(shrink)
                bucket = occurrences.get(shrink)
                if bucket is not None:
                    bucket.discard(index)
                occurrences.setdefault(-shrink, set()).add(index)
                changed = True
        if not changed:
            return current
        current = [
            tuple(sorted(literals, key=lambda x: (abs(x), x < 0)))
            for literals in literal_sets
        ]
        current = subsumption_reduce(current)


def _resolvent_tautological(
    left_without: set[int], right_without: set[int]
) -> bool:
    for literal in left_without:
        if -literal in right_without:
            return True
    return False


def blocked_clause_elimination(
    clauses: Sequence[Sequence[int]],
) -> tuple[list[Clause], list[tuple[Clause, int]]]:
    active = set(canonicalize(clauses))
    occurrences: dict[int, set[Clause]] = {}
    for clause in active:
        for literal in clause:
            occurrences.setdefault(literal, set()).add(clause)
    stack: list[tuple[Clause, int]] = []
    while True:
        removed_any = False
        for clause in sorted(active, key=lambda c: (len(c), c)):
            if clause not in active or not clause:
                continue
            clause_set = set(clause)
            for literal in clause:
                left_without = clause_set - {literal}
                blocked = True
                for other in list(occurrences.get(-literal, ())):
                    if other not in active or other == clause:
                        continue
                    right_without = set(other) - {-literal}
                    if not _resolvent_tautological(left_without, right_without):
                        blocked = False
                        break
                if blocked:
                    active.remove(clause)
                    for lit in clause:
                        occurrences.get(lit, set()).discard(clause)
                    stack.append((clause, literal))
                    removed_any = True
                    break
            if removed_any:
                break
        if not removed_any:
            break
    return sorted(active, key=lambda clause: (len(clause), clause)), stack


def cleanup_clauses(
    clauses: Sequence[Sequence[int]],
) -> tuple[list[Clause], list[tuple[Clause, int]]]:
    reduced = subsumption_reduce(clauses)
    reduced = self_subsume_resolution(reduced)
    reduced = subsumption_reduce(reduced)
    if any(len(clause) == 0 for clause in reduced):
        return reduced, []
    reduced, stack = blocked_clause_elimination(reduced)
    return reduced, stack


def reconstruct_bce(
    model: dict[int, bool], stack: Sequence[tuple[Clause, int]]
) -> dict[int, bool]:
    model = dict(model)
    for clause, blocked_literal in reversed(stack):
        satisfied = False
        for literal in clause:
            value = model.get(abs(literal))
            if value is None:
                continue
            if value == (literal > 0):
                satisfied = True
                break
        if not satisfied:
            model[abs(blocked_literal)] = blocked_literal > 0
    return model


def unit_propagate_clauses(
    clauses: Sequence[Sequence[int]],
) -> tuple[list[Clause], dict[int, bool], bool]:
    residual = canonicalize(clauses)
    assignments: dict[int, bool] = {}
    while True:
        if any(len(clause) == 0 for clause in residual):
            return [], assignments, True
        unit = next((clause[0] for clause in residual if len(clause) == 1), None)
        if unit is None:
            return residual, assignments, False
        var = abs(unit)
        value = unit > 0
        if var in assignments:
            if assignments[var] != value:
                return [], assignments, True
        assignments[var] = value
        reduced: list[Clause] = []
        for clause in residual:
            if any(abs(lit) == var and (lit > 0) == value for lit in clause):
                continue
            reduced.append(tuple(lit for lit in clause if abs(lit) != var))
        residual = canonicalize(reduced)


def _scc_of_implication_graph(
    clauses: Sequence[Clause],
) -> tuple[dict[int, int], bool]:
    adjacency: dict[int, set[int]] = {}
    nodes: set[int] = set()
    for clause in clauses:
        if len(clause) != 2:
            continue
        a, b = clause
        for lit in (a, b):
            nodes.add(lit)
            nodes.add(-lit)
        adjacency.setdefault(-a, set()).add(b)
        adjacency.setdefault(-b, set()).add(a)
    for node in nodes:
        adjacency.setdefault(node, set())
    reverse: dict[int, set[int]] = {node: set() for node in nodes}
    for source, targets in adjacency.items():
        for target in targets:
            reverse[target].add(source)
    visited: set[int] = set()
    order: list[int] = []
    for start in sorted(nodes):
        if start in visited:
            continue
        visited.add(start)
        stack: list[tuple[int, int]] = [(start, 0)]
        while stack:
            node, index = stack[-1]
            neighbours = list(adjacency[node])
            if index < len(neighbours):
                nxt = neighbours[index]
                stack[-1] = (node, index + 1)
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append((nxt, 0))
            else:
                order.append(node)
                stack.pop()
    component: dict[int, int] = {}
    comp_id = 0
    for start in reversed(order):
        if start in component:
            continue
        component[start] = comp_id
        stack = [start]
        while stack:
            node = stack.pop()
            for nxt in reverse[node]:
                if nxt not in component:
                    component[nxt] = comp_id
                    stack.append(nxt)
        comp_id += 1
    unsat = any(
        node in component and -node in component
        and component[node] == component[-node]
        for node in nodes
    )
    return component, unsat


def binary_equivalence_substitution(
    clauses: Sequence[Sequence[int]], nvars: int
) -> tuple[list[Clause], dict[int, tuple[int, bool]], bool]:
    canonical = canonicalize(clauses)
    component, unsat = _scc_of_implication_graph(canonical)
    var_map: dict[int, tuple[int, bool]] = {
        var: (var, False) for var in range(1, nvars + 1)
    }
    if unsat:
        return [], var_map, True
    members: dict[int, list[int]] = {}
    for literal, comp in component.items():
        members.setdefault(comp, []).append(literal)
    for group in members.values():
        representative = min(group, key=lambda lit: (abs(lit), lit < 0))
        rep_var = abs(representative)
        rep_sign = representative > 0
        for literal in group:
            var = abs(literal)
            parity = (literal > 0) != rep_sign
            var_map[var] = (rep_var, parity)
    rewritten: list[Clause] = []
    for clause in canonical:
        new_literals: list[int] = []
        for literal in clause:
            var = abs(literal)
            rep_var, parity = var_map[var]
            new_sign = (literal > 0) != parity
            new_literals.append(rep_var if new_sign else -rep_var)
        new_clause = _canonical_clause(new_literals)
        if new_clause is not None:
            rewritten.append(new_clause)
    rewritten = subsumption_reduce(rewritten)
    if any(len(clause) == 0 for clause in rewritten):
        return [], var_map, True
    return rewritten, var_map, False


def cleanup_clauses_full(
    clauses: Sequence[Sequence[int]], nvars: int
) -> tuple[list[Clause], CleanupMeta]:
    meta = CleanupMeta()
    reduced = subsumption_reduce(clauses)
    reduced = self_subsume_resolution(reduced)
    reduced = subsumption_reduce(reduced)
    if any(len(clause) == 0 for clause in reduced):
        return reduced, meta
    reduced, unit_assignments, unsat = unit_propagate_clauses(reduced)
    meta.assignments.update(unit_assignments)
    if unsat:
        return [()], meta
    reduced, var_map, unsat = binary_equivalence_substitution(reduced, nvars)
    meta.var_map = var_map
    if unsat:
        return [()], meta
    reduced = subsumption_reduce(reduced)
    reduced = self_subsume_resolution(reduced)
    reduced = subsumption_reduce(reduced)
    if any(len(clause) == 0 for clause in reduced):
        return reduced, meta
    try:
        reduced, _removed = _core.rup_reduce(reduced)
        reduced = list(reduced)
    except Exception:
        pass
    reduced = subsumption_reduce(reduced)
    if any(len(clause) == 0 for clause in reduced):
        return reduced, meta
    reduced, bce_stack = blocked_clause_elimination(reduced)
    meta.bce_stack = bce_stack
    return reduced, meta


def finalize_model(
    model: dict[int, bool],
    meta: CleanupMeta,
    nvars: int,
) -> dict[int, bool]:
    if meta.bce_stack:
        model = reconstruct_bce(model, meta.bce_stack)
    original: dict[int, bool] = {}
    if meta.var_map:
        for var in range(1, nvars + 1):
            rep, parity = meta.var_map.get(var, (var, False))
            original[var] = bool(model.get(rep, False)) != parity
    else:
        for var in range(1, nvars + 1):
            original[var] = bool(model.get(var, False))
    for var, value in meta.assignments.items():
        original[var] = value
    return original


__all__ = [
    "CleanupMeta",
    "binary_equivalence_substitution",
    "blocked_clause_elimination",
    "canonicalize",
    "cleanup_clauses",
    "cleanup_clauses_full",
    "finalize_model",
    "reconstruct_bce",
    "self_subsume_resolution",
    "subsumption_reduce",
    "unit_propagate_clauses",
]
