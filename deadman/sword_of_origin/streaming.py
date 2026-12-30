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
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_LAB = _HERE.parent / "lab"
_RFC = _LAB / "rfc6979lab"
for _p in (_HERE, _LAB, _RFC):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import lucky_seven as ls  # noqa: E402
import clause_cleanup as cc  # noqa: E402
from rfc6979lab import sha256_cnf as sha_mod  # noqa: E402
CNF = sha_mod.CNF


class MinimalGates:
    """Direct compact CNF encodings for OR, MUX, MAJ and FA."""

    def _register_gate(self, kind, output, *inputs):
        return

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
        self.last_use = array("i", [-1, -1])
        self.clause_count = 0

    def var(self) -> int:
        self.n += 1
        self.last_use.append(-1)
        return self.n

    def _emit(self, clause) -> None:
        index = self.clause_count
        self.clause_count += 1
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
    ) -> None:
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
            if (
                len(self.clauses) >= self.cleanup_threshold
                or new_count > max(256, len(self.clauses) // 2)
            ):
                self._cleanup_active()
        if len(self.clauses) > self.total_limit:
            self._cleanup_active()

    def _assign_variable(self, var: int, value: bool) -> None:
        if var in self.assignments:
            return
        self.assignments[var] = value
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
                    if var in self.assignments:
                        continue
                    block = ls.incident_block(self.clauses.values(), var)
                    if not block or any(len(clause) > 3 for clause in block):
                        continue
                    if self.local_checks >= self.local_check_budget:
                        break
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

    def _flush_ready(self) -> None:
        while self.ready_vars and not self.unsat:
            best: int | None = None
            best_key: tuple[int, int, int] | None = None
            blocked_now: list[int] = []
            for var in self.ready_vars:
                if var not in self.boundary or var in self.assignments:
                    continue
                if var not in self.gate_def and self.gate_users.get(var):
                    blocked_now.append(var)
                    continue
                pos_count = len(self.occ_pos.get(var, ()))
                neg_count = len(self.occ_neg.get(var, ()))
                key = (pos_count * neg_count, pos_count + neg_count, var)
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
                }
                return
            self.ready_vars.discard(best)
            self.tracking_step = True
            self.step_added = 0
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
                        counter_bits=5, pin_counter=False):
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

    def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=524):
        if n is None:
            n = circuit_mod.N_ORDER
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
    solver = StreamingSword(nvars, last_use, total_clauses, prefix_vars=prefix_vars)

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
