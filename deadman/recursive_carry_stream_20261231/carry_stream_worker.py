"""Backward full-circuit residual worker with exact gate/carry instrumentation."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from array import array
import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "full_round_recovery_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streaming as S
from full_round_worker import build_full_round
from carry_stream_sword import (
    CarryResourceAbort, CarryStreamingSword, index_gate_records,
)
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul


ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
TIME_LIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else 45.0


def add_pb_term(coefficients, rhs, weight, lit):
    if lit == 0:
        return
    if lit == 1:
        rhs[0] -= weight
        return
    var = abs(lit)
    if lit > 0:
        coefficients[var] = coefficients.get(var, 0) + weight
    else:
        rhs[0] -= weight
        coefficients[var] = coefficients.get(var, 0) - weight


def main():
    total_started = time.perf_counter()
    print(f"BUILD_START rounds={ROUNDS} mode=recursive_carry_stream", flush=True)
    instance = build_full_round(factory_base=S.CountingCNF, rounds=ROUNDS)
    clauses = instance["clauses"]
    nvars = instance["nvars"]
    total = len(clauses)
    print(
        f"BUILD_DONE nvars={nvars} clauses={total} gates={len(instance['gates'])} "
        f"seconds={time.perf_counter()-total_started:.3f}",
        flush=True,
    )

    gate_kinds, gate_inputs, adder_role, adder_gates, gate_stats = index_gate_records(
        nvars, instance["gates"],
    )
    instance["gates"] = None
    print("GATE_INDEX " + json.dumps(gate_stats), flush=True)

    # affine_backward.py: reversed last-use is total-1-first_forward_occurrence.
    first = array("i", [-1]) * (nvars + 1)
    for index, clause in enumerate(clauses):
        for lit in clause:
            var = abs(lit)
            if var <= nvars and first[var] == -1:
                first[var] = index
    last_reverse = array("i", [-1]) * (nvars + 1)
    for var in range(2, nvars + 1):
        if first[var] >= 0:
            last_reverse[var] = total - 1 - first[var]
    del first

    step_path = HERE / f"carry_r{ROUNDS}_steps.jsonl"
    solver = CarryStreamingSword(
        nvars, last_reverse, total,
        prefix_vars=set(abs(lit) for lit in instance["d_lits"]),
        full_clauses=None,
        all_gates=adder_gates,
        gate_kinds=gate_kinds,
        gate_inputs=gate_inputs,
        adder_role=adder_role,
        strict_step_limit=False,
        active_clause_cap=7 * nvars - 1,
        generated_clause_cap=7 * nvars - 1,
        step_log_path=step_path,
    )
    solver.ready_batch = 1
    solver.decision_limit = 8
    solver.decision_guess = False

    coefficients = {}
    rhs = [-instance["const_e"]]
    for j, lit in enumerate(instance["k_eff_lits"]):
        add_pb_term(coefficients, rhs, instance["const_c"] << j, lit)
    for j, lit in enumerate(instance["quotient_lits"]):
        add_pb_term(coefficients, rhs, -(N << j), lit)
    for j, lit in enumerate(instance["d_lsb"]):
        add_pb_term(coefficients, rhs, -(1 << j), lit)
    solver.pb_terms = [(coef, var) for var, coef in coefficients.items() if coef]
    solver.pb_rhs = rhs[0]

    print(
        f"SOLVER_START budget={TIME_LIMIT} direction=backward "
        f"pb_terms={len(solver.pb_terms)} adder_gates={len(adder_gates)} "
        f"full_indices=false guessing=false strict_step=false",
        flush=True,
    )
    started = time.perf_counter()
    status = "STREAM_IN_PROGRESS"
    model = None
    finish_error = None
    resource_detail = None
    last_report = started
    streamed = 0
    try:
        for clause in reversed(clauses):
            solver.add_clause(clause)
            streamed += 1
            now = time.perf_counter()
            if now - last_report >= 10:
                last_report = now
                print(
                    f"PROGRESS t={now-started:.1f} idx={solver.clause_index}/{total} "
                    f"active={len(solver.clauses)} boundary={len(solver.boundary)} "
                    f"steps={solver.residual_steps} elim={solver.eliminations} "
                    f"functional={solver.functional_eliminations} "
                    f"raw_over7={solver.raw_steps_over_limit} "
                    f"post_over7={solver.post_cleanup_steps_over_limit} "
                    f"generated={solver.cumulative_generated_resolvents} "
                    f"decisions={solver.decisions} guesses={solver.guess_decisions} "
                    f"unsat={solver.unsat}",
                    flush=True,
                )
            if solver.unsat:
                status = "UNSAT_STREAM"
                break
            if now - started >= TIME_LIMIT:
                status = "ABORTED_TIME_LIMIT"
                break
        else:
            if not solver.unsat:
                try:
                    model = solver.finish()
                    status = "MODEL" if model is not None else "ABORTED_NO_MODEL"
                except CarryResourceAbort as exc:
                    status = exc.status
                    resource_detail = exc.detail
                except Exception as exc:
                    finish_error = repr(exc)
                    status = "ABORTED_INCOMPLETE"
            else:
                status = "UNSAT_STREAM"
    except CarryResourceAbort as exc:
        status = exc.status
        resource_detail = exc.detail
    finally:
        solver.close()

    output = {
        "status": status,
        "rounds": ROUNDS,
        "method": "backward one-variable residual stream + lazy functional gates + paired adder/carry lookahead + PB closure",
        "direction": "backward",
        "nvars": nvars,
        "clauses": total,
        "clauses_streamed": streamed,
        "build_seconds": started - total_started,
        "solve_seconds": time.perf_counter() - started,
        "elapsed_seconds": time.perf_counter() - total_started,
        "solver_budget_seconds": TIME_LIMIT,
        "full_clause_indices_built": False,
        "full_gate_probe_indices_built": False,
        "selective_adder_probe_indices_built": True,
        "lazy_functional_gate_definitions": True,
        "decision_guess_enabled": solver.decision_guess,
        "guess_decisions": solver.guess_decisions,
        "pb_terms": len(solver.pb_terms),
        "pb_rhs": solver.pb_rhs,
        "residual_steps": solver.residual_steps,
        "history_eliminations": len(solver.history),
        "active_clauses": len(solver.clauses),
        "max_active_clauses": solver.max_active_clauses,
        "boundary_variables": len(solver.boundary),
        "max_boundary_variables": solver.max_boundary,
        "decisions": solver.decisions,
        "forced_decisions": solver.forced_decisions,
        "common_decisions": solver.common_decisions,
        "relaxed_steps_base_raw_accounting": solver.relaxed_steps,
        "unsat_flag": solver.unsat,
        "resource_detail": resource_detail,
        "finish_error": finish_error,
        "gate_index": gate_stats,
        "step_log_file": step_path.name,
        "carry_metrics": solver.stats_snapshot(),
        "planted_witness_supplied_to_solver": False,
    }
    if model is not None:
        model[1] = True
        recovered = 0
        for lit in instance["d_lits"]:
            recovered = (recovered << 1) | int(bool(model.get(abs(lit), False)))
        bad = sum(
            not any(model.get(abs(lit), False) == (lit > 0) for lit in clause)
            for clause in clauses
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
    destination = HERE / f"carry_r{ROUNDS}_worker.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("WORKER_RESULT " + json.dumps(output), flush=True)


if __name__ == "__main__":
    main()
