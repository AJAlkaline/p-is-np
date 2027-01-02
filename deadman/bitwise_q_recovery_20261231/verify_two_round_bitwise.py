"""Independent exhaustive replay of the two-round bit recovery report."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "lab"), str(HERE)):
    if path not in sys.path:
        sys.path.insert(0, path)

from bitwise_affine_sword import BitwiseAffineDivisionConstraint
from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py

ROUNDS = 2
WIDTH = 515
Z_TOP7_MASK = ((1 << 56) - 1) << 200
Q_LITS = tuple(range(2, 259))
D_LITS = tuple(range(300, 556))


def expected_trace():
    trace = []

    def visit(prefix):
        depth = len(prefix)
        text = "".join(map(str, prefix))
        if depth < 8:
            trace.append(("branch", depth, text))
            for bit in (0, 1):
                visit(prefix + (bit,))
        else:
            trace.append(("leaf", 8, text))

    visit(())
    return trace


def main():
    report = json.loads((HERE / "two_round_bitwise_recovery.json").read_text(encoding="utf-8"))
    assert report["status"] == "RECOVERED_AND_VERIFIED"
    search = report["search"]
    observed_trace = [
        (node["node"], node["depth"], node["prefix_msb"])
        for node in search["branch_trace"]
    ]
    expected = expected_trace()
    assert observed_trace == expected
    assert len(expected) == 511

    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=ROUNDS,
    )
    z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    accepted = []
    divisions = 0
    for secret_byte in range(256):
        nonce = nonce_bytes_py(
            secret_byte, (z & Z_TOP7_MASK).to_bytes(32, "big"),
            core="rfc6979", rounds=ROUNDS,
        )
        k_raw = int.from_bytes(nonce, "big") % N
        for k_eff in (k_raw, (-k_raw) % N):
            if not k_eff:
                continue
            left = (const_c * k_eff + const_e) % (1 << WIDTH)
            quotient, d, derivation = BitwiseAffineDivisionConstraint(
                left=left, modulus=N,
                quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
            ).derive()
            divisions += 1
            assert quotient * N + d == const_c * k_eff + const_e
            if (d & 0xFF) != secret_byte or ec_mul(d, G) != Q:
                continue
            point = ec_mul(k_eff, G)
            if point is None or point[0] % N != r:
                continue
            accepted.append((secret_byte, k_eff, d, quotient, nonce, derivation))
    assert divisions == 512
    assert len(accepted) == 1
    secret_byte, k_eff, d, quotient, nonce, derivation = accepted[0]
    match = search["matches"][0]
    assert secret_byte == match["candidate_secret_byte"]
    assert k_eff == int(match["k_eff"], 16)
    assert d == int(match["recovered_d"], 16)
    assert quotient == int(match["quotient"], 16)
    assert nonce.hex() == match["nonce"]

    # Replay every public division residual using independently recomputed L.
    left = const_c * k_eff + const_e
    remainder = 0
    quotient_replay = 0
    for step in derivation["division_steps"]:
        index = step["input_bit_index"]
        input_bit = (left >> index) & 1
        assert input_bit == step["input_bit"]
        accumulator = 2 * remainder + input_bit
        quotient_bit = int(accumulator >= N)
        assert quotient_bit == step["quotient_bit"]
        remainder = accumulator - quotient_bit * N
        assert remainder == int(step["remainder_after"], 16)
        quotient_replay = (quotient_replay << 1) | quotient_bit
    assert quotient_replay == quotient
    assert remainder == d

    residual = remainder
    bits = []
    for step in derivation["remainder_steps"]:
        bit = int(residual >= 1 << step["d_bit_index"])
        assert bit == step["bit"]
        residual -= bit << step["d_bit_index"]
        assert residual == int(step["residual_after"], 16)
        bits.append(bit)
    assert residual == 0
    assert len(bits) == 256
    assert bits == [int(bit) for bit in match["recovered_d_bits_msb"]]
    assert int("".join(map(str, bits)), 2) == d

    folded = report["folded_sword"]
    original = report["original_cnf_verification"]
    output = {
        "status": "VERIFIED",
        "branch_trace_nodes_replayed": len(expected),
        "branch_nodes": search["branch_nodes"],
        "leaves_recomputed": 256,
        "affine_divisions_recomputed": divisions,
        "accepted_candidates": len(accepted),
        "accepted_secret_byte": secret_byte,
        "accepted_secret_bits_msb": format(secret_byte, "08b"),
        "division_steps_replayed": len(derivation["division_steps"]),
        "private_bit_steps_replayed": len(bits),
        "final_private_residual_zero": residual == 0,
        "folded_sword_status": folded["status"],
        "folded_cnf_bad_clauses": folded["full_cnf_bad_clauses"],
        "original_unfolded_cnf_clauses": original["original_unfolded_cnf_clauses"],
        "original_unfolded_cnf_bad_clauses": original["original_unfolded_cnf_bad_clauses"],
        "nonce_match": original["nonce_match"],
        "effective_nonce_match": original["effective_nonce_match"],
        "arithmetic_identity_match": original["arithmetic_identity_match"],
        "Q_match": ec_mul(d, G) == Q,
        "signature_r_match": ec_mul(k_eff, G)[0] % N == r,
        "planted_d_match_scored_last": d == as_int(meta["d"]),
        "full_64_round_or_Q_only_claim": False,
    }
    assert folded["full_cnf_bad_clauses"] == 0
    assert original["original_unfolded_cnf_bad_clauses"] == 0
    destination = HERE / "two_round_independent_verification.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    assert output["planted_d_match_scored_last"]


if __name__ == "__main__":
    main()
