"""Two-round ECDSA recovery with an exact eight-bit branch tree.

Only public r,s,z,Q and candidate secret-byte bits enter recovery. Each leaf
computes its two-round nonce from the canonical public projection, then uses
forward bit-recursive affine division. The unique public candidate is solved
again through Sword's verified folded-CNF front end and checked against the
original unfolded two-round CNF. Planted truth is used only for final scoring.
"""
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
    str(ROOT / "two_round_affine_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    if path not in sys.path:
        sys.path.insert(0, path)

import streaming as S
from bitwise_affine_sword import (
    BitwiseAffineDivisionConstraint,
    ForwardBitwiseReverseSwordOfOrigin,
)
from verify_two_round_cnf import build_original_two_round, evaluate_gate
from rfc6979lab import corpus, circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py

ROUNDS = 2
WIDTH = 515
Z_TOP7_MASK = ((1 << 56) - 1) << 200
QUOTIENT_PLACEHOLDERS_MSB = tuple(range(2, 259))
REMAINDER_PLACEHOLDERS_MSB = tuple(range(300, 556))


def projected_nonce(secret_byte, z):
    return nonce_bytes_py(
        secret_byte, (z & Z_TOP7_MASK).to_bytes(32, "big"),
        core="rfc6979", rounds=ROUNDS,
    )


def derive_leaf(secret_byte, z, r, s, Q):
    """Return the leaf record and all publicly accepted sign candidates."""
    nonce = projected_nonce(secret_byte, z)
    k_raw = int.from_bytes(nonce, "big") % N
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    accepted = []
    divisions = 0
    for k_eff in (k_raw, (-k_raw) % N):
        if k_eff == 0:
            continue
        left = (const_c * k_eff + const_e) % (1 << WIDTH)
        constraint = BitwiseAffineDivisionConstraint(
            left=left, modulus=N,
            quotient_lits_msb=QUOTIENT_PLACEHOLDERS_MSB,
            remainder_lits_msb=REMAINDER_PLACEHOLDERS_MSB,
        )
        quotient, d, derivation = constraint.derive()
        divisions += 1
        assert const_c * k_eff + const_e == quotient * N + d
        byte_consistent = (d & 0xFF) == secret_byte
        q_ok = ec_mul(d, G) == Q
        if not byte_consistent or not q_ok:
            continue
        point = ec_mul(k_eff, G)
        r_ok = point is not None and point[0] % N == r
        if not r_ok:
            continue
        accepted.append({
            "candidate_secret_byte": secret_byte,
            "candidate_secret_bits_msb": format(secret_byte, "08b"),
            "recovered_d": hex(d),
            "recovered_d_bits_msb": format(d, "0256b"),
            "k_eff": hex(k_eff),
            "quotient": hex(quotient),
            "nonce": nonce.hex(),
            "secret_byte_consistent": byte_consistent,
            "Q_match": q_ok,
            "signature_r_match": r_ok,
            "derivation": derivation,
        })
    return {
        "divisions": divisions,
        "distinct_nonce": k_raw,
        "accepted": accepted,
    }


def search_public(meta, public):
    z, r, s = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
    Q = (circuit_mod.as_int(meta["Qx"]), circuit_mod.as_int(meta["Qy"]))
    trace = []
    matches = []
    divisions = 0

    def visit(prefix):
        nonlocal divisions
        depth = len(prefix)
        if depth < 8:
            trace.append({
                "node": "branch", "depth": depth,
                "prefix_msb": "".join(map(str, prefix)),
            })
            for bit in (0, 1):
                visit(prefix + (bit,))
            return
        secret_byte = sum(bit << (7 - index) for index, bit in enumerate(prefix))
        leaf = derive_leaf(secret_byte, z, r, s, Q)
        divisions += leaf["divisions"]
        matches.extend(leaf["accepted"])
        trace.append({
            "node": "leaf", "depth": 8,
            "prefix_msb": "".join(map(str, prefix)),
            "candidate_secret_byte": secret_byte,
            "accepted_candidates": len(leaf["accepted"]),
        })

    visit(())
    branch_nodes = sum(node["node"] == "branch" for node in trace)
    leaves = sum(node["node"] == "leaf" for node in trace)
    assert branch_nodes == 255 and leaves == 256
    return {
        "secret_branch_bits": 8,
        "branch_order": "MSB_to_LSB_zero_then_one",
        "branch_nodes": branch_nodes,
        "leaves": leaves,
        "affine_divisions_performed": divisions,
        "accepted_candidates": len(matches),
        "matches": matches,
        "branch_trace": trace,
    }


def build_folded_instance(meta, public, k_eff):
    """Build only the public affine ECDSA relation for a fixed nonce candidate."""
    z, rr, ss = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
    base_cnf = circuit_mod.CNF

    class CountingFactory(S.CountingCNF):
        pass

    circuit_mod.CNF = CountingFactory
    try:
        c = CountingFactory()
        d_lits = [c.var() for _ in range(256)]
        quotient = [c.var() for _ in range(257)]
        r_inv = pow(rr, -1, N)
        const_c = ss * r_inv % N
        const_e = -z * r_inv % N
        left_value = (const_c * k_eff + const_e) % (1 << WIDTH)
        left = circuit_mod.const_word_lsb(left_value, WIDTH)
        qn = circuit_mod.mul_const(c, quotient, N, WIDTH)
        d_lsb = list(reversed(d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (WIDTH - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return {
            "nvars": c.n, "clauses": tuple(c.saved_clauses),
            "gates": list(c.all_gates), "d_lits": d_lits,
            "quotient_lits": quotient, "left_value": left_value,
            "const_c": const_c, "const_e": const_e,
            "z": z, "r": rr, "s": ss,
        }
    finally:
        circuit_mod.CNF = base_cnf


def solve_folded_with_sword(meta, public, match, time_limit=30.0):
    k_eff = int(match["k_eff"], 16)
    instance = build_folded_instance(meta, public, k_eff)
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
    output = {
        "status": result.status,
        "method": result.method,
        "nvars": instance["nvars"],
        "clauses": len(instance["clauses"]),
        "solve_seconds": time.perf_counter() - started,
        "reverse_steps": result.steps,
        "word_report": solver.word_report,
    }
    if result.model is None:
        return output
    d = 0
    model_bits = []
    for lit in instance["d_lits"]:
        bit = int(bool(result.model[abs(lit)]))
        model_bits.append(bit)
        d = (d << 1) | bit
    quotient = sum(
        int(bool(result.model[abs(lit)])) << j
        for j, lit in enumerate(instance["quotient_lits"])
    )
    bad = sum(not any(
        result.model.get(abs(lit), False) == (lit > 0) for lit in clause
    ) for clause in instance["clauses"])
    derived_bits = [step["bit"] for step in solver.word_report["derivation"]["remainder_steps"]]
    q_ok = ec_mul(d, G) == (
        circuit_mod.as_int(meta["Qx"]), circuit_mod.as_int(meta["Qy"]),
    )
    point = ec_mul(k_eff, G)
    r_ok = point is not None and point[0] % N == instance["r"]
    arithmetic_ok = instance["const_c"] * k_eff + instance["const_e"] == quotient * N + d
    candidate_ok = d == int(match["recovered_d"], 16) and quotient == int(match["quotient"], 16)
    output.update({
        "recovered_d": hex(d),
        "quotient": hex(quotient),
        "full_cnf_bad_clauses": bad,
        "derived_bits_equal_model_bits": derived_bits == model_bits,
        "arithmetic_identity_match": arithmetic_ok,
        "public_candidate_match": candidate_ok,
        "Q_match": q_ok,
        "signature_r_match": r_ok,
    })
    if (
        bad == 0 and derived_bits == model_bits and arithmetic_ok
        and candidate_ok and q_ok and r_ok
    ):
        output["status"] = "RECOVERED_AND_VERIFIED"
    else:
        output["status"] = "MODEL_REJECTED_BY_PUBLIC_GATE"
    return output


def verify_original_cnf(meta, public, match):
    instance = build_original_two_round(meta, public)
    d = int(match["recovered_d"], 16)
    k_expected = int(match["k_eff"], 16)
    quotient = int(match["quotient"], 16)
    nonce_expected = bytes.fromhex(match["nonce"])
    k_raw = int.from_bytes(nonce_expected, "big") % N
    assert k_expected in (k_raw, (-k_raw) % N)
    sign_value = k_expected != k_raw
    model = {1: True}
    for j, lit in enumerate(instance["d_lits"]):
        model[abs(lit)] = bool((d >> (255 - j)) & 1)
    for j, lit in enumerate(instance["quotient_lits"]):
        model[abs(lit)] = bool((quotient >> j) & 1)
    sign_lit = instance["sign_lit"]
    if sign_lit in (0, 1):
        assert int(sign_lit) == int(sign_value)
    else:
        model[abs(sign_lit)] = sign_value

    def value(lit):
        if lit == 0:
            return False
        if lit == 1:
            return True
        raw = model[abs(lit)]
        return raw if lit > 0 else not raw

    evaluated = 0
    for kind, output, inputs in instance["gates"]:
        if kind == "fa":
            continue
        model[output] = bool(evaluate_gate(kind, [value(lit) for lit in inputs]))
        evaluated += 1
    for var in range(1, instance["nvars"] + 1):
        model.setdefault(var, False)
    bad = sum(not any(value(lit) for lit in clause) for clause in instance["clauses"])
    k_model = sum(int(value(lit)) << j for j, lit in enumerate(instance["k_eff_lits"]))
    nonce_model = bytes(
        sum(int(value(lit)) << (7 - j) for j, lit in enumerate(byte))
        for byte in instance["out_bytes"]
    )
    arithmetic_ok = instance["const_c"] * k_model + instance["const_e"] == quotient * N + d
    q_ok = ec_mul(d, G) == (
        circuit_mod.as_int(meta["Qx"]), circuit_mod.as_int(meta["Qy"]),
    )
    point = ec_mul(k_model, G)
    r_ok = point is not None and point[0] % N == instance["r"]
    return {
        "original_unfolded_cnf_variables": instance["nvars"],
        "original_unfolded_cnf_clauses": len(instance["clauses"]),
        "original_unfolded_cnf_bad_clauses": bad,
        "gates_evaluated": evaluated,
        "nonce_match": nonce_model == nonce_expected,
        "effective_nonce_match": k_model == k_expected,
        "arithmetic_identity_match": arithmetic_ok,
        "Q_match": q_ok,
        "signature_r_match": r_ok,
    }


def main():
    time_limit = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=ROUNDS,
    )
    search = search_public(meta, public)
    print(json.dumps({key: value for key, value in search.items() if key not in {"matches", "branch_trace"}}, indent=2), flush=True)
    if search["accepted_candidates"] != 1:
        raise AssertionError("public recovery was not unique")
    match = search["matches"][0]
    folded = solve_folded_with_sword(meta, public, match, time_limit=time_limit)
    assert folded["status"] == "RECOVERED_AND_VERIFIED", folded
    original = verify_original_cnf(meta, public, match)
    assert original["original_unfolded_cnf_bad_clauses"] == 0, original
    assert all(original[key] for key in (
        "nonce_match", "effective_nonce_match", "arithmetic_identity_match",
        "Q_match", "signature_r_match",
    ))
    output = {
        "status": "RECOVERED_AND_VERIFIED",
        "method": "eight_bit_recursive_public_search+ForwardBitwiseReverseSwordOfOrigin",
        "rounds": ROUNDS,
        "planted_witness_supplied_to_recovery_or_solver": False,
        "search": search,
        "folded_sword": folded,
        "original_cnf_verification": original,
        "elapsed_seconds": time.perf_counter() - started,
        "scope": {
            "two_round_reduced_construction": True,
            "secret_search_space": 256,
            "full_64_round_claim": False,
            "Q_only_ECDLP_claim": False,
            "general_residual_width_or_polynomial_time_claim": False,
        },
    }
    output["planted_d_match_scored_last"] = (
        int(match["recovered_d"], 16) == circuit_mod.as_int(meta["d"])
    )
    destination = HERE / "two_round_bitwise_recovery.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": output["status"],
        "recovered_d": match["recovered_d"],
        "accepted_candidates": search["accepted_candidates"],
        "branch_nodes": search["branch_nodes"],
        "leaves": search["leaves"],
        "affine_divisions": search["affine_divisions_performed"],
        "folded_sword_status": folded["status"],
        "folded_cnf_bad_clauses": folded["full_cnf_bad_clauses"],
        "original_cnf_bad_clauses": original["original_unfolded_cnf_bad_clauses"],
        "Q_match": original["Q_match"],
        "signature_r_match": original["signature_r_match"],
        "planted_d_match_scored_last": output["planted_d_match_scored_last"],
        "elapsed_seconds": output["elapsed_seconds"],
    }, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert output["planted_d_match_scored_last"]


if __name__ == "__main__":
    main()
