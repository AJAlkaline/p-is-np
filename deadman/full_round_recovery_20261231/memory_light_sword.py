"""Memory-light exact ReverseSword initialization for very large CNFs.

The standard constructor makes full normalized copies of all input clauses. This
subclass retains the builder's already constant-folded clauses directly. Duplicate
clauses are logically harmless and are normalized later in residual operations.
Model verification still checks every original clause.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "reverse_residual_recovery_20261231")):
    sys.path.insert(0, str(path))

from sword_of_origin import SwordStats
from reverse_sword import ReverseSwordOfOrigin


class MemoryLightReverseSwordOfOrigin(ReverseSwordOfOrigin):
    def __init__(
        self, nvars, clauses, *, branch_clause_limit=5000,
        max_branch_depth=64, time_limit=280.0, local_check_budget=20000,
        gates=None, preprocess="full", global_xor=True,
        residual_anf=True, elimination_rup=True,
    ):
        if nvars is None:
            nvars = max((abs(lit) for clause in clauses for lit in clause), default=0)
        if nvars < 0:
            raise ValueError("nvars must be non-negative")
        for clause in clauses:
            for lit in clause:
                if lit == 0 or abs(lit) > nvars:
                    raise ValueError(("bad literal", lit, nvars))
        self.nvars = nvars
        self.raw = clauses
        self.original = clauses
        self.total_limit = max(7 * nvars, len(clauses))
        self.local_check_budget = local_check_budget
        self.stats = SwordStats()
        self.stats.max_residual_clauses = len(clauses)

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
