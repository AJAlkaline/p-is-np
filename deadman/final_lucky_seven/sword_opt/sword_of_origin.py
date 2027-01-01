"""sword_of_origin: consolidated ground-up indexed residual 3SAT solver.

Optimized descendant of lucky_seven_ground_up with sound clause cleanup layers:
full subsumption, self-subsuming resolution, unit propagation, binary
equivalence SCC substitution, RUP cleanup, blocked-clause elimination with
model reconstruction, XOR/counting/local-resolution recovery, bounded ANF/gate
lift, incremental boundary residuals, exact Davis-Putnam elimination, and the
greedy centered-block 2SAT selector.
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
class SwordStats:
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
class SwordResult:
    status: str
    model: Model | None
    method: str
    steps: int
    max_new: int
    max_total: int
    total_limit: int
    stats: SwordStats = field(default_factory=SwordStats)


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


class SwordOfOrigin:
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
        self.stats = SwordStats()
        self.stats.max_residual_clauses = len(self.original)

    def solve(self) -> SwordResult:
        if any(len(clause) == 0 for clause in self.original):
            return self._result("UNSAT", None)
        if not self.original:
            return self._result(
                "SAT", {var: False for var in range(1, self.nvars + 1)}
            )

        cleaned, self.cleanup_meta = cc.cleanup_clauses_full(self.original, self.nvars)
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
        # Inactive-clause index: each clause tracks how many of its variables
        # are still unintroduced; when the count drops to 1 the clause is
        # queued under the single variable that would complete it.  This
        # replaces the former O(|remaining| x |inactive|) scan per step.
        self._inactive_occ: dict[int, list[int]] = {}
        self._inactive_unintro: list[int] = []
        self._inactive_live: list[bool] = []
        self._inactive_refs: dict[int, int] = {}
        self._completion: dict[int, list[int]] = {}
        for idx, clause in enumerate(self.inactive):
            clause_vars = {abs(lit) for lit in clause}
            self._inactive_unintro.append(len(clause_vars))
            self._inactive_live.append(True)
            for var in clause_vars:
                self._inactive_occ.setdefault(var, []).append(idx)
                self._inactive_refs[var] = self._inactive_refs.get(var, 0) + 1
        for idx, clause in enumerate(self.inactive):
            if self._inactive_unintro[idx] == 1:
                sole = next(iter({abs(lit) for lit in clause}))
                self._completion.setdefault(sole, []).append(idx)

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
                if any(self._inactive_live):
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
        meta = getattr(self, "cleanup_meta", None)
        if meta is not None:
            model = cc.finalize_model(model, meta, self.nvars)
        if not ls.verify(self.raw, model):
            raise AssertionError("sword_of_origin model failed original verification")
        return model

    def _result(self, status: str, model: Model | None) -> SwordResult:
            return SwordResult(
            status=status,
            model=model,
            method="sword_of_origin",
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

    def _scan_forced(
        self, residual: Residual
    ) -> tuple[bool, list[tuple[int, bool]], int]:
        """One occurrence-indexed centered-block sweep.

        Returns (unsat, forced, checkable).  Every ``(var, value)`` in
        ``forced`` is individually entailed by the current residual (the
        centered-block 2SAT check certifies it), so the whole batch may be
        applied at once -- the former code re-scanned the residual after
        every single forced assignment and rebuilt each variable's incident
        block by scanning all clauses (O(V * C) per sweep).
        """
        occ: dict[int, list[Clause]] = {}
        for clause in residual:
            for lit in clause:
                occ.setdefault(lit, []).append(clause)
        forced: list[tuple[int, bool]] = []
        checkable = 0
        for var in sorted({abs(lit) for lit in occ}):
            if self.stats.local_checks >= self.local_check_budget:
                self.stats.local_budget_exhausted = True
                break
            block = tuple(occ.get(var, ())) + tuple(occ.get(-var, ()))
            if not block or any(len(clause) > 3 for clause in block):
                continue
            self.stats.local_checks += 1
            checkable += 1
            false_side, true_side = ls.centered_block_sides(block, var)
            if not false_side and not true_side:
                return True, forced, checkable
            if false_side != true_side:
                forced.append((var, true_side))
        return False, forced, checkable

    def _propagate(self) -> bool:
        basis = getattr(self, "linear_basis", [])
        while True:
            if any(len(clause) == 0 for clause in self.residual):
                return True
            units: dict[int, bool] = {}
            unit_conflict = False
            for clause in self.residual:
                if len(clause) == 1:
                    lit = clause[0]
                    var, value = abs(lit), lit > 0
                    if var in units and units[var] != value:
                        unit_conflict = True
                        break
                    units[var] = value
            if unit_conflict:
                return True
            if units:
                for var, value in units.items():
                    self._apply_assignment(var, value)
                continue
            if self.residual:
                unsat, forced, _ = self._scan_forced(self.residual)
                if unsat:
                    return True
                if forced:
                    for var, value in forced:
                        if var not in self.assignments:
                            self._apply_assignment(var, value)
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

    #: how many ready candidates get a full trial elimination per step; the
    #: rest are skipped on the cheap pos*neg resolvent estimate (min-fill
    #: style).  Elimination is sound for any choice, so this only affects
    #: the order/quality heuristic, never correctness.
    elim_full_eval: int = 16

    def _inactive_vars(self) -> set[int]:
        return {var for var, refs in self._inactive_refs.items() if refs > 0}

    def _eliminate_finished(self) -> bool:
        while True:
            present = ls.variables(self.residual)
            if not present:
                return False
            ready = sorted(present - self._inactive_vars())
            if not ready:
                return False
            if len(ready) > self.elim_full_eval:
                counts: dict[int, int] = {}
                for clause in self.residual:
                    for lit in clause:
                        counts[lit] = counts.get(lit, 0) + 1
                ready.sort(
                    key=lambda var: (
                        counts.get(var, 0) * counts.get(-var, 0),
                        counts.get(var, 0) + counts.get(-var, 0),
                        var,
                    )
                )
                pool = ready[: self.elim_full_eval]
            else:
                pool = ready
            raw_candidates = []
            for target in pool:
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
        for idx, clause in enumerate(self.inactive):
            if not self._inactive_live[idx]:
                continue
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
        # Split the former monolithic consolidate_xors(merged) call:
        #   * cheap global checks (counting contradiction, syntactic XOR-coset
        #     recovery, pure literals) run on the full merged view;
        #   * the expensive hidden-XOR exposure (local low-degree resolution
        #     recovery, bounded ANF lift) runs only on the small residual.
        # The merged XOR structure barely changes between steps, while the
        # recovery pass is quadratic -- this was the main per-step cost.
        if xc.counting_contradiction(self.nvars, merged):
            return True, None
        equations_m, groups_m, covered_m = xc.recover_xor_groups(self.nvars, merged)
        merged_pure = xc.pure_literal_assignments(merged)
        if self.residual:
            # use_pure=False: the residual is a consequence set, not the full
            # current formula -- pure-literal assignment on it is a decision,
            # not an entailment (a variable pure in the residual can appear
            # with the opposite polarity in live inactive clauses).  Linear
            # and ANF forcings stay sound because residual clauses are
            # implied by the formula.
            info = xc.consolidate_xors(self.nvars, self.residual, use_pure=False)
        else:
            info = xc.XorResult("NONE")
        self.stats.xor_groups = max(self.stats.xor_groups, groups_m, info.groups)
        self.stats.xor_equations = max(
            self.stats.xor_equations, len(equations_m) + info.equations
        )
        self.stats.xor_covered = max(self.stats.xor_covered, len(covered_m), info.covered_clauses)
        if info.status == "UNSAT":
            return True, None
        basis_rows = list({*equations_m, *info.basis})
        if basis_rows:
            combined = list({*getattr(self, "linear_basis", []), *basis_rows})
            reduced_basis = xc.rref_with_pivots(combined, self.nvars)
            if reduced_basis is None:
                return True, None
            self.linear_basis = reduced_basis[0]
        pending_assignments: dict[int, bool] = {}
        for source in (merged_pure, info.assignments or {}):
            for var, value in source.items():
                if var in self.assignments:
                    if self.assignments[var] != value:
                        return True, None
                    continue
                if var in pending_assignments and pending_assignments[var] != value:
                    return True, None
                pending_assignments[var] = value
        if pending_assignments:
            self.stats.xor_forced += len(pending_assignments)
            for var, value in sorted(pending_assignments.items()):
                self._apply_assignment(var, value)
                self.stats.xor_linear_forcing += 1
        # SAT shortcut: the whole merged view is one XOR coset.
        if len(covered_m) == len(merged):
            linear = xc.rref_with_pivots(list({*equations_m, *self.linear_basis}), self.nvars)
            if linear is None:
                return True, None
            rows, pivots = linear
            base_model = xc._linear_model(rows, pivots, self.nvars, self.assignments)
            if ls.verify(merged, base_model):
                base = {
                    var: base_model.get(var, False)
                    for var in range(1, self.nvars + 1)
                    if var not in self.assignments
                }
                model = ls.lift_model(self.history, base, self.assignments, self.nvars)
                model = self._finalize_model(model)
                return False, model
        return False, None

    def _retire_introduced(self, var: int) -> None:
        """Update the inactive-clause index after `var` is introduced."""
        for idx in self._inactive_occ.get(var, ()):
            if not self._inactive_live[idx]:
                continue
            self._inactive_unintro[idx] -= 1
            left = self._inactive_unintro[idx]
            if left == 0:
                self._inactive_live[idx] = False
                for lit in self.inactive[idx]:
                    ref_var = abs(lit)
                    self._inactive_refs[ref_var] -= 1
            elif left == 1:
                for lit in self.inactive[idx]:
                    last_var = abs(lit)
                    if last_var not in self.introduced:
                        self._completion.setdefault(last_var, []).append(idx)
                        break

    def _introduce_next(self) -> str:
        best = None
        # Only variables that complete at least one inactive clause can bring
        # new clauses into the residual; every other variable shares the same
        # tentative residual (itself), so the whole former O(R x I) scan
        # collapses to the completion index plus one fallback evaluation.
        candidates = sorted(
            var for var in self._completion
            if var in self.remaining and self._completion[var]
        )
        for var in candidates:
            new_clauses: list[Clause] = []
            unsatisfied = False
            for idx in self._completion[var]:
                if not self._inactive_live[idx]:
                    continue
                satisfied, reduced = self._simplify_clause_by_assignments(
                    self.inactive[idx]
                )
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
            unsat, forced, checkable = self._scan_forced(tentative)
            if unsat:
                return "UNSAT"
            new_count = len(set(tentative) - set(self.residual))
            total_count = len(tentative)
            in_bounds = new_count <= 7 and total_count <= self.total_limit
            score = (
                0 if in_bounds else 1,
                0 if checkable else 1,
                -len(forced),
                total_count,
                new_count,
                var,
            )
            if best is None or score < best[0]:
                best = (score, var, tentative)
        candidate_set = set(candidates)
        fallback_var = next(
            (var for var in sorted(self.remaining) if var not in candidate_set),
            None,
        )
        if fallback_var is not None:
            tentative = normalize_residual(list(self.residual))
            unsat, forced, checkable = self._scan_forced(tentative)
            if unsat:
                return "UNSAT"
            total_count = len(tentative)
            in_bounds = total_count <= self.total_limit
            score = (
                0 if in_bounds else 1,
                0 if checkable else 1,
                -len(forced),
                total_count,
                0,
                fallback_var,
            )
            if best is None or score < best[0]:
                best = (score, fallback_var, tentative)
        assert best is not None
        _, var, tentative = best
        self.remaining.remove(var)
        self.introduced.add(var)
        self.stats.introduced_steps += 1
        self._retire_introduced(var)
        self.residual = tentative
        boundary_vars = set(ls.variables(self.residual))
        self.stats.max_boundary_variables = max(
            self.stats.max_boundary_variables, len(boundary_vars)
        )
        self.stats.max_residual_clauses = max(
            self.stats.max_residual_clauses, len(self.residual)
        )
        return "OK"


def solve_sword_of_origin(
    nvars: int | None,
    clauses: Sequence[Sequence[int]],
    *,
    local_check_budget: int | None = None,
) -> SwordResult:
    return SwordOfOrigin(
        nvars, clauses, local_check_budget=local_check_budget
    ).solve()


parse_dimacs = ls.parse_dimacs
read_dimacs = ls.read_dimacs
format_dimacs = ls.format_dimacs

__all__ = [
    "SwordOfOrigin",
    "SwordResult",
    "SwordStats",
    "format_dimacs",
    "normalize_residual",
    "parse_dimacs",
    "read_dimacs",
    "restrict_residual",
    "solve_sword_of_origin",
]
