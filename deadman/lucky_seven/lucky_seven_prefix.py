"""Lucky-seven variation: recursive prefix residuals with a greedy 2SAT selector.

This is the poly_residual-style Shannon residual construction (restrict a
variable at each level, memoize syntactically identical residuals) with the
local centered-block two-2SAT test from the 20261228 attempts used both as a
forced-literal propagator and as a greedy selector of the next branching
variable.

Prefix restriction never adds clauses, so every residual has at most the
initial clause count; for inputs with <= 7N clauses the lucky-seven total bound
is therefore maintained automatically.  The cost is the number of recursive
states; memoization and the greedy 2SAT selector are heuristics, not a
universal polynomial bound.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass, field
from typing import Sequence

try:
    from . import lucky_seven as ls
except ImportError:
    import lucky_seven as ls

Clause = tuple[int, ...]
Residual = tuple[Clause, ...]
Model = dict[int, bool]


@dataclass
class PrefixStats:
    states: int = 0
    memo_hits: int = 0
    branch_nodes: int = 0
    unit_assignments: int = 0
    pure_assignments: int = 0
    forced_2sat_assignments: int = 0
    local_checks: int = 0
    max_residual_clauses: int = 0
    max_depth: int = 0
    local_budget_exhausted: bool = False


@dataclass
class PrefixResult:
    status: str
    model: Model | None
    method: str
    states: int
    memo_hits: int
    branch_nodes: int
    max_residual_clauses: int
    max_depth: int
    total_limit: int
    stats: PrefixStats = field(default_factory=PrefixStats)


def normalize_residual(clauses: Sequence[Sequence[int]]) -> Residual:
    result: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = ls.canon_clause(int(lit) for lit in raw)
        if clause is None or clause in seen:
            continue
        seen.add(clause)
        result.append(clause)
    return tuple(sorted(result))


def restrict_residual(residual: Residual, var: int, value: bool) -> Residual:
    satisfied = var if value else -var
    result: list[Clause] = []
    for clause in residual:
        if satisfied in clause:
            continue
        result.append(tuple(lit for lit in clause if lit != -satisfied))
    return normalize_residual(result)


class PrefixLuckySeven:
    def __init__(
        self,
        nvars: int | None,
        clauses: Sequence[Sequence[int]],
        *,
        use_pure_literals: bool = False,
        local_check_budget: int | None = None,
    ) -> None:
        raw = tuple(tuple(int(lit) for lit in clause) for clause in clauses)
        if nvars is None:
            nvars = max((abs(lit) for clause in raw for lit in clause), default=0)
        if nvars < 0:
            raise ValueError("nvars must be non-negative")
        for clause in raw:
            for lit in clause:
                if lit == 0 or abs(lit) > nvars:
                    raise ValueError(("bad literal", lit, nvars))
        self.nvars = nvars
        self.raw = raw
        self.original = normalize_residual(raw)
        self.use_pure_literals = use_pure_literals
        self.total_limit = max(7 * nvars, len(self.original))
        if local_check_budget is None:
            local_check_budget = max(1000, 4 * nvars * nvars + 4 * nvars)
        self.local_check_budget = local_check_budget
        self.stats = PrefixStats()
        self.stats.max_residual_clauses = len(self.original)
        self.memo: dict[Residual, Model | None] = {}

    def solve(self) -> PrefixResult:
        model = self._search(self.original, 0)
        if model is None:
            return PrefixResult(
                status="UNSAT",
                model=None,
                method="prefix_residual_greedy_2sat",
                states=self.stats.states,
                memo_hits=self.stats.memo_hits,
                branch_nodes=self.stats.branch_nodes,
                max_residual_clauses=self.stats.max_residual_clauses,
                max_depth=self.stats.max_depth,
                total_limit=self.total_limit,
                stats=self.stats,
            )
        complete = {var: model.get(var, False) for var in range(1, self.nvars + 1)}
        if not ls.verify(self.raw, complete):
            raise AssertionError("prefix solver model failed original verification")
        return PrefixResult(
            status="SAT",
            model=complete,
            method="prefix_residual_greedy_2sat",
            states=self.stats.states,
            memo_hits=self.stats.memo_hits,
            branch_nodes=self.stats.branch_nodes,
            max_residual_clauses=self.stats.max_residual_clauses,
            max_depth=self.stats.max_depth,
            total_limit=self.total_limit,
            stats=self.stats,
        )

    def _search(self, residual: Residual, depth: int) -> Model | None:
        self.stats.max_depth = max(self.stats.max_depth, depth)
        self.stats.max_residual_clauses = max(
            self.stats.max_residual_clauses, len(residual)
        )
        cached = self.memo.get(residual, "missing")
        if cached != "missing":
            self.stats.memo_hits += 1
            return None if cached is None else dict(cached)
        self.stats.states += 1

        if any(len(clause) == 0 for clause in residual):
            self.memo[residual] = None
            return None
        if not residual:
            self.memo[residual] = {}
            return {}

        scope0 = ls.variables(residual)
        forced: Model = {}
        current = residual
        testable: list[int] = []
        local_complete = True

        while True:
            if any(len(clause) == 0 for clause in current):
                self.memo[residual] = None
                return None
            if not current:
                model = {var: forced.get(var, False) for var in scope0}
                self.memo[residual] = model
                return dict(model)

            unit = next((clause[0] for clause in current if len(clause) == 1), None)
            if unit is not None:
                var = abs(unit)
                value = unit > 0
                forced[var] = value
                self.stats.unit_assignments += 1
                current = restrict_residual(current, var, value)
                continue

            if self.use_pure_literals:
                signs: dict[int, set[bool]] = {}
                for clause in current:
                    for lit in clause:
                        signs.setdefault(abs(lit), set()).add(lit > 0)
                pure = next(
                    (
                        (var, next(iter(values)))
                        for var, values in signs.items()
                        if len(values) == 1
                    ),
                    None,
                )
                if pure is not None:
                    var, value = pure
                    forced[var] = value
                    self.stats.pure_assignments += 1
                    current = restrict_residual(current, var, value)
                    continue

            present = ls.variables(current)
            testable = []
            forced_2sat: tuple[int, bool] | None = None
            block_unsat = False
            local_complete = True
            for var in sorted(present):
                if self.stats.local_checks >= self.local_check_budget:
                    self.stats.local_budget_exhausted = True
                    local_complete = False
                    break
                block = ls.incident_block(current, var)
                if not block or any(len(clause) > 3 for clause in block):
                    continue
                self.stats.local_checks += 1
                false_side, true_side = ls.centered_block_sides(block, var)
                if not false_side and not true_side:
                    block_unsat = True
                    break
                if false_side != true_side:
                    forced_2sat = (var, true_side)
                    break
                testable.append(var)
            if block_unsat:
                self.memo[residual] = None
                return None
            if forced_2sat is not None:
                var, value = forced_2sat
                forced[var] = value
                self.stats.forced_2sat_assignments += 1
                current = restrict_residual(current, var, value)
                continue
            break

        present = sorted(ls.variables(current))
        if not present:
            model = {var: forced.get(var, False) for var in scope0}
            self.memo[residual] = model
            return dict(model)

        pool = sorted(testable) if (local_complete and testable) else present
        best: tuple[tuple[int, int, int, int], int, bool, Residual, Residual] | None = None
        for var in pool:
            occurrences = sum(
                1 for clause in current if var in clause or -var in clause
            )
            refuted = sum(1 for clause in current if len(clause) == 0)
            child_false = restrict_residual(current, var, False)
            child_true = restrict_residual(current, var, True)
            count_false = len(child_false)
            count_true = len(child_true)
            score = (
                max(count_false, count_true),
                count_false + count_true,
                -occurrences,
                var,
            )
            value = count_false <= count_true
            if best is None or score < best[0]:
                best = (score, var, value, child_false, child_true)
        assert best is not None
        _, var, preferred, child_false, child_true = best
        self.stats.branch_nodes += 1

        for value in (preferred, not preferred):
            child = child_false if value is False else child_true
            child_model = self._search(child, depth + 1)
            if child_model is not None:
                model = dict(forced)
                model[var] = value
                model.update(child_model)
                for scope_var in scope0:
                    model.setdefault(scope_var, False)
                self.memo[residual] = model
                return dict(model)
        self.memo[residual] = None
        return None


def solve_prefix(
    nvars: int | None,
    clauses: Sequence[Sequence[int]],
    *,
    use_pure_literals: bool = False,
    local_check_budget: int | None = None,
) -> PrefixResult:
    return PrefixLuckySeven(
        nvars,
        clauses,
        use_pure_literals=use_pure_literals,
        local_check_budget=local_check_budget,
    ).solve()


__all__ = [
    "PrefixLuckySeven",
    "PrefixResult",
    "PrefixStats",
    "normalize_residual",
    "restrict_residual",
    "solve_prefix",
]
