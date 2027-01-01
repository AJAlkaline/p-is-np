"""Run the modified SwordOfOrigin on the pinned RFC6979 planted instance."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab")):
    sys.path.insert(0, str(path))

from recover_reverse import ReverseRecovery
from reverse_sword import ReverseSwordOfOrigin
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul


def main() -> None:
    instance = ReverseRecovery()
    solver = ReverseSwordOfOrigin(
        instance.nvars, instance.clauses,
        branch_clause_limit=5000, max_branch_depth=64,
        time_limit=260.0, local_check_budget=20000,
        gates=instance.gates, preprocess="index", global_xor=False,
        residual_anf=False, elimination_rup=True,
    )
    started = time.perf_counter()
    stopped = threading.Event()

    def report_progress():
        while not stopped.wait(20.0):
            print(
                f"t={time.perf_counter()-started:.1f}s "
                f"phase={getattr(solver, 'phase', 'unknown')} "
                f"steps={getattr(solver, 'steps', 0)} "
                f"remaining={len(getattr(solver, 'remaining', ()))} "
                f"pending={getattr(solver, 'pending_total', -1)} "
                f"residual={len(getattr(solver, 'residual', ()))} "
                f"max={getattr(solver, 'max_total', 0)} "
                f"depth={getattr(solver, 'branch_depth', 0)} "
                f"recursive={{{', '.join(f'{k}={v}' for k, v in solver.shared.items() if k not in {'started', 'time_limit'})}}}",
                flush=True,
            )

    monitor = threading.Thread(target=report_progress, daemon=True)
    monitor.start()
    try:
        result = solver.solve()
    finally:
        stopped.set()
        monitor.join(timeout=1.0)
    output = {
        "status": result.status,
        "rounds": instance.meta["rounds"],
        "nvars": instance.nvars,
        "clauses": len(instance.clauses),
        "elapsed_seconds": time.perf_counter() - started,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
        "max_residual_clauses": result.stats.max_residual_clauses,
        "max_boundary_variables": result.stats.max_boundary_variables,
        "eliminations": result.stats.eliminations,
        "relaxed_eliminations": result.stats.relaxed_eliminations,
        "xor_groups": result.stats.xor_groups,
        "xor_equations": result.stats.xor_equations,
        "recursive": solver.shared,
        "public_Q": {"x": instance.meta["Qx"], "y": instance.meta["Qy"]},
    }
    if result.model is not None:
        recovered = 0
        for lit in instance.d_lits:
            recovered = (recovered << 1) | int(bool(result.model.get(abs(lit), False)))
        bad = sum(
            not any(result.model.get(abs(lit), False) == (lit > 0) for lit in clause)
            for clause in instance.clauses
        )
        q_ok = ec_mul(recovered, G) == (
            circuit_mod.as_int(instance.meta["Qx"]),
            circuit_mod.as_int(instance.meta["Qy"]),
        )
        k = (instance.z + instance.rr * recovered) * pow(instance.ss, -1, N) % N
        point = ec_mul(k, G)
        sig_ok = point is not None and point[0] % N == instance.rr
        expected = circuit_mod.as_int(instance.meta["d"])
        output.update({
            "recovered_d": hex(recovered),
            "full_cnf_bad_clauses": bad,
            "Q_match": q_ok,
            "signature_r_match": sig_ok,
            "planted_d_match": recovered == expected,
        })
        if bad == 0 and q_ok and sig_ok:
            output["status"] = "RECOVERED_AND_VERIFIED"
        else:
            output["status"] = "MODEL_REJECTED_BY_PUBLIC_GATE"
    destination = HERE / f"sword_recovery_r{instance.meta['rounds']}.json"
    # Remove the absolute start timestamp from the portable report.
    output["recursive"] = {k: v for k, v in solver.shared.items() if k != "started"}
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
