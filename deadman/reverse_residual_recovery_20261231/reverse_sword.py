"""Reverse recursive residual extension of the validated SwordOfOrigin solver."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import time
from pathlib import Path
from types import SimpleNamespace

_HERE = Path(__file__).resolve().parent
_SWORD = _HERE.parent / "sword_of_origin"
sys.path.insert(0, str(_SWORD))

import lucky_seven as ls
import clause_cleanup as cc
import xor_consolidation as xc
from sword_of_origin import SwordOfOrigin, SwordResult, normalize_residual


class ReverseSwordOfOrigin(SwordOfOrigin):
    """SwordOfOrigin with reverse introduction and exact recursive branching.

    Branching is only a resource-control mechanism.  Both values are explored
    when necessary, so an UNSAT result requires two proved-UNSAT children.
    """

    def __init__(
        self,
        nvars: int | None,
        clauses,
        *,
        branch_clause_limit: int = 5000,
        max_branch_depth: int = 64,
        time_limit: float = 280.0,
        local_check_budget: int | None = 20000,
        gates=None,
        preprocess: str = "full",
        global_xor: bool = True,
        residual_anf: bool = True,
        elimination_rup: bool = True,
    ) -> None:
        super().__init__(nvars, clauses, local_check_budget=local_check_budget)
        if preprocess not in {"full", "light", "index"}:
            raise ValueError("preprocess must be 'full', 'light', or 'index'")
        self.preprocess = preprocess
        self.global_xor = global_xor
        self.residual_anf = residual_anf
        self.elimination_rup = elimination_rup
        self.phase = "initialized"
        self.gate_by_output = {
            int(output): (str(kind), tuple(int(lit) for lit in inputs))
            for kind, output, inputs in (gates or ())
            if kind in {"and", "xor", "xor3", "or", "mux", "maj"}
        }
        self.branch_clause_limit = branch_clause_limit
        self.max_branch_depth = max_branch_depth
        self.shared = {
            "started": time.perf_counter(),
            "time_limit": time_limit,
            "branches": 0,
            "branch_unsat": 0,
            "branch_aborts": 0,
            "max_depth": 0,
            "gate_eliminations": 0,
        }

    def _expired(self) -> bool:
        return time.perf_counter() - self.shared["started"] >= self.shared["time_limit"]

    def solve(self) -> SwordResult:
        # This is SwordOfOrigin's initialization, retained so recursion can
        # resume from an already initialized residual without rebuilding it.
        if any(len(clause) == 0 for clause in self.original):
            return self._result("UNSAT", None)
        if not self.original:
            return self._result("SAT", {var: False for var in range(1, self.nvars + 1)})
        self.phase = "initial_cleanup"
        if self.preprocess == "full":
            cleaned, self.cleanup_meta = cc.cleanup_clauses_full(self.original, self.nvars)
        elif self.preprocess == "light":
            self.cleanup_meta = cc.CleanupMeta()
            cleaned = cc.subsumption_reduce(self.original)
            cleaned, units, unit_unsat = cc.unit_propagate_clauses(cleaned)
            self.cleanup_meta.assignments.update(units)
            if unit_unsat:
                cleaned = [()]
        else:
            # Constructor normalization is sufficient here.  Units and other
            # simplifications are handled when their reverse buckets activate.
            self.cleanup_meta = cc.CleanupMeta()
            cleaned = list(self.original)
        self.original = tuple(cleaned)
        if any(len(clause) == 0 for clause in self.original):
            return self._result("UNSAT", None)
        self.phase = "global_xor" if self.global_xor else "global_xor_skipped"
        if self.global_xor:
            xor_info = xc.consolidate_xors(self.nvars, self.original)
        else:
            xor_info = SimpleNamespace(
                basis=[], groups=0, equations=0, covered_clauses=0,
                assignments={}, status="UNKNOWN", model=None,
            )
        self.linear_basis = list(xor_info.basis or [])
        self.stats.xor_groups = xor_info.groups
        self.stats.xor_equations = xor_info.equations
        self.stats.xor_covered = xor_info.covered_clauses
        self.stats.xor_forced = len(xor_info.assignments or {})
        if xor_info.status == "UNSAT":
            return self._result("UNSAT", None)
        if xor_info.status == "SAT":
            return self._result("SAT", self._finalize_model(xor_info.model))

        self.assignments = dict(xor_info.assignments or {})
        initial_clauses = list(self.original)
        if self.assignments:
            reduced = []
            for clause in initial_clauses:
                satisfied = False
                remaining_literals = []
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
                    return self._result("UNSAT", None)
                reduced.append(tuple(remaining_literals))
            initial_clauses = list(normalize_residual(reduced))
        self.phase = "bucket_index"
        self.inactive = []  # retained for API compatibility; buckets are authoritative
        self.pending_by_var = {}
        inactive_counts: dict[int, int] = {}
        for clause in initial_clauses:
            clause_vars = {abs(lit) for lit in clause}
            if not clause_vars:
                return self._result("UNSAT", None)
            activation = max(clause_vars)
            self.pending_by_var.setdefault(activation, []).append(clause)
            for var in clause_vars:
                inactive_counts[var] = inactive_counts.get(var, 0) + 1
        self.pending_total = len(initial_clauses)
        self.inactive_counts = inactive_counts
        self.inactive_vars = set(inactive_counts)
        self.introduced = set()
        # Visit every activation bucket, including buckets owned by variables
        # already forced during preprocessing.  Otherwise their pending clauses
        # can never enter the residual.
        self.remaining = set(range(1, self.nvars + 1))
        self.residual = ()
        self.history = []
        self.max_new = 0
        self.max_total = 0
        self.steps = 0
        self.branch_depth = 0
        self.phase = "reverse_residual"
        return self._solve_residual()

    def _solve_residual(self) -> SwordResult:
        while True:
            if self._expired():
                return self._result("ABORTED", None)
            if self._propagate():
                return self._result("UNSAT", None)
            if self._eliminate_finished():
                return self._result("UNSAT", None)
            unsat, sat_model = self._reconsolidate()
            if unsat:
                return self._result("UNSAT", None)
            if sat_model is not None:
                return self._result("SAT", sat_model)
            if len(self.residual) > self.branch_clause_limit:
                if self.branch_depth < self.max_branch_depth:
                    return self._branch_residual()
                return self._result("ABORTED", None)
            if not self.remaining:
                if self.pending_total:
                    return self._result("ABORTED", None)
                if any(len(clause) == 0 for clause in self.residual):
                    return self._result("UNSAT", None)
                if self.residual:
                    return self._result("ABORTED", None)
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
        return self._result("SAT", self._finalize_model(model))

    def _clone_for_branch(self):
        # Raw input and cleanup reconstruction metadata are immutable here;
        # share them while copying every evolving residual component.
        memo = {
            id(self.raw): self.raw,
            id(self.original): self.original,
            id(getattr(self, "cleanup_meta", None)): getattr(self, "cleanup_meta", None),
            id(self.shared): self.shared,
        }
        return copy.deepcopy(self, memo)

    def _branch_residual(self) -> SwordResult:
        candidates = []
        for var in ls.variables(self.residual):
            if var in self.assignments:
                continue
            pos = sum(var in clause for clause in self.residual)
            neg = sum(-var in clause for clause in self.residual)
            candidates.append((pos + neg, pos * neg, var))
        if not candidates:
            return self._result("ABORTED", None)
        _occurrence, _product, var = max(candidates)
        values = (False, True)
        block = ls.incident_block(self.residual, var)
        if block and all(len(clause) <= 3 for clause in block):
            false_side, true_side = ls.centered_block_sides(block, var)
            if not false_side and not true_side:
                return self._result("UNSAT", None)
            if false_side != true_side:
                values = (true_side,)
            elif false_side:
                values = (False, True)
            else:
                values = (True, False)
        saw_abort = False
        for value in values:
            if self._expired():
                return self._result("ABORTED", None)
            child = self._clone_for_branch()
            child.branch_depth = self.branch_depth + 1
            child.shared["branches"] += 1
            child.shared["max_depth"] = max(child.shared["max_depth"], child.branch_depth)
            # Keep the variable's activation bucket scheduled.  A branch can
            # assign a variable whose pending clauses have not arrived yet;
            # discarding it here would silently strand those clauses.
            child._apply_assignment(var, value)
            result = child._solve_residual()
            if result.status == "SAT":
                return result
            if result.status == "ABORTED":
                saw_abort = True
                child.shared["branch_aborts"] += 1
            elif result.status == "UNSAT":
                child.shared["branch_unsat"] += 1
        return self._result("ABORTED" if saw_abort else "UNSAT", None)

    def _eliminate_finished(self) -> bool:
        # Same exact elimination as SwordOfOrigin, but yield to recursive
        # branching before the live residual can grow without bound.
        while True:
            if len(self.residual) > self.branch_clause_limit:
                return False
            present = ls.variables(self.residual)
            if not present:
                return False
            inactive_vars = self.inactive_vars
            ready = sorted(present - inactive_vars)
            if not ready:
                return False
            raw_candidates = []
            for target in ready:
                raw = self._gate_elimination(self.residual, target)
                used_gate = raw is not None
                if raw is None:
                    raw = ls.eliminate(self.residual, target)
                raw_in_bounds = raw.new_clauses <= 7 and raw.total_after <= self.total_limit
                raw_candidates.append((
                    (0 if raw_in_bounds else 1, raw.new_clauses, raw.total_after,
                     raw.max_width_after, target), target, raw, used_gate,
                ))
            raw_candidates.sort(key=lambda item: item[0])
            _, target, raw, used_gate = raw_candidates[0]
            if used_gate:
                self.shared["gate_eliminations"] += 1
            if self.elimination_rup:
                cleaned, _removed = ls.rup_reduce(raw.after)
            else:
                cleaned = tuple(raw.after)
            new_count = len(set(cleaned) - set(self.residual))
            total_count = len(cleaned)
            if total_count > self.total_limit:
                improved, _certificates = ls.combined_reduce(raw.after, 2000, 3)
                improved_new = len(set(improved) - set(self.residual))
                improved_total = len(improved)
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
            self.stats.max_residual_clauses = max(self.stats.max_residual_clauses, total_count)
            self.stats.max_new_clauses = max(self.stats.max_new_clauses, new_count)
            if any(len(clause) == 0 for clause in self.residual):
                return True

    @staticmethod
    def _gate_definition(kind, var, inputs):
        """Return the exact Tseitin clauses used by CountingCNF."""
        if any(lit in (0, 1) for lit in inputs):
            return None
        if kind == "and":
            a, b = inputs
            return (
                frozenset((-a, -b, var)), frozenset((a, -var)),
                frozenset((b, -var)),
            )
        if kind == "xor":
            a, b = inputs
            return (
                frozenset((-a, -b, -var)), frozenset((a, b, -var)),
                frozenset((a, -b, var)), frozenset((-a, b, var)),
            )
        if kind == "xor3":
            a, b, c = inputs
            return tuple(
                frozenset((
                    -a if av else a, -b if bv else b, -c if cv else c,
                    -var if ((av ^ bv ^ cv) ^ 1) else var,
                ))
                for av in (0, 1) for bv in (0, 1) for cv in (0, 1)
            )
        if kind == "or":
            a, b = inputs
            return (
                frozenset((a, b, -var)), frozenset((-a, var)),
                frozenset((-b, var)),
            )
        if kind == "mux":
            s, a, b = inputs
            return (
                frozenset((-s, -a, var)), frozenset((-s, a, -var)),
                frozenset((s, -b, var)), frozenset((s, b, -var)),
            )
        if kind == "maj":
            a, b, c = inputs
            return (
                frozenset((-a, -b, var)), frozenset((-a, -c, var)),
                frozenset((-b, -c, var)), frozenset((a, b, -var)),
                frozenset((a, c, -var)), frozenset((b, c, -var)),
            )
        return None

    def _gate_elimination(self, clauses, var):
        """Existentially project a fully present functional gate definition.

        This is the same projection as Davis-Putnam elimination, but uses the
        gate's function to avoid resolving its definition clauses pairwise.
        Returns None unless every definition clause is still present verbatim.
        """
        gate = self.gate_by_output.get(var)
        if gate is None:
            return None
        kind, inputs = gate
        definition = self._gate_definition(kind, var, inputs)
        if definition is None:
            return None
        definition_set = set(definition)
        incident = tuple(c for c in clauses if var in c or -var in c)
        incident_sets = {frozenset(c) for c in incident}
        if not definition_set <= incident_sets:
            return None
        before = tuple(clauses)
        uses = tuple(c for c in incident if frozenset(c) not in definition_set)
        expansions = []
        for clause in uses:
            positive = var in clause
            rest = [lit for lit in clause if abs(lit) != var]
            if kind == "and":
                a, b = inputs
                rows = ([rest + [a], rest + [b]] if positive
                        else [rest + [-a, -b]])
            elif kind == "or":
                a, b = inputs
                rows = ([rest + [a, b]] if positive
                        else [rest + [-a], rest + [-b]])
            elif kind == "xor":
                a, b = inputs
                rows = ([rest + [a, b], rest + [-a, -b]] if positive
                        else [rest + [-a, b], rest + [a, -b]])
            elif kind == "mux":
                s, a, b = inputs
                rows = ([rest + [-s, a], rest + [s, b]] if positive
                        else [rest + [-s, -a], rest + [s, -b]])
            elif kind == "maj":
                a, b, c = inputs
                rows = ([rest + [a, b], rest + [a, c], rest + [b, c]]
                        if positive else
                        [rest + [-a, -b], rest + [-a, -c], rest + [-b, -c]])
            elif kind == "xor3":
                a, b, c = inputs
                wanted = 0 if positive else 1
                rows = [
                    rest + [-a if av else a, -b if bv else b, -c if cv else c]
                    for av in (0, 1) for bv in (0, 1) for cv in (0, 1)
                    if (av ^ bv ^ cv) == wanted
                ]
            else:
                return None
            expansions.extend(rows)
        kept = [c for c in clauses if c not in incident]
        after = ls.subsumption_reduce(normalize_residual(kept + expansions))
        positive_count = sum(var in c for c in incident)
        negative_count = sum(-var in c for c in incident)
        return ls.Elimination(
            before=before, after=tuple(after), target=var,
            positive=positive_count, negative=negative_count,
            candidate_pairs=positive_count * negative_count,
            new_clauses=len(set(after) - set(before)),
            total_after=len(after),
            max_width_after=max((len(c) for c in after), default=0),
        )

    @staticmethod
    def _xor_without_anf(nvars, clauses):
        """The exact XOR consolidation pipeline with optional ANF omitted."""
        total = len(clauses)
        if any(len(clause) == 0 for clause in clauses):
            return xc.XorResult("UNSAT", total_clauses=total, reason="empty_clause")
        enriched = xc.local_resolution_recovery(clauses)
        if any(len(clause) == 0 for clause in enriched):
            return xc.XorResult("UNSAT", total_clauses=total, reason="local_resolution_empty")
        clauses = enriched
        if xc.counting_contradiction(nvars, clauses):
            return xc.XorResult("UNSAT", total_clauses=total, reason="counting_contradiction")
        assignments = xc.pure_literal_assignments(clauses)
        equations, groups, covered = xc.recover_xor_groups(nvars, clauses)
        basis = []
        pivots = []
        if equations:
            result = xc.rref_with_pivots(equations, nvars)
            if result is None:
                return xc.XorResult(
                    "UNSAT", groups=groups, equations=len(equations),
                    covered_clauses=len(covered), total_clauses=total,
                    reason="linear_contradiction",
                )
            basis, pivots = result
            while True:
                forced = xc.linear_forced(basis, nvars, assignments)
                if forced is None:
                    return xc.XorResult(
                        "UNSAT", groups=groups, equations=len(equations),
                        covered_clauses=len(covered), total_clauses=total,
                        reason="linear_contradiction",
                    )
                new = {var: value for var, value in forced.items() if var not in assignments}
                if not new:
                    break
                assignments.update(new)
            if len(covered) == len(clauses) and clauses:
                model = xc._linear_model(basis, pivots, nvars, assignments)
                if xc._verify(clauses, model):
                    return xc.XorResult(
                        "SAT", model=model, assignments=assignments,
                        groups=groups, equations=len(equations),
                        covered_clauses=len(covered), total_clauses=total,
                        reason="linear_sat", basis=basis,
                    )
        return xc.XorResult(
            "FORCED" if assignments else "NONE", assignments=assignments,
            groups=groups, equations=len(equations),
            covered_clauses=len(covered), total_clauses=total, basis=basis,
        )

    def _residual_xor_info(self, clauses):
        """Run the exact XOR pipeline on a compact live-variable numbering."""
        variables = sorted(ls.variables(clauses))
        compact = {var: index for index, var in enumerate(variables, 1)}
        mapped = tuple(
            tuple(compact[abs(lit)] if lit > 0 else -compact[abs(lit)] for lit in clause)
            for clause in clauses
        )
        if self.residual_anf:
            info = xc.consolidate_xors(len(variables), mapped)
        else:
            info = self._xor_without_anf(len(variables), mapped)
        if info.assignments:
            info.assignments = {
                variables[var - 1]: value for var, value in info.assignments.items()
            }
        if info.model is not None:
            info.model = {
                variables[var - 1]: value for var, value in info.model.items()
            }
        # Keep basis rows in this compact numbering.  _propagate maps
        # assignments through linear_variables instead of constructing
        # machine-huge global bitmasks at every reverse step.
        info.linear_variables = variables
        return info

    def _propagate(self) -> bool:
        # Sword's propagation with linear operations compacted to variables
        # that actually occur in the residual basis.
        basis = getattr(self, "linear_basis", [])
        while True:
            if any(len(clause) == 0 for clause in self.residual):
                return True
            unit = next((clause[0] for clause in self.residual if len(clause) == 1), None)
            if unit is not None:
                self._apply_assignment(abs(unit), unit > 0)
                continue
            if self.residual:
                unsat, forced_count, _ = self._local_scan(self.residual)
                if unsat:
                    return True
                if forced_count:
                    forced_var = None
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
                linear_variables = getattr(self, "linear_basis_variables", None)
                if linear_variables is None:
                    forced_linear = xc.linear_forced(basis, self.nvars, self.assignments)
                else:
                    compact = {var: index for index, var in enumerate(linear_variables, 1)}
                    local_assignments = {
                        compact[var]: value for var, value in self.assignments.items()
                        if var in compact
                    }
                    local_forced = xc.linear_forced(
                        basis, len(linear_variables), local_assignments,
                    )
                    forced_linear = None if local_forced is None else {
                        linear_variables[var - 1]: value
                        for var, value in local_forced.items()
                    }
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

    def _reconsolidate(self):
        # Reconsolidate the live residual only.  Pending clauses enter this
        # process exactly when their final (highest) variable is introduced.
        if self.residual:
            reduced = cc.subsumption_reduce(self.residual)
            reduced = cc.self_subsume_resolution(reduced)
            reduced = cc.subsumption_reduce(reduced)
            if any(len(clause) == 0 for clause in reduced):
                return True, None
            self.residual = normalize_residual(reduced)
        if not self.residual:
            return False, None
        info = self._residual_xor_info(self.residual)
        self.stats.xor_groups = max(self.stats.xor_groups, info.groups)
        self.stats.xor_equations = max(self.stats.xor_equations, info.equations)
        self.stats.xor_covered = max(self.stats.xor_covered, info.covered_clauses)
        if info.status == "UNSAT":
            return True, None
        if info.assignments:
            new_assignments = {
                var: value for var, value in info.assignments.items()
                if var not in self.assignments and var not in self.inactive_vars
            }
            if new_assignments:
                self.stats.xor_forced += len(new_assignments)
                for var, value in sorted(new_assignments.items()):
                    self._apply_assignment(var, value)
                    self.stats.xor_linear_forcing += 1
        if info.basis:
            self.linear_basis = list(info.basis)
            self.linear_basis_variables = list(info.linear_variables)
        elif getattr(self, "linear_basis_variables", None) is not None:
            # The old compact numbering belongs to the previous residual.
            self.linear_basis = []
            self.linear_basis_variables = None
        # A SAT residual is not a global model while pending clauses remain.
        return False, None

    def _introduce_next(self) -> str:
        # A clause's activation variable is its highest numbered variable.
        # Buckets therefore make reverse introduction O(size of new frontier)
        # instead of scanning every pending circuit clause at every step.
        var = max(self.remaining)
        activated = self.pending_by_var.pop(var, [])
        self.pending_total -= len(activated)
        new_clauses = []
        for clause in activated:
            for member in {abs(lit) for lit in clause}:
                self.inactive_counts[member] -= 1
                if self.inactive_counts[member] == 0:
                    self.inactive_vars.discard(member)
            satisfied, reduced = self._simplify_clause_by_assignments(clause)
            if not satisfied:
                continue
            if not reduced:
                return "UNSAT"
            new_clauses.append(reduced)
        tentative = normalize_residual(list(self.residual) + new_clauses)
        if any(len(clause) == 0 for clause in tentative):
            return "UNSAT"
        if new_clauses:
            unsat, _forced_count, _checkable = self._local_scan(tentative)
            if unsat:
                return "UNSAT"
        self.remaining.remove(var)
        self.introduced.add(var)
        self.stats.introduced_steps += 1
        self.residual = tentative
        boundary_vars = set(ls.variables(self.residual))
        self.stats.max_boundary_variables = max(
            self.stats.max_boundary_variables, len(boundary_vars),
        )
        self.stats.max_residual_clauses = max(
            self.stats.max_residual_clauses, len(self.residual),
        )
        return "OK"
