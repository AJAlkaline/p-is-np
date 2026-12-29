"""Exact XOR-coset recovery and GF(2) consolidation for CNF clauses.

Mirrors the XOR handling in skeleton_key/jacsat.py (recover_xors + xor_basis +
linear_step) and skeleton_key/anf_lift.py (parity-coset replacement + RREF),
but self-contained over clause tuples.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass
from typing import Iterable, Sequence

Clause = tuple[int, ...]


@dataclass
class XorResult:
    status: str
    model: dict[int, bool] | None = None
    assignments: dict[int, bool] | None = None
    groups: int = 0
    equations: int = 0
    covered_clauses: int = 0
    total_clauses: int = 0
    reason: str = ""
    basis: list[tuple[int, int]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.assignments is None:
            self.assignments = {}
        if self.basis is None:
            self.basis = []


def counting_contradiction(
    nvars: int, clauses: Sequence[Sequence[int]]
) -> bool:
    supports: list[int] = []
    pos_counts: list[int] = []
    neg_counts: list[int] = []
    for clause in clauses:
        support = 0
        pos = 0
        neg = 0
        for raw in clause:
            lit = int(raw)
            support |= 1 << (abs(lit) - 1)
            if lit > 0:
                pos += 1
            else:
                neg += 1
        supports.append(support)
        pos_counts.append(pos)
        neg_counts.append(neg)
    alo: list[int] = []
    covered = 0
    for index, support in enumerate(supports):
        if neg_counts[index] == 0 and pos_counts[index] >= 1 and not (support & covered):
            alo.append(support)
            covered |= support
    adjacency = [0] * nvars
    for index, support in enumerate(supports):
        if pos_counts[index] == 0 and neg_counts[index] == 2:
            low = support & -support
            first = low.bit_length() - 1
            second = (support ^ low).bit_length() - 1
            adjacency[first] |= 1 << second
            adjacency[second] |= 1 << first
    cliques: set[int] = set()
    for var in range(nvars):
        if not adjacency[var]:
            continue
        candidate = (1 << var) | adjacency[var]
        remaining = candidate
        is_clique = True
        while remaining:
            low = remaining & -remaining
            member = low.bit_length() - 1
            if ((adjacency[member] | low) & candidate) != candidate:
                is_clique = False
                break
            remaining &= remaining - 1
        if is_clique:
            cliques.add(candidate)
    amo: list[int] = []
    covered = 0
    for candidate in sorted(cliques):
        if not (candidate & covered):
            amo.append(candidate)
            covered |= candidate
    lower_cover = 0
    upper_cover = 0
    for support in alo:
        lower_cover |= support
    for support in amo:
        upper_cover |= support
    return (
        bool(alo)
        and bool(amo)
        and lower_cover == upper_cover
        and len(alo) > len(amo)
    )


def recover_xor_groups(
    nvars: int, clauses: Sequence[Sequence[int]]
) -> tuple[list[tuple[int, int]], int, set[int]]:
    groups: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for index, raw in enumerate(clauses):
        clause = tuple(int(lit) for lit in raw)
        if not clause:
            continue
        support = sorted({abs(lit) - 1 for lit in clause})
        if len(support) == 0:
            continue
        mask = 0
        for var in support:
            mask |= 1 << var
        neg_mask = 0
        for lit in clause:
            if lit < 0:
                neg_mask |= 1 << (abs(lit) - 1)
        groups.setdefault((mask, len(support)), []).append((index, neg_mask))
    equations: list[tuple[int, int]] = []
    covered: set[int] = set()
    group_count = 0
    for (mask, k), items in groups.items():
        if k > 0 and len(items) != 1 << (k - 1):
            continue
        patterns = {neg_mask for _, neg_mask in items}
        if len(patterns) != len(items):
            continue
        parities = {neg_mask.bit_count() & 1 for neg_mask in patterns}
        if len(parities) != 1:
            continue
        parity = next(iter(parities))
        equations.append((mask, 1 ^ parity))
        covered.update(index for index, _ in items)
        group_count += 1
    return equations, group_count, covered


def rref_with_pivots(
    equations: Sequence[tuple[int, int]], nvars: int
) -> tuple[list[tuple[int, int]], list[int]] | None:
    rows = [mask | (rhs << nvars) for mask, rhs in equations]
    var_mask = (1 << nvars) - 1
    pivots: list[int] = []
    row_index = 0
    for col in range(nvars):
        bit = 1 << col
        selected = -1
        for index in range(row_index, len(rows)):
            if rows[index] & bit:
                selected = index
                break
        if selected < 0:
            continue
        rows[row_index], rows[selected] = rows[selected], rows[row_index]
        pivot_row = rows[row_index]
        for index in range(len(rows)):
            if index != row_index and (rows[index] & bit):
                rows[index] ^= pivot_row
        pivots.append(col)
        row_index += 1
        if row_index == len(rows):
            break
    clean: list[tuple[int, int]] = []
    for row in rows:
        mask = row & var_mask
        rhs = (row >> nvars) & 1
        if mask == 0:
            if rhs:
                return None
        else:
            clean.append((mask, rhs))
    if len(clean) != len(pivots):
        raise AssertionError("RREF pivot/row mismatch")
    return clean, pivots


def linear_forced(
    equations: Sequence[tuple[int, int]],
    nvars: int,
    assignments: dict[int, bool],
) -> dict[int, bool] | None:
    assigned_mask = 0
    true_values = 0
    for var, value in assignments.items():
        bit = 1 << (var - 1)
        assigned_mask |= bit
        if value:
            true_values |= bit
    reduced: list[tuple[int, int]] = []
    for mask, rhs in equations:
        if mask & assigned_mask:
            parity = (mask & true_values).bit_count() & 1
            new_mask = mask & ~assigned_mask
            new_rhs = rhs ^ parity
            if new_mask == 0:
                if new_rhs:
                    return None
                continue
            reduced.append((new_mask, new_rhs))
        else:
            reduced.append((mask, rhs))
    if not reduced:
        return {}
    result = rref_with_pivots(reduced, nvars)
    if result is None:
        return None
    rows, _ = result
    forced: dict[int, bool] = {}
    for mask, rhs in rows:
        if mask & (mask - 1) == 0:
            var = mask.bit_length()
            forced[var] = bool(rhs)
    return forced


def _linear_model(
    rows: Sequence[tuple[int, int]],
    pivots: Sequence[int],
    nvars: int,
    assignments: dict[int, bool],
) -> dict[int, bool]:
    model = {var: False for var in range(1, nvars + 1)}
    model.update(assignments)
    for (mask, rhs), pivot in zip(rows, pivots):
        variable = pivot + 1
        if variable in assignments:
            continue
        # RREF leaves only free columns besides the pivot; free variables are
        # set to zero, so the pivot equals the right-hand side.
        model[variable] = bool(rhs)
    return model


def _verify(clauses: Sequence[Sequence[int]], model: dict[int, bool]) -> bool:
    for clause in clauses:
        satisfied = False
        for lit in clause:
            value = model.get(abs(int(lit)))
            if value is None:
                return False
            if value == (int(lit) > 0):
                satisfied = True
                break
        if not satisfied:
            return False
    return True


def consolidate_xors(
    nvars: int, clauses: Sequence[Sequence[int]]
) -> XorResult:
    total = len(clauses)
    if any(len(clause) == 0 for clause in clauses):
        return XorResult("UNSAT", total_clauses=total, reason="empty_clause")
    if counting_contradiction(nvars, clauses):
        return XorResult("UNSAT", total_clauses=total, reason="counting_contradiction")
    equations, groups, covered = recover_xor_groups(nvars, clauses)
    if not equations:
        return XorResult("NONE", total_clauses=total)
    result = rref_with_pivots(equations, nvars)
    if result is None:
        return XorResult(
            "UNSAT", groups=groups, equations=len(equations),
            covered_clauses=len(covered), total_clauses=total, reason="linear_contradiction",
        )
    basis, pivots = result
    assignments: dict[int, bool] = {}
    while True:
        forced = linear_forced(basis, nvars, assignments)
        if forced is None:
            return XorResult(
                "UNSAT", groups=groups, equations=len(equations),
                covered_clauses=len(covered), total_clauses=total,
                reason="linear_contradiction",
            )
        new = {var: value for var, value in forced.items() if var not in assignments}
        if not new:
            break
        assignments.update(new)
    if len(covered) == total and total > 0:
        model = _linear_model(basis, pivots, nvars, assignments)
        if _verify(clauses, model):
            return XorResult(
                "SAT", model=model, assignments=assignments,
                groups=groups, equations=len(equations),
                covered_clauses=len(covered), total_clauses=total,
                reason="linear_sat", basis=basis,
            )
    if assignments:
        return XorResult(
            "FORCED", assignments=assignments,
            groups=groups, equations=len(equations),
            covered_clauses=len(covered), total_clauses=total, basis=basis,
        )
    return XorResult(
        "NONE", assignments=assignments,
        groups=groups, equations=len(equations),
        covered_clauses=len(covered), total_clauses=total, basis=basis,
    )


__all__ = [
    "XorResult",
    "consolidate_xors",
    "counting_contradiction",
    "linear_forced",
    "recover_xor_groups",
    "rref_with_pivots",
]
