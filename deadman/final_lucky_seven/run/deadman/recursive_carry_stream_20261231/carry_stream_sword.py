"""Exact backward residual streaming with lazy gates and full-adder lookahead.

A residual step is one variable introduction or elimination operation, not one
input clause. Resource exhaustion raises CarryResourceAbort; it never sets UNSAT.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from array import array
from collections import Counter
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab")):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streaming as S


class CarryResourceAbort(RuntimeError):
    """A resource outcome, deliberately distinct from a logical UNSAT result."""

    def __init__(self, status: str, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


def _input_key(inputs):
    return tuple(sorted((int(lit) for lit in inputs), key=lambda lit: (abs(lit), lit < 0)))


def index_gate_records(nvars: int, records):
    """Index definitions by output and pair XOR3/MAJ into exact full adders."""
    kinds = [None] * (nvars + 1)
    inputs_by_output = [None] * (nvars + 1)
    adder_role = array("b", [0]) * (nvars + 1)  # 1=sum, 2=carry
    xor3 = {}
    maj = {}
    explicit_fa = []
    kind_counts = Counter()
    for kind, output, inputs in records:
        output = int(output)
        inputs = tuple(int(lit) for lit in inputs)
        kind_counts[kind] += 1
        if 0 <= output <= nvars and kind != "fa":
            kinds[output] = kind
            inputs_by_output[output] = inputs
        if kind == "xor3":
            xor3.setdefault(_input_key(inputs), []).append((output, inputs))
        elif kind == "maj":
            maj.setdefault(_input_key(inputs), []).append((output, inputs))
        elif kind == "fa":
            # Existing FA records are (fa, carry, (a,b,cin,sum)).
            explicit_fa.append((kind, output, inputs))

    paired = []
    paired_keys = set()
    unmatched_xor3 = 0
    unmatched_maj = 0
    for key in sorted(set(xor3) | set(maj)):
        sums = xor3.get(key, [])
        carries = maj.get(key, [])
        unmatched_xor3 += max(0, len(sums) - len(carries))
        unmatched_maj += max(0, len(carries) - len(sums))
        for (sum_output, sum_inputs), (carry_output, carry_inputs) in zip(sums, carries):
            # The keys match, but retain XOR3's original literal order for the
            # truth table. Both definitions have exactly the same input key.
            inputs = sum_inputs
            record = ("fa", carry_output, inputs + (sum_output,))
            signature = (carry_output, sum_output, _input_key(inputs))
            if signature in paired_keys:
                continue
            paired_keys.add(signature)
            paired.append(record)
            if 0 <= sum_output <= nvars:
                adder_role[sum_output] = 1
            if 0 <= carry_output <= nvars:
                adder_role[carry_output] = 2

    explicit_added = 0
    for kind, carry_output, inputs in explicit_fa:
        if len(inputs) != 4:
            continue
        sum_output = inputs[3]
        signature = (carry_output, sum_output, _input_key(inputs[:3]))
        if signature in paired_keys:
            continue
        paired_keys.add(signature)
        paired.append((kind, carry_output, inputs))
        explicit_added += 1
        if 0 <= abs(sum_output) <= nvars and abs(sum_output) > 1:
            adder_role[abs(sum_output)] = 1
        if 0 <= carry_output <= nvars:
            adder_role[carry_output] = 2

    stats = {
        "gate_records": len(records) if hasattr(records, "__len__") else None,
        "gate_kind_counts": dict(sorted(kind_counts.items())),
        "paired_full_adders": len(paired) - explicit_added,
        "explicit_full_adders_added": explicit_added,
        "adder_lookahead_records": len(paired),
        "unmatched_xor3": unmatched_xor3,
        "unmatched_maj": unmatched_maj,
    }
    return kinds, inputs_by_output, adder_role, paired, stats


class CarryStreamingSword(S.StreamingSword):
    """StreamingSword with lazy definitions and exact per-elimination accounting."""

    def __init__(
        self, *args, gate_kinds=None, gate_inputs=None, adder_role=None,
        strict_step_limit=False, step_clause_limit=7,
        active_clause_cap=None, generated_clause_cap=None,
        step_log_path=None, **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.gate_kinds = gate_kinds if gate_kinds is not None else []
        self.gate_inputs = gate_inputs if gate_inputs is not None else []
        self.adder_role = adder_role if adder_role is not None else array("b")
        self.strict_step_limit = bool(strict_step_limit)
        self.step_clause_limit = int(step_clause_limit)
        self.active_clause_cap = (
            7 * self.nvars - 1 if active_clause_cap is None else int(active_clause_cap)
        )
        self.generated_clause_cap = (
            7 * self.nvars - 1 if generated_clause_cap is None else int(generated_clause_cap)
        )
        self.total_limit = 7 * self.nvars
        self.resource_status = None
        self.cumulative_generated_resolvents = 0
        self.eliminations = 0
        self.dp_eliminations = 0
        self.functional_eliminations = 0
        self.functional_by_kind = Counter()
        self.lazy_registrations = Counter()
        self.role_eliminations = Counter()
        self.raw_steps_over_limit = 0
        self.post_cleanup_steps_over_limit = 0
        self.cleanup_attempts_for_over_limit = 0
        self.cleanup_reduced_to_limit = 0
        self.max_raw_new = 0
        self.max_surviving_new = 0
        self.max_net_active_delta = 0
        self.max_input_clause_new_variables = 0
        self.input_clause_new_variable_histogram = Counter()
        self.probe_calls = 0
        self.probe_contradictions = 0
        self._record_new = False
        self._step_new_clauses = set()
        self._step_file = None
        self.step_log_path = None
        if step_log_path is not None:
            self.step_log_path = Path(step_log_path)
            self._step_file = self.step_log_path.open("w", encoding="utf-8", buffering=1)

    def close(self):
        if self._step_file is not None:
            self._step_file.close()
            self._step_file = None

    def _abort(self, status, detail):
        self.resource_status = status
        raise CarryResourceAbort(status, detail)

    def _introduce_variable(self, var):
        already = (
            0 <= var < len(self.introduced_flag) and self.introduced_flag[var]
        )
        super()._introduce_variable(var)
        if already or not (0 <= var < len(self.gate_kinds)):
            return
        kind = self.gate_kinds[var]
        inputs = self.gate_inputs[var]
        if kind is not None and inputs is not None and var not in self.gate_def:
            self.register_gate(var, kind, *inputs)
            if var in self.gate_def:
                self.lazy_registrations[kind] += 1

    def register_gate(self, var, kind, *inputs):
        # FA records are lookahead-only; separate XOR3 and MAJ definitions are
        # registered lazily for exact one-output functional projection.
        if kind == "fa":
            return
        super().register_gate(var, kind, *inputs)

    def add_clause(self, lits):
        unseen = {
            abs(int(lit)) for lit in lits
            if 2 <= abs(int(lit)) < len(self.introduced_flag)
            and not self.introduced_flag[abs(int(lit))]
        }
        count = len(unseen)
        self.input_clause_new_variable_histogram[count] += 1
        self.max_input_clause_new_variables = max(
            self.max_input_clause_new_variables, count,
        )
        super().add_clause(lits)

    def _add_active(self, clause):
        existed = clause in self.clause_set
        super()._add_active(clause)
        if len(self.clauses) > self.active_clause_cap:
            self._abort(
                "ABORTED_ACTIVE_CLAUSE_CAP",
                f"active={len(self.clauses)} cap={self.active_clause_cap}",
            )
        if self._record_new and not existed and clause in self.clause_set:
            self._step_new_clauses.add(clause)
            projected = self.cumulative_generated_resolvents + len(self._step_new_clauses)
            if projected > self.generated_clause_cap:
                self._abort(
                    "ABORTED_GENERATED_CLAUSE_CAP",
                    f"generated={projected} cap={self.generated_clause_cap}",
                )

    def _cleanup_active(self):
        was_recording = self._record_new
        self._record_new = False
        try:
            super()._cleanup_active()
        finally:
            self._record_new = was_recording

    def _gate_eliminate(self, var, gate, incident_ids):
        success = super()._gate_eliminate(var, gate, incident_ids)
        if success:
            self.functional_eliminations += 1
            self.functional_by_kind[gate[0]] += 1
        return success

    def _probe_value(self, var, value):
        self.probe_calls += 1
        contradiction, forced = super()._probe_value(var, value)
        if contradiction:
            self.probe_contradictions += 1
        return contradiction, forced

    def _emit_step_record(self, record):
        if self._step_file is not None:
            self._step_file.write(json.dumps(record, separators=(",", ":")) + "\n")

    def _eliminate(self, var):
        before_active = len(self.clauses)
        had_gate = var in self.gate_def
        kind = self.gate_def[var][0] if had_gate else None
        role = int(self.adder_role[var]) if var < len(self.adder_role) else 0
        self._step_new_clauses = set()
        old_recording = self._record_new
        self._record_new = True
        completed = False
        try:
            super()._eliminate(var)
            raw_new = len(self._step_new_clauses)
            # Base step_added can also count cleanup propagation. Preserve the
            # exact pre-cleanup elimination count for per-step reporting.
            self.step_added = raw_new
            self._record_new = False
            cleanup_attempted = False
            before_cleanup = len(self.clauses)
            if raw_new > self.step_clause_limit and not self.unsat:
                cleanup_attempted = True
                self.cleanup_attempts_for_over_limit += 1
                self._cleanup_active()
                self.step_added = raw_new
            surviving_new = sum(
                clause in self.clause_set for clause in self._step_new_clauses
            )
            after_active = len(self.clauses)
            net_delta = after_active - before_active
            self.eliminations += 1
            # Successful functional projections are counted by _gate_eliminate;
            # all remaining completed events are ordinary DP eliminations.
            self.cumulative_generated_resolvents += raw_new
            self.max_raw_new = max(self.max_raw_new, raw_new)
            self.max_surviving_new = max(self.max_surviving_new, surviving_new)
            self.max_net_active_delta = max(self.max_net_active_delta, net_delta)
            self.max_active_clauses = max(self.max_active_clauses, after_active)
            if raw_new > self.step_clause_limit:
                self.raw_steps_over_limit += 1
            if surviving_new > self.step_clause_limit:
                self.post_cleanup_steps_over_limit += 1
            elif cleanup_attempted:
                self.cleanup_reduced_to_limit += 1
            if role:
                self.role_eliminations[str(role)] += 1
            completed = True
            record = {
                "event": "elimination",
                "elimination": self.eliminations,
                "clause_index": self.clause_index,
                "var": var,
                "registered_gate_kind": kind,
                "adder_role": {0: "none", 1: "sum", 2: "carry"}[role],
                "raw_new": raw_new,
                "surviving_new_after_cleanup": surviving_new,
                "cleanup_attempted_for_over_limit": cleanup_attempted,
                "cleanup_active_delta": after_active - before_cleanup,
                "active_before": before_active,
                "active_after": after_active,
                "net_active_delta": net_delta,
                "cumulative_generated_resolvents": self.cumulative_generated_resolvents,
                "unsat": self.unsat,
            }
            self._emit_step_record(record)
            if self.strict_step_limit and surviving_new > self.step_clause_limit:
                self._abort(
                    "ABORTED_STEP_CLAUSE_LIMIT",
                    f"var={var} surviving_new={surviving_new} limit={self.step_clause_limit}",
                )
        finally:
            self._record_new = old_recording
            if not completed:
                self._step_new_clauses = set()

    def stats_snapshot(self):
        return {
            "eliminations": self.eliminations,
            "functional_eliminations": self.functional_eliminations,
            "dp_eliminations": self.eliminations - self.functional_eliminations,
            "functional_by_kind": dict(sorted(self.functional_by_kind.items())),
            "lazy_gate_registrations": dict(sorted(self.lazy_registrations.items())),
            "adder_role_eliminations": dict(self.role_eliminations),
            "cumulative_generated_resolvents": self.cumulative_generated_resolvents,
            "raw_steps_over_seven": self.raw_steps_over_limit,
            "post_cleanup_steps_over_seven": self.post_cleanup_steps_over_limit,
            "cleanup_attempts_for_over_seven": self.cleanup_attempts_for_over_limit,
            "cleanup_reduced_to_seven_or_less": self.cleanup_reduced_to_limit,
            "max_raw_new": self.max_raw_new,
            "max_surviving_new_after_cleanup": self.max_surviving_new,
            "max_net_active_delta": self.max_net_active_delta,
            "max_input_clause_new_variables": self.max_input_clause_new_variables,
            "input_clause_new_variable_histogram": {
                str(k): v for k, v in sorted(self.input_clause_new_variable_histogram.items())
            },
            "probe_calls": self.probe_calls,
            "probe_contradictions": self.probe_contradictions,
            "active_clause_cap_inclusive": self.active_clause_cap,
            "generated_clause_cap_inclusive": self.generated_clause_cap,
            "strict_total_bound_7N": 7 * self.nvars,
            "strict_step_limit_enabled": self.strict_step_limit,
            "resource_status": self.resource_status,
            "total_admitted_clause_work": (
                self.clause_index + self.cumulative_generated_resolvents
            ),
        }
