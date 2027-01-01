"""Streaming circuit build + solve support for sword_of_origin.

Two-pass streaming:
  1. CountingCNF runs the circuit builder once, recording only the last clause
     index in which each variable appears (no clause storage).
  2. StreamingCNF runs the same deterministic builder again and feeds clauses
     directly into StreamingSword, which keeps only the live boundary residual
     and eliminates variables when their last clause has arrived.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from array import array
from bisect import bisect_left
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LAB = _HERE.parent / "lab"
_RFC = _LAB / "rfc6979lab"
for _p in (_HERE, _LAB, _RFC):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lucky_seven as ls  # noqa: E402
import clause_cleanup as cc  # noqa: E402

try:  # optional word-level carry engines (lifted adders + GF(2) parities)
    import carry_lift as _carry_lift  # noqa: E402
except Exception:  # pragma: no cover
    _carry_lift = None

from rfc6979lab import sha256_cnf as sha_mod  # noqa: E402
CNF = sha_mod.CNF


def _build_gate_tables():
    tables = {
        "and": [(a, b, a & b) for a in (0, 1) for b in (0, 1)],
        "xor": [(a, b, a ^ b) for a in (0, 1) for b in (0, 1)],
        "or": [(a, b, a | b) for a in (0, 1) for b in (0, 1)],
        "mux": [(s, a, b, a if s else b)
                for s in (0, 1) for a in (0, 1) for b in (0, 1)],
        "maj": [(a, b, c, 1 if a + b + c >= 2 else 0)
                for a in (0, 1) for b in (0, 1) for c in (0, 1)],
        "xor3": [(a, b, c, a ^ b ^ c)
                 for a in (0, 1) for b in (0, 1) for c in (0, 1)],
        "fa": [(a, b, c, a ^ b ^ c, 1 if a + b + c >= 2 else 0)
               for a in (0, 1) for b in (0, 1) for c in (0, 1)],
    }
    return tables


_GATE_TABLES = _build_gate_tables()


class MinimalGates:
    """Direct compact CNF encodings for OR, MUX, MAJ and FA."""

    def _register_gate(self, kind, output, *inputs):
        return

    def XOR3(self, a, b, c):
        if a == 0:
            return self.XOR(b, c)
        if a == 1:
            return self.notl(self.XOR(b, c))
        if b == 0:
            return self.XOR(a, c)
        if b == 1:
            return self.notl(self.XOR(a, c))
        if c == 0:
            return self.XOR(a, b)
        if c == 1:
            return self.notl(self.XOR(a, b))
        if a == b:
            return c
        if a == -b:
            return self.notl(c)
        if a == c:
            return b
        if a == -c:
            return self.notl(b)
        if b == c:
            return a
        if b == -c:
            return self.notl(a)
        o = self.var()
        self._register_gate("xor3", o, a, b, c)
        for av in (0, 1):
            for bv in (0, 1):
                for cv in (0, 1):
                    wrong = (av ^ bv ^ cv) ^ 1
                    self.add_clause([
                        -a if av else a,
                        -b if bv else b,
                        -c if cv else c,
                        -o if wrong else o,
                    ])
        return o

    def OR(self, a, b):
        if a == 1 or b == 1:
            return 1
        if a == 0:
            return b
        if b == 0:
            return a
        if a == b:
            return a
        if a == -b:
            return 1
        o = self.var()
        self._register_gate("or", o, a, b)
        self.add_clause([a, b, self.notl(o)])
        self.add_clause([self.notl(a), o])
        self.add_clause([self.notl(b), o])
        return o

    def MUX(self, s, a, b):
        if s == 1:
            return a
        if s == 0:
            return b
        if a == b:
            return a
        if a == 1 and b == 0:
            return s
        if a == 0 and b == 1:
            return self.notl(s)
        o = self.var()
        self._register_gate("mux", o, s, a, b)
        self.add_clause([self.notl(s), self.notl(a), o])
        self.add_clause([self.notl(s), a, self.notl(o)])
        self.add_clause([s, self.notl(b), o])
        self.add_clause([s, b, self.notl(o)])
        return o

    def MAJ(self, a, b, c):
        if a == 0:
            return self.AND(b, c)
        if a == 1:
            return self.OR(b, c)
        if b == 0:
            return self.AND(a, c)
        if b == 1:
            return self.OR(a, c)
        if c == 0:
            return self.AND(a, b)
        if c == 1:
            return self.OR(a, b)
        if a == b:
            return a
        if a == -b:
            return c
        if a == c:
            return a
        if a == -c:
            return b
        if b == c:
            return b
        if b == -c:
            return a
        o = self.var()
        self._register_gate("maj", o, a, b, c)
        self.add_clause([self.notl(a), self.notl(b), o])
        self.add_clause([self.notl(a), self.notl(c), o])
        self.add_clause([self.notl(b), self.notl(c), o])
        self.add_clause([a, b, self.notl(o)])
        self.add_clause([a, c, self.notl(o)])
        self.add_clause([b, c, self.notl(o)])
        return o

    def FA(self, a, b, c):
        return self.XOR3(a, b, c), self.MAJ(a, b, c)


class CountingCNF(MinimalGates, CNF):
    """CNF that stores only last-use per variable (no clauses)."""

    def __init__(self) -> None:
        self.n = 1
        self.clauses = []
        self.saved_clauses: list[tuple[int, ...]] = []
        self.all_gates: list[tuple[str, int, tuple[int, ...]]] = []
        self.fa_gates: list[tuple[str, int, tuple[int, ...]]] = []
        self.last_use = array("i", [-1, -1])
        self.clause_count = 0

    def var(self) -> int:
        self.n += 1
        self.last_use.append(-1)
        return self.n

    def _register_gate(self, kind, output, *inputs):
        self.all_gates.append((kind, output, tuple(inputs)))

    def record_fa_chain(self, chain):
        for a, b, cin, s, cout in chain:
            self.fa_gates.append(("fa", cout, (a, b, cin, s)))

    def AND(self, a, b):
        before = self.n
        o = CNF.AND(self, a, b)
        if self.n > before:
            self.all_gates.append(("and", o, (a, b)))
        return o

    def XOR(self, a, b):
        before = self.n
        o = CNF.XOR(self, a, b)
        if self.n > before:
            self.all_gates.append(("xor", o, (a, b)))
        return o

    def _emit(self, clause) -> None:
        index = self.clause_count
        self.clause_count += 1
        self.saved_clauses.append(tuple(int(lit) for lit in clause))
        for literal in clause:
            var = abs(int(literal))
            if var >= len(self.last_use):
                self.last_use.extend([-1] * (var + 1 - len(self.last_use)))
            self.last_use[var] = index

    def add_clause(self, lits) -> None:
        seen = set()
        out = []
        for literal in lits:
            if literal == 1:
                return
            if literal == 0:
                continue
            literal = int(literal)
            if -literal in seen:
                return
            if literal not in seen:
                seen.add(literal)
                out.append(literal)
        if not out:
            u = self.var()
            self._emit([u])
            self._emit([-u])
            return
        self._emit(out)


class StreamingCNF(MinimalGates, CNF):
    """CNF whose variable creation and clauses feed directly into StreamingSword."""

    def __init__(self, solver: "StreamingSword") -> None:
        self.n = 1
        self.clauses = []
        self.solver = solver

    def var(self) -> int:
        self.n += 1
        self.solver.register_variable(self.n)
        return self.n

    def _register_gate(self, kind, output, *inputs):
        self.solver.register_gate(output, kind, *inputs)

    def AND(self, a, b):
        if a == 0 or b == 0:
            return 0
        if a == 1:
            return b
        if b == 1:
            return a
        if a == b:
            return a
        if a == -b:
            return 0
        o = self.var()
        self.solver.register_gate(o, "and", a, b)
        self.add_clause([self.notl(a), self.notl(b), o])
        self.add_clause([a, -o])
        self.add_clause([b, -o])
        return o

    def XOR(self, a, b):
        if a == b:
            return 0
        if a == -b:
            return 1
        if a == 0:
            return b
        if a == 1:
            return self.notl(b)
        if b == 0:
            return a
        if b == 1:
            return self.notl(a)
        o = self.var()
        self.solver.register_gate(o, "xor", a, b)
        self.add_clause([-a, -b, -o])
        self.add_clause([a, b, -o])
        self.add_clause([a, -b, o])
        self.add_clause([-a, b, o])
        return o

    def add_clause(self, lits) -> None:
        seen = set()
        out = []
        for literal in lits:
            if literal == 1:
                return
            if literal == 0:
                continue
            literal = int(literal)
            if -literal in seen:
                return
            if literal not in seen:
                seen.add(literal)
                out.append(literal)
        if not out:
            u = self.var()
            self.solver.add_clause((u,))
            self.solver.add_clause((-u,))
            return
        self.solver.add_clause(tuple(out))


class StreamingSword:
    """Incremental exact DP elimination ordered by variable last-use."""

    def __init__(
        self,
        nvars: int,
        last_use: array,
        total_clauses: int,
        prefix_vars: set[int] | None = None,
        full_clauses: list[tuple[int, ...]] | None = None,
        all_gates: list[tuple[str, int, tuple[int, ...]]] | None = None,
        use_carry_lift: bool = False,
        carry_gf2_budget: int | None = 100_000,
    ) -> None:
        self.gates = all_gates or []
        self.gate_incidence: dict[int, list[int]] = {}
        for gid, (gkind, gout, ginputs) in enumerate(self.gates):
            seen_vars = set()
            for lit in (gout,) + ginputs:
                v = abs(lit)
                if v > 1 and v not in seen_vars:
                    seen_vars.add(v)
                    self.gate_incidence.setdefault(v, []).append(gid)
        self.full_clauses = full_clauses
        self.full_pos: dict[int, list[int]] = {}
        self.full_neg: dict[int, list[int]] = {}
        if full_clauses is not None:
            for idx, clause in enumerate(full_clauses):
                for lit in clause:
                    if lit > 0:
                        self.full_pos.setdefault(lit, []).append(idx)
                    else:
                        self.full_neg.setdefault(-lit, []).append(idx)
        self.nvars = nvars
        self.total_clauses = total_clauses
        self.last_use = last_use
        self.clause_index = 0
        self.local_check_budget = 2000
        self.local_checks = 0
        self.unsat = False
        self.clauses: dict[int, tuple[int, ...]] = {}
        self.clause_set: set[tuple[int, ...]] = set()
        self.occ_pos: dict[int, set[int]] = {}
        self.occ_neg: dict[int, set[int]] = {}
        self.next_id = 0
        self.history: list[tuple[int, tuple[tuple[int, ...], ...]]] = []
        self.head = array("i", [-1]) * (total_clauses + 1)
        self.next_var = array("i", [-1]) * (nvars + 1)
        for var in range(2, nvars + 1):
            if var >= len(last_use):
                break
            last = last_use[var]
            if last >= 0:
                self.next_var[var] = self.head[last]
                self.head[last] = var
        self.prefix_vars: set[int] = set(prefix_vars or ())
        self.boundary: set[int] = set()
        self.prefix_ladder: list[dict[str, int]] = []
        self.prefix_map: dict[int, dict[str, int]] = {}
        self.max_boundary = 0
        self.max_active_clauses = 0
        self.cleanup_threshold = 8192
        self.cleanup_events = 0
        self.ready_vars: set[int] = set()
        self.blocked_vars: set[int] = set()
        self.ready_batch = 64
        self.gate_def: dict[int, tuple[str, tuple[int, ...], tuple[frozenset[int], ...]]] = {}
        self.gate_users: dict[int, set[int]] = {}
        self.gate_pending: dict[int, int] = {}
        self.assignments: dict[int, bool] = {}
        self.introduced_flag = bytearray(nvars + 1)
        self.total_limit = 7 * nvars
        self.tracking_step = False
        self.step_added = 0
        self.max_step_new = 0
        self.relaxed_steps = 0
        self.residual_steps = 0
        self.decisions = 0
        self.decision_limit = 64
        self.decision_guess = True
        self.guess_decisions = 0
        self.forced_decisions = 0
        self.common_decisions = 0
        self.guess_log: list[tuple[int, bool, int, int]] = []
        self.guess_hint: dict[int, bool] | None = None
        self.rng = None
        self.nogoods: list[tuple[int, ...]] = []
        self.decided_guesses: list[int] = []
        self.defer_decisions = False
        self.deferred: set[int] = set()
        self.probe_budget = 50000
        self.prefer_prefix = False
        self.use_binary_scc = False
        self.pb_terms: list[tuple[int, int]] | None = None
        self.pb_rhs = 0
        self.binary_clauses: list[tuple[int, int]] = []
        self._bin_rows = None
        self._bin_cols = None
        if full_clauses is not None:
            self.binary_clauses = [tuple(cl) for cl in full_clauses if len(cl) == 2]
        self.tail_start: int | None = None
        # Word-level carry engines (opt-in): lifted Z/2^n adder PB rows +
        # GF(2) parity RREF over xor/xor3 gates.  Every derived assignment is
        # entailed, so this strictly strengthens propagation without
        # affecting soundness; it exists to convert carry-chain guesses into
        # forced assignments (see carry_lift.py / REVIEW.md).
        self.carry = None
        if use_carry_lift and _carry_lift is not None and self.gates:
            self.carry = _carry_lift.CarryLift.from_gate_records(
                self.gates, gf2_budget=carry_gf2_budget
            )
        self._carry_dirty: set[int] = set()

    def register_gate(self, var: int, kind: str, *inputs: int) -> None:
        if kind == "and":
            a, b = inputs
            clauses = (
                frozenset((-a, -b, var)),
                frozenset((a, -var)),
                frozenset((b, -var)),
            )
        elif kind == "xor":
            a, b = inputs
            clauses = (
                frozenset((-a, -b, -var)),
                frozenset((a, b, -var)),
                frozenset((a, -b, var)),
                frozenset((-a, b, var)),
            )
        elif kind == "xor3":
            a, b, c = inputs
            clauses = tuple(
                frozenset((
                    -a if av else a,
                    -b if bv else b,
                    -c if cv else c,
                    -var if ((av ^ bv ^ cv) ^ 1) else var,
                ))
                for av in (0, 1)
                for bv in (0, 1)
                for cv in (0, 1)
            )
        elif kind == "or":
            a, b = inputs
            clauses = (
                frozenset((a, b, -var)),
                frozenset((-a, var)),
                frozenset((-b, var)),
            )
        elif kind == "mux":
            s, a, b = inputs
            clauses = (
                frozenset((-s, -a, var)),
                frozenset((-s, a, -var)),
                frozenset((s, -b, var)),
                frozenset((s, b, -var)),
            )
        elif kind == "maj":
            a, b, c = inputs
            clauses = (
                frozenset((-a, -b, var)),
                frozenset((-a, -c, var)),
                frozenset((-b, -c, var)),
                frozenset((a, b, -var)),
                frozenset((a, c, -var)),
                frozenset((b, c, -var)),
            )
        else:
            return
        self.gate_def[var] = (kind, inputs, clauses)
        for input_var in {abs(lit) for lit in inputs}:
            if input_var > 1:
                self.gate_users.setdefault(input_var, set()).add(var)

    def _release_gate(self, var: int, gate: tuple) -> None:
        self.gate_def.pop(var, None)
        _, inputs, _ = gate
        for input_var in {abs(lit) for lit in inputs}:
            users = self.gate_users.get(input_var)
            if users is not None:
                users.discard(var)
                if not users:
                    self.gate_users.pop(input_var, None)
                    if input_var in self.blocked_vars:
                        self.blocked_vars.discard(input_var)
                        if input_var in self.boundary and input_var not in self.assignments:
                            self.ready_vars.add(input_var)

    def _invalidate_dependents(self, var: int) -> None:
        users = self.gate_users.pop(var, None)
        if not users:
            return
        for out in tuple(users):
            gate = self.gate_def.get(out)
            if gate is not None:
                self._release_gate(out, gate)

    def _add_expanded(self, literals: list[int]) -> None:
        literal_set = set(literals)
        if any(-lit in literal_set for lit in literal_set):
            return
        if not literal_set:
            self.unsat = True
            return
        clause = tuple(sorted(literal_set, key=lambda x: (abs(x), x < 0)))
        if not self._is_subsumed(clause):
            self._add_active(clause)
            if self.tracking_step:
                self.step_added += 1

    def _post_step(self) -> None:
        self.tracking_step = False
        new_count = self.step_added
        if new_count > self.max_step_new:
            self.max_step_new = new_count
        if new_count > 7:
            self.relaxed_steps += 1
        if len(self.clauses) >= self.cleanup_threshold:
            self._cleanup_active()

    def _assign_variable(self, var: int, value: bool) -> None:
        if var in self.assignments:
            return
        self.assignments[var] = value
        if self.carry is not None:
            self._carry_dirty.add(var)
        incident_ids = set(self.occ_pos.get(var, ())) | set(
            self.occ_neg.get(var, ())
        )
        incident = tuple(self.clauses[cid] for cid in incident_ids)
        gate = self.gate_def.get(var)
        if gate is not None:
            self._release_gate(var, gate)
        self._invalidate_dependents(var)
        for cid in incident_ids:
            self._remove_active(cid)
        self.boundary.discard(var)
        self.ready_vars.discard(var)
        self.blocked_vars.discard(var)
        if var in self.prefix_map:
            self.prefix_map[var]["eliminated_at"] = self.clause_index
        for clause in incident:
            literal = var if value else -var
            if literal in clause:
                continue
            rest = [lit for lit in clause if lit != -literal]
            self._add_expanded(rest)
            if self.unsat:
                return

    def _propagate_finished(self) -> None:
        while not self.unsat:
            changed = False
            for clause in self.clauses.values():
                if len(clause) != 1:
                    continue
                literal = clause[0]
                var = abs(literal)
                if var in self.boundary and var not in self.assignments:
                    self._assign_variable(var, literal > 0)
                    changed = True
                    break
            if changed:
                continue
            positive: set[int] = set()
            negative: set[int] = set()
            for clause in self.clauses.values():
                for literal in clause:
                    if literal > 0:
                        positive.add(literal)
                    else:
                        negative.add(-literal)
            pure = None
            for var in sorted((positive ^ negative)):
                if (
                    var in self.boundary
                    and var not in self.assignments
                    and var < len(self.last_use)
                    and self.last_use[var] < self.clause_index
                ):
                    pure = (var, var in positive)
                    break
            if pure is not None:
                self._assign_variable(pure[0], pure[1])
                continue
            forced = None
            if self.local_checks < self.local_check_budget:
                for var in sorted(self.boundary):
                    if self.local_checks >= self.local_check_budget:
                        break
                    if var in self.assignments:
                        continue
                    ids = set(self.occ_pos.get(var, ())) | set(
                        self.occ_neg.get(var, ())
                    )
                    if not ids:
                        continue
                    if any(len(self.clauses[cid]) > 3 for cid in ids):
                        continue
                    block = tuple(self.clauses[cid] for cid in ids)
                    self.local_checks += 1
                    false_side, true_side = ls.centered_block_sides(block, var)
                    if not false_side and not true_side:
                        self.unsat = True
                        return
                    if false_side != true_side:
                        forced = (var, true_side)
                        break
            if forced is not None:
                self._assign_variable(forced[0], forced[1])
                continue
            if self.carry is not None:
                dirty = self._carry_dirty
                self._carry_dirty = set()
                contra, new_forced = self.carry.propagate(
                    self.assignments, dirty=dirty
                )
                if contra:
                    self.unsat = True
                    return
                applied = False
                for u, val in sorted(new_forced.items()):
                    if u not in self.assignments:
                        self._assign_variable(u, val)
                        applied = True
                        if self.unsat:
                            return
                if applied:
                    continue
            return

    def _gate_eliminate(
        self,
        var: int,
        gate: tuple[str, tuple[int, ...], tuple[frozenset[int], ...]],
        incident_ids: set[int],
    ) -> bool:
        kind, inputs, definition_clauses = gate
        if any(abs(lit) not in self.boundary for lit in inputs):
            return False
        incident_sets = {frozenset(self.clauses[cid]) for cid in incident_ids}
        if not all(definition in incident_sets for definition in definition_clauses):
            return False
        definition_set = set(definition_clauses)
        use_ids = [
            cid for cid in incident_ids
            if frozenset(self.clauses[cid]) not in definition_set
        ]
        self.history.append((var, tuple(self.clauses[cid] for cid in incident_ids)))
        expansions: list[list[int]] = []
        for cid in use_ids:
            clause = self.clauses[cid]
            positive = var in clause
            rest = [lit for lit in clause if lit != var and lit != -var]
            if kind == "and":
                a, b = inputs
                if positive:
                    expansions.append(rest + [a])
                    expansions.append(rest + [b])
                else:
                    expansions.append(rest + [-a, -b])
            elif kind == "xor":
                a, b = inputs
                if positive:
                    expansions.append(rest + [a, b])
                    expansions.append(rest + [-a, -b])
                else:
                    expansions.append(rest + [-a, b])
                    expansions.append(rest + [a, -b])
            elif kind == "xor3":
                a, b, c = inputs
                wanted = 0 if positive else 1
                for av in (0, 1):
                    for bv in (0, 1):
                        for cv in (0, 1):
                            if (av ^ bv ^ cv) != wanted:
                                continue
                            expansions.append(rest + [
                                -a if av else a,
                                -b if bv else b,
                                -c if cv else c,
                            ])
            elif kind == "or":
                a, b = inputs
                if positive:
                    expansions.append(rest + [a, b])
                else:
                    expansions.append(rest + [-a])
                    expansions.append(rest + [-b])
            elif kind == "mux":
                s, a, b = inputs
                if positive:
                    expansions.append(rest + [-s, a])
                    expansions.append(rest + [s, b])
                else:
                    expansions.append(rest + [-s, -a])
                    expansions.append(rest + [s, -b])
            elif kind == "maj":
                a, b, c = inputs
                if positive:
                    expansions.append(rest + [a, b])
                    expansions.append(rest + [a, c])
                    expansions.append(rest + [b, c])
                else:
                    expansions.append(rest + [-a, -b])
                    expansions.append(rest + [-a, -c])
                    expansions.append(rest + [-b, -c])
        for cid in incident_ids:
            self._remove_active(cid)
        self.boundary.discard(var)
        self.ready_vars.discard(var)
        self.blocked_vars.discard(var)
        self._invalidate_dependents(var)
        if var in self.prefix_map:
            self.prefix_map[var]["eliminated_at"] = self.clause_index
        for expansion in expansions:
            self._add_expanded(expansion)
            if self.unsat:
                return True
        self.max_active_clauses = max(self.max_active_clauses, len(self.clauses))
        if len(self.clauses) >= self.cleanup_threshold:
            self._cleanup_active()
        return True

    def _introduce_variable(self, var: int) -> None:
        if var < 2 or var >= len(self.introduced_flag):
            return
        if self.introduced_flag[var]:
            return
        self.introduced_flag[var] = 1
        self.boundary.add(var)
        self.residual_steps += 1
        self.max_boundary = max(self.max_boundary, len(self.boundary))
        if var in self.prefix_vars:
            entry = {
                "var": var,
                "clause_index": self.clause_index,
                "boundary_size": len(self.boundary),
                "active_clauses": len(self.clauses),
                "history_len": len(self.history),
                "clauses_seen": 0,
                "first_clause_index": -1,
                "last_clause_index": -1,
            }
            self.prefix_ladder.append(entry)
            self.prefix_map[var] = entry

    def register_variable(self, var: int) -> None:
        return

    def _is_subsumed(self, clause: tuple[int, ...]) -> bool:
        literals = list(clause)
        width = len(literals)
        if width > 8:
            return clause in self.clause_set
        for mask in range(1 << width):
            subset = tuple(
                sorted(
                    (literals[i] for i in range(width) if mask & (1 << i)),
                    key=lambda x: (abs(x), x < 0),
                )
            )
            if subset in self.clause_set:
                return True
        return False

    def _add_active(self, clause: tuple[int, ...]) -> None:
        if clause in self.clause_set:
            return
        cid = self.next_id
        self.next_id += 1
        self.clauses[cid] = clause
        self.clause_set.add(clause)
        for literal in clause:
            if literal > 0:
                self.occ_pos.setdefault(literal, set()).add(cid)
            else:
                self.occ_neg.setdefault(-literal, set()).add(cid)

    def _remove_active(self, cid: int) -> None:
        clause = self.clauses.pop(cid, None)
        if clause is None:
            return
        self.clause_set.discard(clause)
        for literal in clause:
            if literal > 0:
                bucket = self.occ_pos.get(literal)
                if bucket is not None:
                    bucket.discard(cid)
            else:
                bucket = self.occ_neg.get(-literal)
                if bucket is not None:
                    bucket.discard(cid)

    def _eliminate(self, var: int) -> None:
        pos_ids = list(self.occ_pos.get(var, ()))
        neg_ids = list(self.occ_neg.get(var, ()))
        if not pos_ids and not neg_ids:
            gate = self.gate_def.get(var)
            if gate is not None:
                self._release_gate(var, gate)
            self._invalidate_dependents(var)
            self.boundary.discard(var)
            self.ready_vars.discard(var)
            self.blocked_vars.discard(var)
            return
        incident_ids = set(pos_ids) | set(neg_ids)
        gate = self.gate_def.get(var)
        if gate is not None:
            if self._gate_eliminate(var, gate, incident_ids):
                self._release_gate(var, gate)
                return
            self._release_gate(var, gate)
        incident = tuple(self.clauses[cid] for cid in incident_ids)
        self.history.append((var, incident))
        pos_clauses = [self.clauses[cid] for cid in pos_ids]
        neg_clauses = [self.clauses[cid] for cid in neg_ids]
        for cid in incident_ids:
            self._remove_active(cid)
        self.boundary.discard(var)
        self.ready_vars.discard(var)
        self.blocked_vars.discard(var)
        self._invalidate_dependents(var)
        if var in self.prefix_map:
            self.prefix_map[var]["eliminated_at"] = self.clause_index
        if not pos_clauses or not neg_clauses:
            return
        for left in pos_clauses:
            left_rest = [lit for lit in left if lit != var]
            for right in neg_clauses:
                lits = left_rest + [lit for lit in right if lit != -var]
                lits_set = set(lits)
                if any(-lit in lits_set for lit in lits_set):
                    continue
                if not lits_set:
                    self.unsat = True
                    return
                resolvent = tuple(sorted(lits_set, key=lambda x: (abs(x), x < 0)))
                if not self._is_subsumed(resolvent):
                    self._add_active(resolvent)
                    if self.tracking_step:
                        self.step_added += 1
        self.max_active_clauses = max(self.max_active_clauses, len(self.clauses))
        if len(self.clauses) >= self.cleanup_threshold and not self.unsat:
            self._cleanup_active()

    @staticmethod
    def _fast_subsumption(clauses: list[tuple[int, ...]]) -> list[tuple[int, ...]]:
        ordered = sorted(clauses, key=lambda clause: (len(clause), clause))
        seen: set[tuple[int, ...]] = set()
        kept: list[tuple[int, ...]] = []
        for clause in ordered:
            if clause in seen:
                continue
            if len(clause) <= 8:
                width = len(clause)
                subsumed = False
                for mask in range(1, (1 << width) - 1):
                    subset = tuple(
                        clause[i] for i in range(width) if mask & (1 << i)
                    )
                    if subset in seen:
                        subsumed = True
                        break
                if subsumed:
                    continue
            kept.append(clause)
            seen.add(clause)
        return kept

    def _cleanup_active(self) -> None:
        self.cleanup_events += 1
        self._propagate_finished()
        if self.unsat:
            return
        clauses = cc.canonicalize([list(clause) for clause in self.clauses.values()])
        reduced = self._fast_subsumption(clauses)
        if len(reduced) <= 500:
            reduced = cc.self_subsume_resolution(reduced)
            reduced = self._fast_subsumption(reduced)
        self.clauses = {}
        self.clause_set = set()
        self.occ_pos = {}
        self.occ_neg = {}
        self.next_id = 0
        for clause in reduced:
            if not clause:
                self.unsat = True
                return
            self._add_active(tuple(clause))
        self.cleanup_threshold = max(
            self.cleanup_threshold,
            len(self.clauses) * 2 + 1024,
        )

    def add_clause(self, lits) -> None:
        index = self.clause_index
        self.clause_index += 1
        if self.unsat:
            return
        original_clause = tuple(int(lit) for lit in lits)
        if not original_clause:
            self.unsat = True
            return
        unseen_variables = sorted({
            abs(literal) for literal in original_clause
            if abs(literal) >= 2
            and abs(literal) < len(self.introduced_flag)
            and not self.introduced_flag[abs(literal)]
        })
        for var in unseen_variables:
            self._introduce_variable(var)
        if self.prefix_map:
            for literal in original_clause:
                entry = self.prefix_map.get(abs(literal))
                if entry is not None:
                    if entry["first_clause_index"] < 0:
                        entry["first_clause_index"] = index
                    entry["last_clause_index"] = index
                    entry["clauses_seen"] += 1
        clause: tuple[int, ...] | None = original_clause
        if self.assignments:
            satisfied = False
            remaining_literals: list[int] = []
            for literal in original_clause:
                value = self.assignments.get(abs(literal))
                if value is None:
                    remaining_literals.append(literal)
                elif value == (literal > 0):
                    satisfied = True
                    break
            if satisfied:
                clause = None
            elif not remaining_literals:
                self.unsat = True
                return
            else:
                clause = tuple(remaining_literals)
        if clause is not None:
            self._add_active(clause)
        self.max_active_clauses = max(self.max_active_clauses, len(self.clauses))
        var = self.head[index] if index <= self.total_clauses else -1
        while var != -1:
            nxt = self.next_var[var]
            if var in self.boundary:
                self.ready_vars.add(var)
                self.blocked_vars.discard(var)
            var = nxt
        if len(self.ready_vars) >= self.ready_batch and not self.unsat:
            self._flush_ready()
        # Steady-state carry propagation: once enough new assignments have
        # accumulated, let the word-level engines force what they can before
        # later eliminations have a chance to relax the step budget.
        if (
            self.carry is not None
            and not self.unsat
            and len(self._carry_dirty) >= 32
        ):
            self._propagate_finished()

    def _probe_value(self, var: int, value: bool) -> tuple[bool, dict[int, bool]]:
        assign = dict(self.assignments)
        if var in assign:
            if assign[var] != value:
                return True, {}
            return False, {}
        assign[var] = value
        forced = {var: value}
        queue = [var]
        touched: set[int] = set()
        budget = self.probe_budget
        cls = self.clauses
        occ_pos = self.occ_pos
        occ_neg = self.occ_neg
        full = self.full_clauses
        fpos = self.full_pos
        fneg = self.full_neg
        start = self.clause_index
        gates = self.gates
        ginc = self.gate_incidence
        pending: set[int] = set()
        for gid in ginc.get(var, ()):
            pending.add(gid)

        def assign_var(u: int, uval: bool) -> str:
            cur = assign.get(u)
            if cur is not None:
                return "ok" if cur == uval else "contra"
            assign[u] = uval
            forced[u] = uval
            queue.append(u)
            for gid in ginc.get(u, ()):
                pending.add(gid)
            return "ok"

        for _cl in cls.values():
            if len(_cl) == 1:
                _lit = _cl[0]
                _st = assign_var(abs(_lit), _lit > 0)
                if _st == "contra":
                    return True, forced

        def consider(cl) -> str:
            un: list[int] = []
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None:
                    un.append(lit)
                elif av == (lit > 0):
                    return "sat"
            if not un:
                return "contra"
            if len(un) == 1:
                u = un[0]
                return assign_var(abs(u), u > 0)
            for lit in un:
                touched.add(abs(lit))
            return "ok"

        def propagate() -> str:
            nonlocal budget
            while queue:
                w = queue.pop()
                wv = assign[w]
                for cid in (occ_neg.get(w, ()) if wv else occ_pos.get(w, ())):
                    budget -= 1
                    if budget <= 0:
                        return "budget"
                    cl = cls.get(cid)
                    if cl is None:
                        continue
                    status = consider(cl)
                    if status == "contra" or status == "budget":
                        return status
                if full is not None:
                    fut = fneg.get(w, ()) if wv else fpos.get(w, ())
                    for j in range(bisect_left(fut, start), len(fut)):
                        budget -= 1
                        if budget <= 0:
                            return "budget"
                        status = consider(full[fut[j]])
                        if status == "contra" or status == "budget":
                            return status
            return "ok"

        def gate_closure() -> str:
            nonlocal budget
            while pending:
                budget -= 1
                if budget <= 0:
                    return "budget"
                gid = pending.pop()
                gkind, gout, ginputs = gates[gid]
                table = _GATE_TABLES.get(gkind)
                if table is None:
                    continue
                lits = list(ginputs)
                lits.append(gout)
                known = []
                for lit in lits:
                    if lit == 0:
                        known.append(0)
                    elif lit == 1:
                        known.append(1)
                    else:
                        av = assign.get(abs(lit))
                        if av is None:
                            known.append(None)
                        else:
                            known.append(av if lit > 0 else (not av))
                surviving = table
                for idx, kv in enumerate(known):
                    if kv is None:
                        continue
                    surviving = [t for t in surviving if t[idx] == kv]
                    if not surviving:
                        return "contra"
                first = surviving[0]
                for idx, lit in enumerate(lits):
                    if known[idx] is not None or lit in (0, 1):
                        continue
                    b = first[idx]
                    same = True
                    for t in surviving[1:]:
                        if t[idx] != b:
                            same = False
                            break
                    if same:
                        v = abs(lit)
                        val = bool(b) if lit > 0 else (not b)
                        st = assign_var(v, val)
                        if st == "contra":
                            return "contra"
            return "ok"

        def pb_closure() -> str:
            terms = self.pb_terms
            if terms is None:
                return "ok"
            S = 0
            low = 0
            high = 0
            for coef, v in terms:
                av = assign.get(v)
                if av is not None:
                    if av:
                        S += coef
                elif coef > 0:
                    high += coef
                else:
                    low += coef
            R = self.pb_rhs - S
            while True:
                if R < low or R > high:
                    return "contra"
                forced = None
                for coef, v in terms:
                    if v in assign:
                        continue
                    m = coef if coef < 0 else 0
                    M = coef if coef > 0 else 0
                    lo_o = low - m
                    hi_o = high - M
                    feas0 = lo_o <= R <= hi_o
                    feas1 = (lo_o + coef) <= R <= (hi_o + coef)
                    if not feas0 and not feas1:
                        return "contra"
                    if feas0 != feas1:
                        forced = (coef, v, 1 if feas1 else 0, m, M)
                        break
                if forced is None:
                    return "ok"
                coef, v, val, m, M = forced
                st = assign_var(v, bool(val))
                if st == "contra":
                    return "contra"
                low -= m
                high -= M
                if val:
                    S += coef
                R = self.pb_rhs - S

        def close() -> str:
            while True:
                st = propagate()
                if st != "ok":
                    return st
                st = gate_closure()
                if st != "ok":
                    return st
                st = pb_closure()
                if st != "ok":
                    return st
                if not queue and not pending:
                    return "ok"

        status = close()
        if status == "contra":
            return True, forced
        if status == "budget":
            return False, forced
        if self.use_binary_scc and self._binary_scc_contradiction(assign):
            return True, forced
        changed = True
        while changed and budget > 0:
            changed = False
            for u in list(touched):
                if u in assign:
                    continue
                budget -= 1
                if budget <= 0:
                    return False, forced
                block: list[tuple[int, ...]] = []
                ok = True
                sources = [cls.get(cid) for cid in
                           (set(occ_pos.get(u, ())) | set(occ_neg.get(u, ())))]
                if full is not None:
                    for lst in (fpos.get(u, ()), fneg.get(u, ())):
                        k = bisect_left(lst, start)
                        for j in range(k, len(lst)):
                            sources.append(full[lst[j]])
                for cl in sources:
                    budget -= 1
                    if budget <= 0:
                        return False, forced
                    if cl is None:
                        continue
                    s: list[int] = []
                    sat = False
                    for lit in cl:
                        av = assign.get(abs(lit))
                        if av is None:
                            s.append(lit)
                        elif av == (lit > 0):
                            sat = True
                            break
                    if sat:
                        continue
                    if not s:
                        return True, forced
                    if len(s) > 3:
                        ok = False
                        break
                    block.append(tuple(s))
                if not ok or not block:
                    continue
                try:
                    fs, ts = ls.centered_block_sides(block, u)
                except ValueError:
                    continue
                if not fs and not ts:
                    return True, forced
                if fs != ts:
                    st = assign_var(u, ts)
                    if st == "contra":
                        return True, forced
                    touched.discard(u)
                    changed = True
                    status = close()
                    if status == "contra":
                        return True, forced
                    if status == "budget":
                        return False, forced
        return False, forced

    def _binary_scc_contradiction(self, assign: dict[int, bool]) -> bool:
        import numpy as np
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import connected_components
        if self._bin_rows is None:
            if not self.binary_clauses:
                self._bin_rows = np.zeros(0, dtype=np.int64)
                self._bin_cols = np.zeros(0, dtype=np.int64)
            else:
                a = np.array([c[0] for c in self.binary_clauses], dtype=np.int64)
                b = np.array([c[1] for c in self.binary_clauses], dtype=np.int64)
                ia = np.where(a > 0, 2 * (a - 1), 2 * (-a - 1) + 1)
                ib = np.where(b > 0, 2 * (b - 1), 2 * (-b - 1) + 1)
                self._bin_rows = np.concatenate([ia ^ 1, ib ^ 1])
                self._bin_cols = np.concatenate([ib, ia])
        rows = self._bin_rows
        cols = self._bin_cols
        unit_lits = []
        for v, val in assign.items():
            if 2 <= v <= self.nvars:
                unit_lits.append(2 * (v - 1) if val else 2 * (v - 1) + 1)
        if unit_lits:
            u = np.array(unit_lits, dtype=np.int64)
            rows = np.concatenate([rows, u ^ 1])
            cols = np.concatenate([cols, u])
        if rows.size == 0:
            return False
        data = np.ones(rows.size, dtype=np.int32)
        N = 2 * self.nvars
        g = csr_matrix((data, (rows, cols)), shape=(N, N))
        _, labels = connected_components(g, directed=True, connection="strong")
        ev = labels[0::2]
        od = labels[1::2]
        return bool((ev == od).any())

    def _nogood_unit(self) -> None:
        if not self.nogoods:
            return
        changed = True
        while changed and not self.unsat:
            changed = False
            for ng in self.nogoods:
                unknown: list[int] = []
                satisfied = False
                for lit in ng:
                    v = abs(lit)
                    val = self.assignments.get(v)
                    if val is None:
                        unknown.append(lit)
                    elif val != (lit > 0):
                        satisfied = True
                        break
                if satisfied:
                    continue
                if not unknown:
                    self.unsat = True
                    return
                if len(unknown) == 1:
                    lit = unknown[0]
                    v = abs(lit)
                    want = not (lit > 0)
                    if v in self.boundary and v not in self.assignments:
                        self._assign_variable(v, want)
                        if self.unsat:
                            return
                        changed = True

    def _nogood_conflict(self) -> bool:
        for ng in self.nogoods:
            ok = True
            for lit in ng:
                val = self.assignments.get(abs(lit))
                if val is None or val != (lit > 0):
                    ok = False
                    break
            if ok:
                return True
        return False

    def _decide_variable(self, var: int) -> bool:
        if self.nogoods and not self.unsat:
            self._nogood_unit()
            if self.unsat:
                return True
        c0, f0 = self._probe_value(var, False)
        c1, f1 = self._probe_value(var, True)
        if c0 and c1:
            self.unsat = True
            return True
        if not c0 and not c1:
            applied = False
            for u, val in f0.items():
                if u == var or u in self.assignments:
                    continue
                if u in f1 and f1[u] == val and u in self.boundary:
                    self._assign_variable(u, val)
                    applied = True
                    if self.unsat:
                        return True
            if applied:
                self.common_decisions += 1
                self.ready_vars.add(var)
                return True
        if c0:
            self.forced_decisions += 1
            chosen, forced = True, f1
        elif c1:
            self.forced_decisions += 1
            chosen, forced = False, f0
        elif not self.decision_guess:
            return False
        elif self.guess_hint is not None and var in self.guess_hint:
            chosen = bool(self.guess_hint[var])
            forced = f1 if chosen else f0
            self.guess_decisions += 1
            self.guess_log.append((var, chosen, len(f0), len(f1)))
            self.decided_guesses.append(var if chosen else -var)
        elif self.rng is not None:
            chosen = self.rng.random() < 0.5
            forced = f1 if chosen else f0
            self.guess_decisions += 1
            self.guess_log.append((var, chosen, len(f0), len(f1)))
            self.decided_guesses.append(var if chosen else -var)
        elif len(f1) > len(f0):
            self.guess_decisions += 1
            self.guess_log.append((var, True, len(f0), len(f1)))
            chosen, forced = True, f1
            self.decided_guesses.append(var)
        else:
            self.guess_decisions += 1
            self.guess_log.append((var, False, len(f0), len(f1)))
            chosen, forced = False, f0
            self.decided_guesses.append(-var)
        self.decisions += 1
        self._assign_variable(var, chosen)
        if self.unsat:
            return True
        for u, val in sorted(forced.items()):
            if u == var or u in self.assignments:
                continue
            if u in self.boundary:
                self._assign_variable(u, val)
                if self.unsat:
                    return True
        if self.nogoods and self._nogood_conflict():
            self.unsat = True
        return True

    def _flush_ready(self) -> None:
        while self.ready_vars and not self.unsat:
            # Units/pure/carry propagation run before each elimination pick:
            # pinned variables must enter `assignments` (not just be
            # eliminated away) so the word-level engines can see them.
            self._propagate_finished()
            if self.unsat:
                return
            best: int | None = None
            best_key: tuple[int, int, int] | None = None
            blocked_now: list[int] = []
            for var in self.ready_vars:
                if var not in self.boundary or var in self.assignments:
                    continue
                if var in self.deferred:
                    continue
                if var not in self.gate_def and self.gate_users.get(var):
                    blocked_now.append(var)
                    continue
                pos_count = len(self.occ_pos.get(var, ()))
                neg_count = len(self.occ_neg.get(var, ()))
                if self.prefer_prefix and var in self.prefix_vars:
                    key = (0, pos_count * neg_count, pos_count + neg_count, var)
                else:
                    key = (1, pos_count * neg_count, pos_count + neg_count, var)
                if best_key is None or key < best_key:
                    best_key = key
                    best = var
            if best is None:
                for var in blocked_now:
                    self.ready_vars.discard(var)
                    self.blocked_vars.add(var)
                self.ready_vars = {
                    var for var in self.ready_vars
                    if var in self.boundary and var not in self.assignments
                    and var not in self.deferred
                }
                return
            self.ready_vars.discard(best)
            self.tracking_step = True
            self.step_added = 0
            if best not in self.gate_def:
                pos_count = len(self.occ_pos.get(best, ()))
                neg_count = len(self.occ_neg.get(best, ()))
                if (
                    pos_count
                    and neg_count
                    and pos_count * neg_count > self.decision_limit
                ):
                    if self._decide_variable(best):
                        pass
                    elif self.defer_decisions:
                        self.deferred.add(best)
                    else:
                        self._eliminate(best)
                else:
                    self._eliminate(best)
            else:
                self._eliminate(best)
            self._post_step()

    def finish(self) -> dict[int, bool] | None:
        self._flush_ready()
        if self.unsat:
            return None
        if any(len(clause) == 0 for clause in self.clauses.values()):
            return None
        if self.clauses:
            raise AssertionError(("streaming residual not empty", len(self.clauses)))
        if self.boundary:
            raise AssertionError(("boundary variables remain", len(self.boundary)))
        if self.clause_index != self.total_clauses:
            raise AssertionError(("clause count mismatch", self.clause_index, self.total_clauses))
        model = {var: False for var in range(2, self.nvars + 1)}
        model.update(self.assignments)
        for var, incident in reversed(self.history):
            chosen = None
            for value in (False, True):
                model[var] = value
                if ls.verify(incident, model):
                    chosen = value
                    break
            if chosen is None:
                raise AssertionError(("streaming lifting failed", var))
            model[var] = chosen
        return model


def stream_solve_signed(meta, public, truth, *, core="rfc6979", rounds=64,
                        counter_bits=5, pin_counter=False,
                        use_carry_lift=False, carry_gf2_budget=100_000):
    """Build the signed circuit in two streaming passes and solve for model/d."""
    try:
        from rfc6979lab import circuit as circuit_mod
    except ImportError:
        import rfc6979lab.circuit as circuit_mod  # type: ignore

    original_module_cnf = sha_mod.CNF
    original_circuit_cnf = circuit_mod.CNF
    original_ch = getattr(sha_mod, "_ch", None)
    original_maj = getattr(sha_mod, "_maj", None)
    original_add_tail = getattr(circuit_mod, "add_tail", None)

    def fast_ch(c, e, f, g):
        return [c.MUX(e[i], f[i], g[i]) for i in range(32)]

    def fast_maj(c, a, b, c_):
        return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]

    def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=515):
        if n is None:
            n = circuit_mod.N_ORDER
        if hasattr(c, "solver"):
            c.solver.tail_start = c.n + 1
        d_lsb = list(reversed(d_lits_msb))
        A = circuit_mod.mul_const(c, k_eff_lsb, s, width)
        A = circuit_mod.add_w(c, A, circuit_mod.const_word_lsb(n * n, width))
        Rd = circuit_mod.mul_const(c, d_lsb, r, width)
        q = [c.var() for _ in range(258)]
        Qn = circuit_mod.mul_const(c, q, n, width)
        B = circuit_mod.add_w(c, Rd, Qn)
        B = circuit_mod.add_w(c, B, circuit_mod.const_word_lsb(z, width))
        for i in range(width):
            a = A[i]
            b = B[i]
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return 1, q

    def run_build(factory_class):
        sha_mod.CNF = factory_class
        circuit_mod.CNF = factory_class
        if original_ch is not None:
            sha_mod._ch = fast_ch
        if original_maj is not None:
            sha_mod._maj = fast_maj
        if original_add_tail is not None:
            circuit_mod.add_tail = fast_add_tail
        try:
            return circuit_mod.build_signed(
                meta, public, truth, core=core, rounds=rounds,
                pin_d=False, pin_full=False, m=len(public), tail=True,
                counter_bits=counter_bits, pin_counter=pin_counter,
            )
        finally:
            sha_mod.CNF = original_module_cnf
            circuit_mod.CNF = original_circuit_cnf
            if original_ch is not None:
                sha_mod._ch = original_ch
            if original_maj is not None:
                sha_mod._maj = original_maj
            if original_add_tail is not None:
                circuit_mod.add_tail = original_add_tail

    class CountingFactory(CountingCNF):
        last_instance = None

        def __init__(self):
            super().__init__()
            CountingFactory.last_instance = self

    run_build(CountingFactory)
    counting = CountingFactory.last_instance
    assert counting is not None
    nvars = counting.n
    last_use = counting.last_use
    total_clauses = counting.clause_count
    prefix_vars = set(range(2, 258))
    gate_records = list(getattr(counting, "all_gates", None) or [])
    gate_records.extend(getattr(counting, "fa_gates", None) or [])
    solver = StreamingSword(
        nvars, last_use, total_clauses, prefix_vars=prefix_vars,
        full_clauses=getattr(counting, "saved_clauses", None),
        all_gates=gate_records,
        use_carry_lift=use_carry_lift,
        carry_gf2_budget=carry_gf2_budget,
    )

    class StreamingFactory(StreamingCNF):
        last_instance = None

        def __init__(self):
            super().__init__(solver)
            StreamingFactory.last_instance = self

    second = run_build(StreamingFactory)
    model = solver.finish()
    if model is None:
        return None, None, second, solver
    d_value = 0
    for literal in second["d_lits"]:
        d_value = (d_value << 1) | int(bool(model.get(abs(literal), False)))
    return d_value, model, second, solver
