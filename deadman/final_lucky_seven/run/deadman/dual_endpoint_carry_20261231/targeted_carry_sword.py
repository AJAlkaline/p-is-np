"""Targeted failed-literal probing before high-width adder/carry elimination."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "recursive_carry_stream_20261231"),):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from carry_stream_sword import CarryStreamingSword


class TargetedCarrySword(CarryStreamingSword):
    """Probe once per variable/clause index, then retain exact projection.

    _decide_variable only changes the real state when it proves a forced value,
    proves a common value on both branches, or proves both branches impossible.
    Returning immediately after such a change avoids stale incident IDs. An
    inconclusive probe changes only temporary copies and falls through to the
    parent exact elimination.
    """

    def __init__(self, *args, target_probe_product=8, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_probe_product = int(target_probe_product)
        self.targeted_probe_attempts = 0
        self.targeted_probe_no_effect = 0
        self.targeted_probe_forced = 0
        self.targeted_probe_common = 0
        self.targeted_probe_unsat = 0
        self._targeted_keys = set()

    def _emit_target_record(self, record):
        if self._step_file is not None:
            self._step_file.write(json.dumps(record, separators=(",", ":")) + "\n")

    def _eliminate(self, var):
        role = int(self.adder_role[var]) if var < len(self.adder_role) else 0
        pos_count = len(self.occ_pos.get(var, ()))
        neg_count = len(self.occ_neg.get(var, ()))
        product = pos_count * neg_count
        key = (var, self.clause_index)
        should_probe = (
            role != 0
            and var in self.gate_def
            and product > self.target_probe_product
            and key not in self._targeted_keys
            and not self.unsat
        )
        if should_probe:
            self._targeted_keys.add(key)
            self.targeted_probe_attempts += 1
            forced_before = self.forced_decisions
            common_before = self.common_decisions
            probes_before = self.probe_calls
            active_before = len(self.clauses)
            boundary_before = len(self.boundary)
            changed = self._decide_variable(var)
            forced_delta = self.forced_decisions - forced_before
            common_delta = self.common_decisions - common_before
            if self.unsat:
                outcome = "both_branches_contradictory"
                self.targeted_probe_unsat += 1
            elif forced_delta:
                outcome = "forced_value"
                self.targeted_probe_forced += 1
            elif common_delta:
                outcome = "common_forced_literals"
                self.targeted_probe_common += 1
            elif changed:
                outcome = "state_changed"
            else:
                outcome = "no_effect"
                self.targeted_probe_no_effect += 1
            self._emit_target_record({
                "event": "targeted_probe",
                "clause_index": self.clause_index,
                "var": var,
                "adder_role": {1: "sum", 2: "carry"}.get(role, "none"),
                "gate": self.gate_def.get(var, (None,))[0],
                "occurrence_product": product,
                "probe_calls": self.probe_calls - probes_before,
                "outcome": outcome,
                "forced_decision_delta": forced_delta,
                "common_decision_delta": common_delta,
                "active_before": active_before,
                "active_after": len(self.clauses),
                "boundary_before": boundary_before,
                "boundary_after": len(self.boundary),
                "unsat": self.unsat,
            })
            if changed or self.unsat:
                return
        super()._eliminate(var)

    def stats_snapshot(self):
        result = super().stats_snapshot()
        result.update({
            "target_probe_product_exclusive_threshold": self.target_probe_product,
            "targeted_probe_attempts": self.targeted_probe_attempts,
            "targeted_probe_no_effect": self.targeted_probe_no_effect,
            "targeted_probe_forced": self.targeted_probe_forced,
            "targeted_probe_common": self.targeted_probe_common,
            "targeted_probe_unsat": self.targeted_probe_unsat,
        })
        return result
