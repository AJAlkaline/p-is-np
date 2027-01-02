"""Independently replay saved bit residuals and public ECDSA acceptance gates."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "lab"))

from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import G, N, ec_mul


def main():
    report = json.loads((HERE / "bitwise_q_recovery.json").read_text(encoding="utf-8"))
    accepted = [row for row in report["attempts"] if row["status"] == "RECOVERED_AND_VERIFIED"]
    assert len(accepted) == 1
    row = accepted[0]
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=0,
    )
    z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
    d = int(row["recovered_d"], 16)
    quotient = int(row["quotient"], 16)
    k_eff = int(row["k_eff"], 16)
    const_c = s * pow(r, -1, N) % N
    const_e = -z * pow(r, -1, N) % N
    left = const_c * k_eff + const_e

    derivation = row["word_report"]["derivation"]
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
    assert bits == [int(bit) for bit in row["recovered_d_bits_msb"]]
    assert len(bits) == 256
    assert int("".join(map(str, bits)), 2) == d

    q_point = ec_mul(d, G)
    q_ok = q_point == (as_int(meta["Qx"]), as_int(meta["Qy"]))
    nonce_point = ec_mul(k_eff, G)
    r_ok = nonce_point is not None and nonce_point[0] % N == r
    arithmetic_ok = quotient * N + d == left
    output = {
        "status": "VERIFIED" if q_ok and r_ok and arithmetic_ok else "REJECTED",
        "division_steps_replayed": len(derivation["division_steps"]),
        "private_bit_steps_replayed": len(bits),
        "final_private_residual_zero": residual == 0,
        "arithmetic_identity_match": arithmetic_ok,
        "Q_match": q_ok,
        "signature_r_match": r_ok,
        "planted_d_match_scored_last": d == as_int(meta["d"]),
        "full_64_round_or_Q_only_claim": False,
    }
    destination = HERE / "independent_verification.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    assert output["status"] == "VERIFIED"
    assert output["planted_d_match_scored_last"]


if __name__ == "__main__":
    main()
