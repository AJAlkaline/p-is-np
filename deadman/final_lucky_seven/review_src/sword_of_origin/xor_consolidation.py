"""Exact XOR-coset recovery and GF(2) consolidation for CNF clauses.

Mirrors the XOR handling in skeleton_key/jacsat.py (recover_xors + xor_basis +
linear_step) and skeleton_key/anf_lift.py (parity-coset replacement + RREF),
but self-contained over clause tuples.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Iterable, Sequence

_SKELETON_KEY = Path(__file__).resolve().parent.parent / "skeleton_key"
if str(_SKELETON_KEY) not in sys.path:
    sys.path.insert(0, str(_SKELETON_KEY))
try:
    import anf_lift as _anf_lift
except Exception:  # pragma: no cover
    _anf_lift = None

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
    anf_forced: int = 0

    def __post_init__(self) -> None:
        if self.assignments is None:
            self.assignments = {}
        if self.basis is None:
            self.basis = []


def pure_literal_assignments(
    clauses: Sequence[Sequence[int]],
) -> dict[int, bool]:
    positive: set[int] = set()
    negative: set[int] = set()
    for clause in clauses:
        for raw in clause:
            lit = int(raw)
            if lit > 0:
                positive.add(lit)
            else:
                negative.add(-lit)
    assignments: dict[int, bool] = {}
    for var in positive - negative:
        assignments[var] = True
    for var in negative - positive:
        assignments[var] = False
    return assignments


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


def _canonical_clause(literals: Iterable[int]) -> Clause | None:
    lits = set(int(lit) for lit in literals)
    if any(-lit in lits for lit in lits):
        return None
    return tuple(sorted(lits, key=lambda x: (abs(x), x < 0)))


def _subsumption_reduce(clauses: Sequence[Clause]) -> list[Clause]:
    ordered = sorted(set(clauses), key=lambda clause: (len(clause), clause))
    kept: list[Clause] = []
    for clause in ordered:
        target = set(clause)
        if any(set(existing) <= target for existing in kept):
            continue
        kept.append(clause)
    return kept


def local_resolution_recovery(
    clauses: Sequence[Sequence[int]],
) -> list[Clause]:
    """Add sound low-degree resolution consequences to expose hidden XORs.

    Resolves variables with small occurrence neighborhoods (positive count x
    negative count <= 4 and total occurrences <= 4), adding the resolvents as
    implied clauses and subsumption-reducing.  Bounded to at most the initial
    clause count additions so preprocessing remains polynomial.
    """
    current: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = _canonical_clause(raw)
        if clause is None:
            continue
        if clause not in seen:
            seen.add(clause)
            current.append(clause)
    current = _subsumption_reduce(current)
    max_added = len(clauses)
    added = 0
    while added < max_added:
        added_this_round = 0
        variables = sorted({abs(lit) for clause in current for lit in clause})
        for var in variables:
            positive = [clause for clause in current if var in clause]
            negative = [clause for clause in current if -var in clause]
            if not positive or not negative:
                continue
            if len(positive) + len(negative) > 4 or len(positive) * len(negative) > 4:
                continue
            for left in positive:
                for right in negative:
                    resolvent = _canonical_clause(
                        [lit for lit in left if lit != var]
                        + [lit for lit in right if lit != -var]
                    )
                    if resolvent is None or resolvent in seen:
                        continue
                    seen.add(resolvent)
                    current.append(resolvent)
                    added += 1
                    added_this_round += 1
                    if added >= max_added:
                        break
                if added >= max_added:
                    break
            if added >= max_added:
                break
        current = _subsumption_reduce(current)
        if added_this_round == 0 or added >= max_added:
            break
    return current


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


def _rref_packed(rows: Sequence[int], ncols: int) -> list[int]:
    result = list(rows)
    if not result or ncols <= 0:
        return result
    var_mask = (1 << ncols) - 1
    live = 0
    for row in result:
        live |= row
    live &= var_mask
    row_index = 0
    total = len(result)
    while live and row_index < total:
        bit = live & -live
        selected = -1
        holders: list[int] = []
        next_live = 0
        for index in range(row_index, total):
            row = result[index]
            if row & bit:
                if selected < 0:
                    selected = index
                else:
                    holders.append(index)
            else:
                next_live |= row
        if selected < 0:
            break
        result[row_index], result[selected] = result[selected], result[row_index]
        pivot_row = result[row_index]
        for index in holders:
            result[index] ^= pivot_row
            next_live |= result[index]
        for index in range(row_index):
            if result[index] & bit:
                result[index] ^= pivot_row
        row_index += 1
        live = next_live & var_mask
    return result


def bounded_anf_lift(
    nvars: int,
    clauses: Sequence[Sequence[int]],
    equations: Sequence[tuple[int, int]] = (),
    *,
    max_cols: int = 256,
    max_rows: int = 256,
) -> tuple[str, dict[int, bool]]:
    """Bounded ANF/gate lift: returns ('UNSAT'|'FORCED'|'NONE', assignments)."""
    if _anf_lift is None or not clauses:
        return "NONE", {}
    residual = [
        [(abs(int(lit)) - 1, int(lit) > 0) for lit in clause]
        for clause in clauses
    ]
    try:
        built = _anf_lift.build_sparse_system(
            residual, set(equations), nvars,
            max_cols=max_cols, max_rows=max_rows,
            gate_multiples=False, replace_xor=True, replace_gates=False,
        )
    except Exception:
        return "NONE", {}
    if built[0] == "UNSAT":
        return "UNSAT", {}
    rows, col_mono, ncols, _stats = built
    if not rows:
        return "NONE", {}
    reduced = _rref_packed(rows, ncols)
    rhs_bit = 1 << ncols
    lhs_mask = rhs_bit - 1
    forced: dict[int, bool] = {}
    for row in reduced:
        lhs = row & lhs_mask
        rhs = bool(row & rhs_bit)
        if lhs == 0:
            if rhs:
                return "UNSAT", {}
            continue
        if lhs & (lhs - 1):
            continue
        column = lhs.bit_length() - 1
        if column >= len(col_mono):
            continue
        mono = col_mono[column]
        if isinstance(mono, int):
            if mono == 0 or mono & (mono - 1):
                continue
            var0 = mono.bit_length() - 1
        else:
            if len(mono) != 1:
                continue
            var0 = int(mono[0])
        forced[var0 + 1] = rhs
    if forced:
        return "FORCED", forced
    return "NONE", {}


def consolidate_xors(
    nvars: int, clauses: Sequence[Sequence[int]]
) -> XorResult:
    total = len(clauses)
    if any(len(clause) == 0 for clause in clauses):
        return XorResult("UNSAT", total_clauses=total, reason="empty_clause")
    enriched = local_resolution_recovery(clauses)
    if any(len(clause) == 0 for clause in enriched):
        return XorResult("UNSAT", total_clauses=total, reason="local_resolution_empty")
    clauses = enriched
    if counting_contradiction(nvars, clauses):
        return XorResult("UNSAT", total_clauses=total, reason="counting_contradiction")
    pure_assignments = pure_literal_assignments(clauses)
    equations, groups, covered = recover_xor_groups(nvars, clauses)
    basis: list[tuple[int, int]] = []
    pivots: list[int] = []
    assignments: dict[int, bool] = dict(pure_assignments)
    anf_count = 0
    if equations:
        result = rref_with_pivots(equations, nvars)
        if result is None:
            return XorResult(
                "UNSAT", groups=groups, equations=len(equations),
                covered_clauses=len(covered), total_clauses=total,
                reason="linear_contradiction",
            )
        basis, pivots = result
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
        if len(covered) == len(clauses) and len(clauses) > 0:
            model = _linear_model(basis, pivots, nvars, assignments)
            if _verify(clauses, model):
                return XorResult(
                    "SAT", model=model, assignments=assignments,
                    groups=groups, equations=len(equations),
                    covered_clauses=len(covered), total_clauses=total,
                    reason="linear_sat", basis=basis,
                )
    anf_status, anf_forced = bounded_anf_lift(nvars, clauses, equations)
    if anf_status == "UNSAT":
        return XorResult(
            "UNSAT", groups=groups, equations=len(equations),
            covered_clauses=len(covered), total_clauses=total,
            reason="anf_contradiction", basis=basis,
        )
    for var, value in anf_forced.items():
        if var in assignments:
            if assignments[var] != value:
                return XorResult(
                    "UNSAT", groups=groups, equations=len(equations),
                    covered_clauses=len(covered), total_clauses=total,
                    reason="anf_contradiction", basis=basis,
                )
        else:
            assignments[var] = value
            anf_count += 1
    if assignments:
        return XorResult(
            "FORCED", assignments=assignments,
            groups=groups, equations=len(equations),
            covered_clauses=len(covered), total_clauses=total,
            basis=basis, anf_forced=anf_count,
        )
    return XorResult(
        "NONE", assignments=assignments,
        groups=groups, equations=len(equations),
        covered_clauses=len(covered), total_clauses=total,
        basis=basis, anf_forced=anf_count,
    )


__all__ = [
    "XorResult",
    "bounded_anf_lift",
    "consolidate_xors",
    "counting_contradiction",
    "linear_forced",
    "local_resolution_recovery",
    "pure_literal_assignments",
    "recover_xor_groups",
    "rref_with_pivots",
]
