"""Public-only zero-round fold followed by reverse Sword key recovery.

The nonce fold uses the reduced-round construction's public input independence.
Sword receives only symbolic d and quotient variables plus the public affine
ECDSA relation; neither planted d nor a satisfying assignment is supplied.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab"), str(HERE)):
    sys.path.insert(0, str(path))

import streaming as S
from reverse_sword import ReverseSwordOfOrigin
from rfc6979lab import corpus, circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py
import lucky_seven as ls


def build_instance(k_eff):
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=0,
    )
    z, rr, ss = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
    base_cnf = circuit_mod.CNF

    class CountingFactory(S.CountingCNF):
        pass

    circuit_mod.CNF = CountingFactory
    try:
        c = CountingFactory()
        d_lits = [c.var() for _ in range(256)]
        quotient = [c.var() for _ in range(257)]
        width = 515
        r_inv = pow(rr, -1, N)
        const_c = ss * r_inv % N
        const_e = -z * r_inv % N
        left_value = (const_c * k_eff + const_e) % (1 << width)
        left = circuit_mod.const_word_lsb(left_value, width)
        qn = circuit_mod.mul_const(c, quotient, N, width)
        d_lsb = list(reversed(d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return {
            "meta": meta, "z": z, "r": rr, "s": ss,
            "nvars": c.n, "clauses": tuple(c.saved_clauses),
            "gates": list(c.all_gates), "d_lits": d_lits,
            "quotient_lits": quotient, "left_value": left_value,
            "const_c": const_c, "const_e": const_e,
        }
    finally:
        circuit_mod.CNF = base_cnf


def main():
    time_limit = float(sys.argv[1]) if len(sys.argv) > 1 else 75.0
    max_attempts = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    # Any input demonstrates the same zero-round nonce; no secret is used.
    nonce = nonce_bytes_py(0, bytes(32), core="rfc6979", rounds=0)
    k_raw = int.from_bytes(nonce, "big") % N
    attempts = []
    started = time.perf_counter()
    for k_eff in (k_raw, (-k_raw) % N):
        instance = build_instance(k_eff)
        solver = ReverseSwordOfOrigin(
            instance["nvars"], instance["clauses"],
            gates=instance["gates"], preprocess="index", global_xor=False,
            residual_anf=False, elimination_rup=True,
            branch_clause_limit=5000, max_branch_depth=64,
            time_limit=time_limit, local_check_budget=20000,
        )
        solve_started = time.perf_counter()
        result = solver.solve()
        row = {
            "k_eff": hex(k_eff),
            "status": result.status,
            "nvars": instance["nvars"],
            "clauses": len(instance["clauses"]),
            "solve_seconds": time.perf_counter() - solve_started,
            "steps": result.steps,
            "max_total": result.max_total,
            "eliminations": result.stats.eliminations,
            "recursive": {k: v for k, v in solver.shared.items() if k != "started"},
        }
        if result.model is not None:
            recovered = 0
            for lit in instance["d_lits"]:
                recovered = (recovered << 1) | int(bool(result.model[abs(lit)]))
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
                "quotient": hex(quotient),
                "full_cnf_bad_clauses": bad,
                "arithmetic_identity_match": arithmetic_ok,
                "Q_match": q_ok,
                "signature_r_match": sig_ok,
                "planted_d_match_scored_after_recovery": (
                    recovered == circuit_mod.as_int(instance["meta"]["d"])
                ),
            })
            if bad == 0 and arithmetic_ok and q_ok and sig_ok:
                row["status"] = "RECOVERED_AND_VERIFIED"
            else:
                row["status"] = "MODEL_REJECTED_BY_PUBLIC_GATE"
        attempts.append(row)
        print(json.dumps(row, indent=2), flush=True)
        if row["status"] == "RECOVERED_AND_VERIFIED" or len(attempts) >= max_attempts:
            break
    output = {
        "status": attempts[-1]["status"],
        "method": "public zero-round nonce fold + ReverseSwordOfOrigin arithmetic solve",
        "rounds": 0,
        "planted_witness_supplied_to_solver": False,
        "elapsed_seconds": time.perf_counter() - started,
        "attempts": attempts,
        "general_rounds_claim": False,
    }
    destination = HERE / "folded_round0_sword_recovery.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
