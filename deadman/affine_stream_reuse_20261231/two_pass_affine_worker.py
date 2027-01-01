"""Two-pass forward affine streaming with no retained full clause list."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "full_round_recovery_20261231"),
    str(ROOT / "lab"),
):
    sys.path.insert(0, str(path))

import streaming as S
from full_round_worker import build_full_round
from full_round_worker_lean import ClauseOnlyCNF
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul


ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
TIME_LIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else 45.0


class ScheduleOnlyCNF(ClauseOnlyCNF):
    """Count clauses and record last use, but retain neither clauses nor gates."""

    def _emit(self, clause):
        index = self.clause_count
        self.clause_count += 1
        for literal in clause:
            var = abs(int(literal))
            if var >= len(self.last_use):
                self.last_use.extend([-1] * (var + 1 - len(self.last_use)))
            self.last_use[var] = index


class StreamTimeout(Exception):
    pass


class StreamUnsat(Exception):
    pass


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
    print(f"BUILD_START rounds={ROUNDS} mode=two_pass_schedule", flush=True)
    first = build_full_round(ScheduleOnlyCNF, rounds=ROUNDS)
    total = first["total_clauses"]
    print(
        f"BUILD_DONE nvars={first['nvars']} clauses={total} "
        f"seconds={time.perf_counter()-total_started:.3f} retained_clauses=0",
        flush=True,
    )
    solver = S.StreamingSword(
        first["nvars"], first["last_use"], total,
        prefix_vars=set(abs(lit) for lit in first["d_lits"]),
        full_clauses=None, all_gates=None,
    )
    solver.decision_guess = False  # no unbacktracked guesses

    coefficients = {}
    rhs = [-first["const_e"]]
    for j, lit in enumerate(first["k_eff_lits"]):
        add_pb_term(coefficients, rhs, first["const_c"] << j, lit)
    for j, lit in enumerate(first["quotient_lits"]):
        add_pb_term(coefficients, rhs, -(N << j), lit)
    for j, lit in enumerate(first["d_lsb"]):
        add_pb_term(coefficients, rhs, -(1 << j), lit)
    solver.pb_terms = [(coef, var) for var, coef in coefficients.items() if coef]
    solver.pb_rhs = rhs[0]

    started = time.perf_counter()
    print(
        f"SOLVER_START budget={TIME_LIMIT} direction=forward "
        f"pb_terms={len(solver.pb_terms)} full_clause_list=false guessing=false",
        flush=True,
    )

    class StreamingFactory(S.StreamingCNF):
        def __init__(self):
            super().__init__(solver)
            self.last_report = started

        def add_clause(self, lits):
            super().add_clause(lits)
            now = time.perf_counter()
            if now - self.last_report >= 10:
                self.last_report = now
                print(
                    f"PROGRESS t={now-started:.1f} idx={solver.clause_index}/{total} "
                    f"active={len(solver.clauses)} boundary={len(solver.boundary)} "
                    f"steps={solver.residual_steps} history={len(solver.history)} "
                    f"decisions={solver.decisions} guesses={solver.guess_decisions} "
                    f"unsat={solver.unsat}",
                    flush=True,
                )
            if solver.unsat:
                raise StreamUnsat()
            if now - started >= TIME_LIMIT:
                raise StreamTimeout()

    status = "STREAM_IN_PROGRESS"
    second = None
    model = None
    finish_error = None
    try:
        second = build_full_round(StreamingFactory, rounds=ROUNDS)
        status = "STREAM_COMPLETE"
    except StreamTimeout:
        status = "ABORTED_TIME_LIMIT"
    except StreamUnsat:
        status = "UNSAT_STREAM"

    if status == "STREAM_COMPLETE":
        try:
            model = solver.finish()
            status = "MODEL" if model is not None else "ABORTED_NO_MODEL"
        except Exception as exc:
            finish_error = repr(exc)
            status = "ABORTED_INCOMPLETE"

    output = {
        "status": status,
        "rounds": ROUNDS,
        "method": "affine_solve forward two-pass stream + gate projection + PB closure",
        "nvars": first["nvars"],
        "clauses": total,
        "clauses_streamed": solver.clause_index,
        "build_seconds": started - total_started,
        "solve_seconds": time.perf_counter() - started,
        "elapsed_seconds": time.perf_counter() - total_started,
        "solver_budget_seconds": TIME_LIMIT,
        "full_clause_list_retained": False,
        "full_clause_indices_built": False,
        "gate_probe_indices_built": False,
        "streaming_gate_definitions": True,
        "decision_guess_enabled": solver.decision_guess,
        "guess_decisions": solver.guess_decisions,
        "pb_terms": len(solver.pb_terms),
        "residual_steps": solver.residual_steps,
        "history_eliminations": len(solver.history),
        "active_clauses": len(solver.clauses),
        "max_active_clauses": solver.max_active_clauses,
        "boundary_variables": len(solver.boundary),
        "max_boundary_variables": solver.max_boundary,
        "decisions": solver.decisions,
        "forced_decisions": solver.forced_decisions,
        "common_decisions": solver.common_decisions,
        "relaxed_steps": solver.relaxed_steps,
        "unsat_flag": solver.unsat,
        "finish_error": finish_error,
        "planted_witness_supplied_to_solver": False,
    }

    if model is not None and second is not None:
        model[1] = True

        class VerifyFactory(ScheduleOnlyCNF):
            last_instance = None

            def __init__(self):
                super().__init__()
                self.bad = 0
                VerifyFactory.last_instance = self

            def _emit(self, clause):
                if not any(model.get(abs(lit), False) == (lit > 0) for lit in clause):
                    self.bad += 1

        build_full_round(VerifyFactory, rounds=ROUNDS)
        bad = VerifyFactory.last_instance.bad
        recovered = 0
        for lit in second["d_lits"]:
            recovered = (recovered << 1) | int(bool(model.get(abs(lit), False)))
        q_ok = ec_mul(recovered, G) == (
            circuit_mod.as_int(second["meta"]["Qx"]),
            circuit_mod.as_int(second["meta"]["Qy"]),
        )
        k = (second["z"] + second["r"] * recovered) * pow(second["s"], -1, N) % N
        point = ec_mul(k, G)
        sig_ok = point is not None and point[0] % N == second["r"]
        output.update({
            "recovered_d": hex(recovered),
            "full_cnf_bad_clauses": bad,
            "full_cnf_verification_passes": 1,
            "Q_match": q_ok,
            "signature_r_match": sig_ok,
            "planted_d_match_scored_after_recovery": (
                recovered == circuit_mod.as_int(second["meta"]["d"])
            ),
        })
        output["status"] = (
            "RECOVERED_AND_VERIFIED" if bad == 0 and q_ok and sig_ok
            else "MODEL_REJECTED_BY_PUBLIC_GATE"
        )

    destination = HERE / f"two_pass_affine_r{ROUNDS}_worker.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("WORKER_RESULT " + json.dumps(output), flush=True)


if __name__ == "__main__":
    main()
