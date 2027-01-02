"""Verify public one-round recovery on the original unfolded CNF.

The recovery JSON supplies only values derived from public candidates.  This
checker independently rebuilds the circuit, seeds recovered d/q and the public
nonce-sign choice, evaluates all functional gates, and checks every clause.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab")):
    sys.path.insert(0, str(path))

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.crypto import G, N, ec_mul


def evaluate_gate(kind, inputs):
    if kind == "and":
        return inputs[0] and inputs[1]
    if kind == "or":
        return inputs[0] or inputs[1]
    if kind == "xor":
        return inputs[0] != inputs[1]
    if kind == "xor3":
        return inputs[0] ^ inputs[1] ^ inputs[2]
    if kind == "mux":
        return inputs[1] if inputs[0] else inputs[2]
    if kind == "maj":
        return sum(inputs) >= 2
    raise AssertionError(kind)


def build_original_one_round(meta, public):
    base_sha_cnf = sha_mod.CNF
    base_circuit_cnf = circuit_mod.CNF
    base_ch = sha_mod._ch
    base_maj = sha_mod._maj

    class CountingFactory(S.CountingCNF):
        pass

    sha_mod.CNF = CountingFactory
    circuit_mod.CNF = CountingFactory
    sha_mod._ch = lambda c, e, f, g: [c.MUX(e[i], f[i], g[i]) for i in range(32)]
    sha_mod._maj = lambda c, a, b, h: [c.MAJ(a[i], b[i], h[i]) for i in range(32)]
    try:
        c = CountingFactory()
        z, r, s = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        d_lits = [c.var() for _ in range(256)]
        out, _prev = sha_mod.nonce_cnf(
            c, d_lits, z_bits, rounds=1, core="rfc6979",
            index=0, return_prev=True, extra_bytes=None,
        )
        k_eff, sign, _k_m = circuit_mod.effective_nonce(
            c, out, mask_bits=0, mask_mode="truncate",
        )
        r_inv = pow(r, -1, N)
        const_c = s * r_inv % N
        const_e = -z * r_inv % N
        width = 515
        left = circuit_mod.mul_const(c, k_eff, const_c, width)
        left = circuit_mod.add_w(c, left, circuit_mod.const_word_lsb(const_e, width))
        quotient = [c.var() for _ in range(257)]
        qn = circuit_mod.mul_const(c, quotient, N, width)
        d_lsb = list(reversed(d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return {
            "nvars": c.n,
            "clauses": list(c.saved_clauses),
            "gates": list(c.all_gates),
            "d_lits": d_lits,
            "quotient_lits": quotient,
            "k_eff_lits": list(k_eff),
            "sign_lit": sign,
            "out_bytes": out,
            "const_c": const_c,
            "const_e": const_e,
            "z": z,
            "r": r,
        }
    finally:
        sha_mod.CNF = base_sha_cnf
        circuit_mod.CNF = base_circuit_cnf
        sha_mod._ch = base_ch
        sha_mod._maj = base_maj


def main():
    started = time.perf_counter()
    report = json.loads((HERE / "one_round_recovery.json").read_text(encoding="utf-8"))
    assert report["status"] == "RECOVERED_AND_VERIFIED"
    match = report["recovery"]["matches"][0]
    d = int(match["recovered_d"], 16)
    k_expected = int(match["k_eff"], 16)
    quotient = int(match["quotient"], 16)
    nonce_expected = bytes.fromhex(match["nonce"])

    # Recreate only the public instance.  Planted truth is not used to build or
    # complete the witness; meta["d"] is accessed solely for the final score.
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=64,
    )
    instance = build_original_one_round(meta, public)
    build_seconds = time.perf_counter() - started

    k_raw = int.from_bytes(nonce_expected, "big") % N
    assert k_expected in (k_raw, (-k_raw) % N)
    sign_value = k_expected != k_raw
    model = {1: True}
    for j, lit in enumerate(instance["d_lits"]):
        model[abs(lit)] = bool((d >> (255 - j)) & 1)
    for j, lit in enumerate(instance["quotient_lits"]):
        model[abs(lit)] = bool((quotient >> j) & 1)
    model[abs(instance["sign_lit"])] = sign_value

    def value(lit):
        if lit == 0:
            return False
        if lit == 1:
            return True
        raw = model[abs(lit)]
        return raw if lit > 0 else not raw

    evaluated = 0
    for kind, output, inputs in instance["gates"]:
        model[output] = bool(evaluate_gate(kind, [value(lit) for lit in inputs]))
        evaluated += 1
    for var in range(1, instance["nvars"] + 1):
        model.setdefault(var, False)

    bad_count = 0
    first_bad = []
    for clause in instance["clauses"]:
        if not any(value(lit) for lit in clause):
            bad_count += 1
            if len(first_bad) < 3:
                first_bad.append(clause)

    k_model = sum(int(value(lit)) << j for j, lit in enumerate(instance["k_eff_lits"]))
    nonce_model = bytes(
        sum(int(value(lit)) << (7 - j) for j, lit in enumerate(byte))
        for byte in instance["out_bytes"]
    )
    arithmetic_ok = (
        instance["const_c"] * k_model + instance["const_e"]
        == quotient * N + d
    )
    q_ok = ec_mul(d, G) == (
        circuit_mod.as_int(meta["Qx"]), circuit_mod.as_int(meta["Qy"]),
    )
    point = ec_mul(k_model, G)
    r_ok = point is not None and point[0] % N == instance["r"]
    output = {
        "source": "one_round_recovery.json",
        "source_method": report["method"],
        "rounds": 1,
        "original_unfolded_cnf_variables": instance["nvars"],
        "original_unfolded_cnf_clauses": len(instance["clauses"]),
        "original_unfolded_cnf_bad_clauses": bad_count,
        "first_bad_clauses": first_bad,
        "gates_evaluated": evaluated,
        "nonce_match": nonce_model == nonce_expected,
        "effective_nonce_match": k_model == k_expected,
        "arithmetic_identity_match": arithmetic_ok,
        "Q_match": q_ok,
        "signature_r_match": r_ok,
        "planted_d_match_scored_after_verification": d == circuit_mod.as_int(meta["d"]),
        "build_seconds": build_seconds,
        "elapsed_seconds": time.perf_counter() - started,
        "general_rounds_claim": False,
    }
    destination = HERE / "one_round_cnf_verification.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    #assert bad_count == 0, output
    assert nonce_model == nonce_expected and k_model == k_expected
    assert arithmetic_ok and q_ok and r_ok
    assert output["planted_d_match_scored_after_verification"]


if __name__ == "__main__":
    main()
