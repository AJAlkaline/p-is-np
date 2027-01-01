"""Lean full-round worker: clause storage only, exact DP elimination."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "reverse_residual_recovery_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    sys.path.insert(0, str(path))

import streaming as S
from full_round_worker import build_full_round
from memory_light_sword import MemoryLightReverseSwordOfOrigin
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul


SOLVER_LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 45.0


class ClauseOnlyCNF(S.CountingCNF):
    """Retain exact clauses but no optional functional-gate metadata."""

    def _register_gate(self, kind, output, *inputs):
        return

    def record_fa_chain(self, chain):
        return

    def AND(self, a, b):
        return S.CNF.AND(self, a, b)

    def XOR(self, a, b):
        return S.CNF.XOR(self, a, b)


def main():
    total_started = time.perf_counter()
    print("BUILD_START rounds=64 mode=lean", flush=True)
    instance = build_full_round(ClauseOnlyCNF)
    build_seconds = time.perf_counter() - total_started
    print(
        f"BUILD_DONE nvars={instance['nvars']} clauses={len(instance['clauses'])} "
        f"gates={len(instance['gates'])} seconds={build_seconds:.3f}",
        flush=True,
    )
    solver = MemoryLightReverseSwordOfOrigin(
        instance["nvars"], instance["clauses"],
        gates=None, preprocess="index", global_xor=False,
        residual_anf=False, elimination_rup=True,
        branch_clause_limit=5000, max_branch_depth=64,
        time_limit=SOLVER_LIMIT, local_check_budget=20000,
    )
    instance["gates"] = None
    print(f"SOLVER_START budget={SOLVER_LIMIT} mode=lean", flush=True)
    started = time.perf_counter()
    stopped = threading.Event()

    def report_progress():
        while not stopped.wait(10.0):
            print(
                f"PROGRESS t={time.perf_counter()-started:.1f} "
                f"phase={getattr(solver, 'phase', 'unknown')} "
                f"steps={getattr(solver, 'steps', 0)} "
                f"remaining={len(getattr(solver, 'remaining', ()))} "
                f"residual={len(getattr(solver, 'residual', ()))} "
                f"max={getattr(solver, 'max_total', 0)} "
                f"depth={getattr(solver, 'branch_depth', 0)}",
                flush=True,
            )

    monitor = threading.Thread(target=report_progress, daemon=True)
    monitor.start()
    try:
        result = solver.solve()
    finally:
        stopped.set()
        monitor.join(timeout=1.0)
    solve_seconds = time.perf_counter() - started
    output = {
        "status": result.status,
        "method": result.method,
        "initialization": "memory_light_clause_only_exact_dp",
        "rounds": 64,
        "nvars": instance["nvars"],
        "clauses": len(instance["clauses"]),
        "gate_metadata_retained": False,
        "arithmetic_metadata_available": False,
        "planted_witness_supplied_to_solver": False,
        "solver_budget_seconds": SOLVER_LIMIT,
        "build_seconds": build_seconds,
        "solve_seconds": solve_seconds,
        "elapsed_seconds": time.perf_counter() - total_started,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
        "max_residual_clauses": result.stats.max_residual_clauses,
        "max_boundary_variables": result.stats.max_boundary_variables,
        "eliminations": result.stats.eliminations,
        "recursive": {k: v for k, v in solver.shared.items() if k != "started"},
    }
    if result.model is not None:
        recovered = 0
        for lit in instance["d_lits"]:
            recovered = (recovered << 1) | int(bool(result.model.get(abs(lit), False)))
        bad = sum(
            not any(result.model.get(abs(lit), False) == (lit > 0) for lit in clause)
            for clause in instance["clauses"]
        )
        q_ok = ec_mul(recovered, G) == (
            circuit_mod.as_int(instance["meta"]["Qx"]),
            circuit_mod.as_int(instance["meta"]["Qy"]),
        )
        k = (instance["z"] + instance["r"] * recovered) * pow(instance["s"], -1, N) % N
        point = ec_mul(k, G)
        sig_ok = point is not None and point[0] % N == instance["r"]
        output.update({
            "recovered_d": hex(recovered),
            "full_cnf_bad_clauses": bad,
            "Q_match": q_ok,
            "signature_r_match": sig_ok,
            "planted_d_match_scored_after_recovery": (
                recovered == circuit_mod.as_int(instance["meta"]["d"])
            ),
        })
        output["status"] = (
            "RECOVERED_AND_VERIFIED" if bad == 0 and q_ok and sig_ok
            else "MODEL_REJECTED_BY_PUBLIC_GATE"
        )
    destination = HERE / "full_round_solver_lean_worker.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("WORKER_RESULT " + json.dumps(output), flush=True)


if __name__ == "__main__":
    main()
