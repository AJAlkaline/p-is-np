"""Polynomial cleanup transforms: full subsumption, self-subsuming resolution,
and blocked-clause elimination with model reconstruction."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from typing import Iterable, Sequence

Clause = tuple[int, ...]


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
    kept_sets: list[set[int]] = []
    for clause in ordered:
        literals = set(clause)
        if any(existing <= literals for existing in kept_sets):
            continue
        kept.append(clause)
        kept_sets.append(literals)
    return kept


def self_subsume_resolution(
    clauses: Sequence[Sequence[int]],
) -> list[Clause]:
    current = subsumption_reduce(clauses)
    while True:
        changed = False
        literal_sets = [set(clause) for clause in current]
        occurrences: dict[int, list[int]] = {}
        for index, literals in enumerate(literal_sets):
            for literal in literals:
                occurrences.setdefault(literal, []).append(index)
        for index, clause in enumerate(current):
            clause_set = literal_sets[index]
            shrink: int | None = None
            for literal in clause:
                if literal not in clause_set:
                    continue
                without = clause_set - {literal}
                for other_index in occurrences.get(-literal, ()):
                    if other_index == index:
                        continue
                    other_without = literal_sets[other_index] - {-literal}
                    if other_without <= without:
                        shrink = literal
                        break
                if shrink is not None:
                    break
            if shrink is not None:
                clause_set.discard(shrink)
                current[index] = tuple(
                    sorted(clause_set, key=lambda x: (abs(x), x < 0))
                )
                changed = True
                break
        if not changed:
            return current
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


__all__ = [
    "blocked_clause_elimination",
    "canonicalize",
    "cleanup_clauses",
    "reconstruct_bce",
    "self_subsume_resolution",
    "subsumption_reduce",
]
