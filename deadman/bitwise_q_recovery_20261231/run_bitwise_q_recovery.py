"""Run public planted zero-round ECDSA recovery through forward bit residuals."""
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
    str(ROOT / "reverse_residual_recovery_20261231"),
    str(ROOT / "word_level_recovery_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    if path not in sys.path:
        sys.path.insert(0, path)

from folded_round0_sword import build_instance
from bitwise_affine_sword import (
    BitwiseAffineDivisionConstraint,
    ForwardBitwiseReverseSwordOfOrigin,
)
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py


def solve_candidate(k_eff, time_limit=30.0):
    instance = build_instance(k_eff)
    arithmetic = BitwiseAffineDivisionConstraint(
        left=instance["left_value"], modulus=N,
        quotient_lits_msb=tuple(reversed(instance["quotient_lits"])),
        remainder_lits_msb=tuple(instance["d_lits"]),
    )
    solver = ForwardBitwiseReverseSwordOfOrigin(
        instance["nvars"], instance["clauses"], arithmetic=arithmetic,
        gates=instance["gates"], preprocess="index", global_xor=False,
        residual_anf=False, elimination_rup=True,
        branch_clause_limit=5000, max_branch_depth=64,
        time_limit=time_limit, local_check_budget=20000,
    )
    started = time.perf_counter()
    result = solver.solve()
    row = {
        "k_eff": hex(k_eff),
        "status": result.status,
        "method": result.method,
        "nvars": instance["nvars"],
        "clauses": len(instance["clauses"]),
        "solve_seconds": time.perf_counter() - started,
        "reverse_steps": result.steps,
        "word_report": solver.word_report,
        "planted_witness_supplied_to_solver": False,
        "Q_role": "independent_public_acceptance_gate_not_a_CNF_constraint",
    }
    if result.model is None:
        return row

    recovered = 0
    model_d_bits = []
    for lit in instance["d_lits"]:
        bit = int(bool(result.model[abs(lit)]))
        model_d_bits.append(bit)
        recovered = (recovered << 1) | bit
    derived_bits = [
        step["bit"] for step in solver.word_report["derivation"]["remainder_steps"]
    ]
    quotient = sum(
        int(bool(result.model[abs(lit)])) << j
        for j, lit in enumerate(instance["quotient_lits"])
    )
    bad = sum(not any(
        result.model.get(abs(lit), False) == (lit > 0) for lit in clause
    ) for clause in instance["clauses"])
    q_ok = ec_mul(recovered, G) == (
        circuit_mod.as_int(instance["meta"]["Qx"]),
        circuit_mod.as_int(instance["meta"]["Qy"]),
    )
    point = ec_mul(k_eff, G)
    sig_ok = point is not None and point[0] % N == instance["r"]
    arithmetic_ok = (
        instance["const_c"] * k_eff + instance["const_e"]
        == quotient * N + recovered
    )
    row.update({
        "recovered_d": hex(recovered),
        "recovered_d_bits_msb": "".join(map(str, model_d_bits)),
        "derived_bits_equal_model_bits": derived_bits == model_d_bits,
        "quotient": hex(quotient),
        "full_cnf_bad_clauses": bad,
        "arithmetic_identity_match": arithmetic_ok,
        "Q_match": q_ok,
        "signature_r_match": sig_ok,
        "planted_d_match_scored_after_recovery": (
            recovered == circuit_mod.as_int(instance["meta"]["d"])
        ),
    })
    if (
        bad == 0 and arithmetic_ok and q_ok and sig_ok
        and derived_bits == model_d_bits and len(model_d_bits) == 256
    ):
        row["status"] = "RECOVERED_AND_VERIFIED"
    else:
        row["status"] = "MODEL_REJECTED_BY_PUBLIC_GATE"
    return row


def main():
    time_limit = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    max_attempts = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    nonce = nonce_bytes_py(0, bytes(32), core="rfc6979", rounds=0)
    k_raw = int.from_bytes(nonce, "big") % N
    started = time.perf_counter()
    attempts = []
    for k_eff in (k_raw, (-k_raw) % N):
        row = solve_candidate(k_eff, time_limit=time_limit)
        attempts.append(row)
        print(json.dumps({
            key: value for key, value in row.items() if key != "word_report"
        }, indent=2), flush=True)
        if row["status"] == "RECOVERED_AND_VERIFIED" or len(attempts) >= max_attempts:
            break
    accepted = [row for row in attempts if row["status"] == "RECOVERED_AND_VERIFIED"]
    output = {
        "status": "RECOVERED_AND_VERIFIED" if len(accepted) == 1 else "NOT_RECOVERED",
        "method": "ForwardBitwiseReverseSwordOfOrigin",
        "rounds": 0,
        "accepted_candidates": len(accepted),
        "elapsed_seconds": time.perf_counter() - started,
        "attempts": attempts,
        "scope": {
            "degenerate_zero_round_public_constant_nonce": True,
            "full_64_round_claim": False,
            "Q_only_ECDLP_claim": False,
            "general_residual_width_or_polynomial_time_claim": False,
        },
    }
    destination = HERE / "bitwise_q_recovery.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in output.items() if key != "attempts"}, indent=2))
    print(f"wrote {destination.name}", flush=True)
    if output["status"] != "RECOVERED_AND_VERIFIED":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
