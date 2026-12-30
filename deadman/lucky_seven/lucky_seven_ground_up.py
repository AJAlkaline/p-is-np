"""Ground-up lucky-seven solver: incremental boundary residual + greedy 2SAT selector.

The prefix is built from the ground up, one input bit at a time.  Introducing
a bit activates every clause whose variables are now all in the introduced
prefix; the bit is added as a boundary variable together with those clauses.
A greedy selector scores candidate next bits using the tentative added residual
and the centered-block two-2SAT local test (local UNSAT implies global UNSAT,
one-sided UNSAT forces a literal).  Variables whose clauses are all active are
removed from the live boundary by exact Davis-Putnam elimination with RUP /
width-3 cleanup, keeping the residual equisatisfiable with the processed
prefix.  The seven-new / total-<=max(7N,|F0|) budgets are preferred for each
elimination; a min-total emergency step keeps the procedure complete.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from dataclasses import dataclass, field
from typing import Sequence

try:
    from . import clause_cleanup as cc
    from . import lucky_seven as ls
    from . import xor_consolidation as xc
except ImportError:
    import clause_cleanup as cc
    import lucky_seven as ls
    import xor_consolidation as xc

Clause = tuple[int, ...]
Residual = tuple[Clause, ...]
Model = dict[int, bool]


@dataclass
class GroundUpStats:
    introduced_steps: int = 0
    eliminations: int = 0
    assignments: int = 0
    local_checks: int = 0
    local_budget_exhausted: bool = False
    max_residual_clauses: int = 0
    max_new_clauses: int = 0
    max_boundary_variables: int = 0
    relaxed_eliminations: int = 0
    xor_groups: int = 0
    xor_equations: int = 0
    xor_covered: int = 0
    xor_forced: int = 0
    xor_linear_forcing: int = 0


@dataclass
class GroundUpResult:
    status: str
    model: Model | None
    method: str
    steps: int
    max_new: int
    max_total: int
    total_limit: int
    stats: GroundUpStats = field(default_factory=GroundUpStats)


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


class GroundUpLuckySeven:
    def __init__(
        self,
        nvars: int | None,
        clauses: Sequence[Sequence[int]],
        *,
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
        self.total_limit = max(7 * nvars, len(self.original))
        if local_check_budget is None:
            local_check_budget = max(1000, 4 * nvars * nvars + 4 * nvars)
        self.local_check_budget = local_check_budget
        self.stats = GroundUpStats()
        self.stats.max_residual_clauses = len(self.original)

    def solve(self) -> GroundUpResult:
        if any(len(clause) == 0 for clause in self.original):
            return self._result("UNSAT", None)
        if not self.original:
            return self._result(
                "SAT", {var: False for var in range(1, self.nvars + 1)}
            )

        cleaned, self.bce_stack = cc.cleanup_clauses(self.original)
        self.original = tuple(cleaned)
        if any(len(clause) == 0 for clause in self.original):
            return self._result("UNSAT", None)

        xor_info = xc.consolidate_xors(self.nvars, self.original)
        self.linear_basis = list(xor_info.basis or [])
        self.stats.xor_groups = xor_info.groups
        self.stats.xor_equations = xor_info.equations
        self.stats.xor_covered = xor_info.covered_clauses
        self.stats.xor_forced = len(xor_info.assignments or {})
        if xor_info.status == "UNSAT":
            return self._result("UNSAT", None)
        if xor_info.status == "SAT":
            model = xor_info.model
            assert model is not None
            return self._result("SAT", self._finalize_model(model))

        self.assignments: Model = dict(xor_info.assignments or {})
        initial_clauses = list(self.original)
        if self.assignments:
            reduced: list[Clause] = []
            for clause in initial_clauses:
                satisfied = False
                remaining_literals: list[int] = []
                for lit in clause:
                    value = self.assignments.get(abs(lit))
                    if value is None:
                        remaining_literals.append(lit)
                    elif value == (lit > 0):
                        satisfied = True
                        break
                if satisfied:
                    continue
                reduced_clause = tuple(remaining_literals)
                if not reduced_clause:
                    return self._result("UNSAT", None)
                reduced.append(reduced_clause)
            initial_clauses = list(normalize_residual(reduced))

        self.inactive: list[Clause] = initial_clauses
        self.introduced: set[int] = set()
        self.remaining: set[int] = set(range(1, self.nvars + 1)) - set(self.assignments)
        self.residual: Residual = ()
        self.history: list[ls.Elimination] = []
        self.max_new = 0
        self.max_total = 0
        self.steps = 0

        while True:
            if self._propagate():
                return self._result("UNSAT", None)
            if self._eliminate_finished():
                return self._result("UNSAT", None)
            unsat, sat_model = self._reconsolidate()
            if unsat:
                return self._result("UNSAT", None)
            if sat_model is not None:
                return self._result("SAT", sat_model)
            if not self.remaining:
                if self.inactive:
                    raise AssertionError("inactive clauses remain with no variables")
                if any(len(clause) == 0 for clause in self.residual):
                    return self._result("UNSAT", None)
                if self.residual:
                    raise AssertionError(("residual remains after all inputs", self.residual))
                break
            status = self._introduce_next()
            if status == "UNSAT":
                return self._result("UNSAT", None)
            self.steps += 1

        base = {
            var: False for var in range(1, self.nvars + 1)
            if var not in self.assignments
        }
        model = ls.lift_model(self.history, base, self.assignments, self.nvars)
        model = self._finalize_model(model)
        return self._result("SAT", model)

    def _finalize_model(self, model: Model) -> Model:
        if getattr(self, "bce_stack", None):
            model = cc.reconstruct_bce(model, self.bce_stack)
        if not ls.verify(self.raw, model):
            raise AssertionError("ground-up model failed original verification")
        return model

    def _result(self, status: str, model: Model | None) -> GroundUpResult:
        return GroundUpResult(
            status=status,
            model=model,
            method="ground_up_boundary_greedy_2sat",
            steps=getattr(self, "steps", 0),
            max_new=getattr(self, "max_new", 0),
            max_total=max(getattr(self, "max_total", 0), len(self.original)),
            total_limit=self.total_limit,
            stats=self.stats,
        )

    def _apply_assignment(self, var: int, value: bool) -> None:
        self.assignments[var] = value
        self.stats.assignments += 1
        self.residual = restrict_residual(self.residual, var, value)

    def _simplify_clause_by_assignments(self, clause: Clause) -> tuple[bool, Clause]:
        remaining: list[int] = []
        for lit in clause:
            var = abs(lit)
            assigned = self.assignments.get(var)
            if assigned is not None:
                if assigned == (lit > 0):
                    return False, ()
                continue
            remaining.append(lit)
        return True, tuple(remaining)

    def _local_scan(self, residual: Residual) -> tuple[bool, int, int]:
        """Return (unsat, forced_count, checkable_count) for centered blocks."""
        variables = sorted(ls.variables(residual))
        forced_count = 0
        checkable = 0
        for var in variables:
            if self.stats.local_checks >= self.local_check_budget:
                self.stats.local_budget_exhausted = True
                break
            block = ls.incident_block(residual, var)
            if not block or any(len(clause) > 3 for clause in block):
                continue
            self.stats.local_checks += 1
            checkable += 1
            false_side, true_side = ls.centered_block_sides(block, var)
            if not false_side and not true_side:
                return True, forced_count, checkable
            if false_side != true_side:
                forced_count += 1
        return False, forced_count, checkable

    def _propagate(self) -> bool:
        basis = getattr(self, "linear_basis", [])
        while True:
            if any(len(clause) == 0 for clause in self.residual):
                return True
            unit = next(
                (clause[0] for clause in self.residual if len(clause) == 1), None
            )
            if unit is not None:
                self._apply_assignment(abs(unit), unit > 0)
                continue
            if self.residual:
                unsat, forced_count, _ = self._local_scan(self.residual)
                if unsat:
                    return True
                if forced_count:
                    forced_var: tuple[int, bool] | None = None
                    for var in sorted(ls.variables(self.residual)):
                        if self.stats.local_checks >= self.local_check_budget:
                            self.stats.local_budget_exhausted = True
                            break
                        block = ls.incident_block(self.residual, var)
                        if not block or any(len(clause) > 3 for clause in block):
                            continue
                        self.stats.local_checks += 1
                        false_side, true_side = ls.centered_block_sides(block, var)
                        if not false_side and not true_side:
                            return True
                        if false_side != true_side:
                            forced_var = (var, true_side)
                            break
                    if forced_var is not None:
                        self._apply_assignment(forced_var[0], forced_var[1])
                        continue
            if basis:
                forced_linear = xc.linear_forced(basis, self.nvars, self.assignments)
                if forced_linear is None:
                    return True
                new_forced = [
                    (var, value) for var, value in forced_linear.items()
                    if var not in self.assignments
                ]
                if new_forced:
                    for var, value in sorted(new_forced):
                        self._apply_assignment(var, value)
                        self.stats.xor_linear_forcing += 1
                    continue
            return False

    def _eliminate_finished(self) -> bool:
        while True:
            present = ls.variables(self.residual)
            if not present:
                return False
            inactive_vars = {
                abs(lit) for clause in self.inactive for lit in clause
            }
            ready = sorted(present - inactive_vars)
            if not ready:
                return False
            raw_candidates = []
            for target in ready:
                raw = ls.eliminate(self.residual, target)
                raw_in_bounds = (
                    raw.new_clauses <= 7 and raw.total_after <= self.total_limit
                )
                raw_candidates.append((
                    (0 if raw_in_bounds else 1, raw.new_clauses, raw.total_after,
                     raw.max_width_after, target),
                    target, raw,
                ))
            raw_candidates.sort(key=lambda item: item[0])
            _, target, raw = raw_candidates[0]
            cleaned, removed = ls.rup_reduce(raw.after)
            new_count = len(set(cleaned) - set(self.residual))
            total_count = len(cleaned)
            width = max((len(clause) for clause in cleaned), default=0)

            if total_count > self.total_limit:
                improved, certificates = ls.combined_reduce(raw.after, 2000, 3)
                improved_new = len(set(improved) - set(self.residual))
                improved_total = len(improved)
                width = max((len(clause) for clause in improved), default=0)
                if (improved_total, improved_new) < (total_count, new_count):
                    cleaned = improved
                    new_count = improved_new
                    total_count = improved_total

            if new_count > 7 or total_count > self.total_limit:
                self.stats.relaxed_eliminations += 1
            self.history.append(raw)
            self.stats.eliminations += 1
            self.residual = cleaned
            self.max_new = max(self.max_new, new_count)
            self.max_total = max(self.max_total, total_count)
            self.stats.max_residual_clauses = max(
                self.stats.max_residual_clauses, total_count
            )
            self.stats.max_new_clauses = max(self.stats.max_new_clauses, new_count)
            if any(len(clause) == 0 for clause in self.residual):
                return True

    def _reconsolidate(self) -> tuple[bool, Model | None]:
        if self.residual:
            reduced_residual = cc.subsumption_reduce(self.residual)
            reduced_residual = cc.self_subsume_resolution(reduced_residual)
            reduced_residual = cc.subsumption_reduce(reduced_residual)
            if any(len(clause) == 0 for clause in reduced_residual):
                return True, None
            self.residual = normalize_residual(reduced_residual)
        merged: list[Clause] = list(self.residual)
        for clause in self.inactive:
            satisfied = False
            remaining_literals: list[int] = []
            for lit in clause:
                value = self.assignments.get(abs(lit))
                if value is None:
                    remaining_literals.append(lit)
                elif value == (lit > 0):
                    satisfied = True
                    break
            if satisfied:
                continue
            if not remaining_literals:
                return True, None
            merged.append(tuple(remaining_literals))
        merged = normalize_residual(merged)
        if not merged:
            return False, None
        info = xc.consolidate_xors(self.nvars, merged)
        self.stats.xor_groups = max(self.stats.xor_groups, info.groups)
        self.stats.xor_equations = max(self.stats.xor_equations, info.equations)
        self.stats.xor_covered = max(self.stats.xor_covered, info.covered_clauses)
        if info.status == "UNSAT":
            return True, None
        if info.assignments:
            new_assignments = {
                var: value for var, value in info.assignments.items()
                if var not in self.assignments
            }
            if new_assignments:
                self.stats.xor_forced += len(new_assignments)
                for var, value in sorted(new_assignments.items()):
                    self._apply_assignment(var, value)
                    self.stats.xor_linear_forcing += 1
        if info.basis:
            combined = list({row for row in list(getattr(self, "linear_basis", [])) + list(info.basis)})
            reduced = xc.rref_with_pivots(combined, self.nvars)
            if reduced is None:
                return True, None
            self.linear_basis = reduced[0]
        if info.status == "SAT" and info.model is not None:
            base = {
                var: info.model.get(var, False)
                for var in range(1, self.nvars + 1)
                if var not in self.assignments
            }
            model = ls.lift_model(self.history, base, self.assignments, self.nvars)
            model = self._finalize_model(model)
            return False, model
        return False, None

    def _introduce_next(self) -> str:
        best = None
        for var in sorted(self.remaining):
            new_clauses: list[Clause] = []
            unsatisfied = False
            for clause in self.inactive:
                unintroduced = {abs(lit) for lit in clause} - self.introduced
                if unintroduced != {var}:
                    continue
                satisfied, reduced = self._simplify_clause_by_assignments(clause)
                if not satisfied:
                    continue
                if not reduced:
                    unsatisfied = True
                    break
                new_clauses.append(reduced)
            if unsatisfied:
                return "UNSAT"
            tentative = normalize_residual(list(self.residual) + new_clauses)
            if any(len(clause) == 0 for clause in tentative):
                return "UNSAT"
            unsat, forced_count, checkable = self._local_scan(tentative)
            if unsat:
                return "UNSAT"
            new_count = len(set(tentative) - set(self.residual))
            total_count = len(tentative)
            in_bounds = new_count <= 7 and total_count <= self.total_limit
            score = (
                0 if in_bounds else 1,
                0 if checkable else 1,
                -forced_count,
                total_count,
                new_count,
                var,
            )
            if best is None or score < best[0]:
                best = (score, var, tentative)
        assert best is not None
        _, var, tentative = best
        self.remaining.remove(var)
        self.introduced.add(var)
        self.stats.introduced_steps += 1
        self.inactive = [
            clause for clause in self.inactive
            if not ({abs(lit) for lit in clause} <= self.introduced)
        ]
        self.residual = tentative
        boundary_vars = set(ls.variables(self.residual))
        self.stats.max_boundary_variables = max(
            self.stats.max_boundary_variables, len(boundary_vars)
        )
        self.stats.max_residual_clauses = max(
            self.stats.max_residual_clauses, len(self.residual)
        )
        return "OK"


def solve_ground_up(
    nvars: int | None,
    clauses: Sequence[Sequence[int]],
    *,
    local_check_budget: int | None = None,
) -> GroundUpResult:
    return GroundUpLuckySeven(
        nvars, clauses, local_check_budget=local_check_budget
    ).solve()


__all__ = [
    "GroundUpLuckySeven",
    "GroundUpResult",
    "GroundUpStats",
    "normalize_residual",
    "restrict_residual",
    "solve_ground_up",
]
