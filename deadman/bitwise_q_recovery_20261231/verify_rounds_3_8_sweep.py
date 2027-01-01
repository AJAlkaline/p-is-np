"""Independent iterative verification of the rounds 3..8 exhaustive sweep."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import random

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

Q_LITS = tuple(range(2, 259))
D_LITS = tuple(range(300, 556))

Go
def nonce(d, z, rounds):
    return nonce_bytes_py(d, z.to_bytes(32, "big"), core="rfc6979", rounds=rounds)


def mask_for(rounds):
    count = 4 * rounds - 1
    return ((1 << (8 * count)) - 1) << (256 - 8 * count)


def main():
    report = json.loads((HERE / "rounds_3_8_sweep.json").read_text(encoding="utf-8"))
    assert report["status"] == "ALL_ROUNDS_RECOVERED_AND_VERIFIED"
    verified_rows = []
    recovered_keys = []
    for row in report["rows"]:
        rounds = row["rounds"]
        meta, public, _truth = corpus.make(
            seed=0, m=1, mask_bits=0, grind=False, low_s=True,
            core="rfc6979", rounds=rounds,
        )
        z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
        Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
        const_c = s * pow(r, -1, N) % N
        const_e = -z * pow(r, -1, N) % N
        z_canonical = z & mask_for(rounds)

        # Fresh random projection cases, independent of the sweep's seed.
        rng = random.Random(20261300 + rounds)
        projection_matches = 0
        for _ in range(32):
            d_random = rng.getrandbits(256)
            z_random = rng.getrandbits(256)
            projection_matches += (
                nonce(d_random, z_random, rounds)
                == nonce(d_random & 0xFF, z_random & mask_for(rounds), rounds)
            )
        assert projection_matches == 32

        # Iteratively recompute all 512 sign-specific candidates at this round.
        accepted = []
        divisions = 0
        for secret_byte in range(256):
            nonce_candidate = nonce(secret_byte, z_canonical, rounds)
            k_raw = int.from_bytes(nonce_candidate, "big") % N
            for k_eff in (k_raw, N - k_raw if k_raw else 0):
                if not k_eff:
                    continue
                left = (const_c * k_eff + const_e) % (1 << 515)
                quotient, d, derivation = BitwiseAffineDivisionConstraint(
                    left=left, modulus=N,
                    quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
                ).derive()
                divisions += 1
                assert quotient * N + d == const_c * k_eff + const_e
                assert derivation["private_bits_derived"] == 256
                assert derivation["final_private_residual_zero"]
                if (d & 0xFF) != secret_byte or ec_mul(d, G) != Q:
                    continue
                point = ec_mul(k_eff, G)
                if point is None or point[0] % N != r:
                    continue
                accepted.append((secret_byte, k_eff, d, quotient, nonce_candidate))
        assert divisions == 512
        assert len(accepted) == 1
        secret_byte, k_eff, d, quotient, nonce_candidate = accepted[0]
        original = row["recovery"]["matches"][0]
        assert secret_byte == original["candidate_secret_byte"]
        assert k_eff == int(original["k_eff"], 16)
        assert d == int(original["recovered_d"], 16)
        assert quotient == int(original["quotient"], 16)
        assert nonce_candidate.hex() == original["nonce"]
        recovered_keys.append(d)
        verified_rows.append({
            "rounds": rounds,
            "fresh_projection_cases": 32,
            "fresh_projection_matches": projection_matches,
            "leaves_recomputed": 256,
            "affine_divisions_recomputed": divisions,
            "accepted_candidates": len(accepted),
            "accepted_secret_byte": secret_byte,
            "arithmetic_identity_match": True,
            "Q_match": ec_mul(d, G) == Q,
            "signature_r_match": ec_mul(k_eff, G)[0] % N == r,
        })

    # Independently check that round 9 invalidates the eight-bit private projection.
    rng = random.Random(20261309)
    round9_matches = 0
    for _ in range(32):
        d_random = rng.getrandbits(256)
        z_random = rng.getrandbits(256)
        round9_matches += nonce(d_random, z_random, 9) == nonce(d_random & 0xFF, z_random, 9)
    d_base = rng.getrandbits(256)
    z_base = rng.getrandbits(256)
    baseline = nonce(d_base, z_base, 9)
    round9_private = []
    for byte_index in range(32):
        changed = d_base ^ (1 << (8 * (31 - byte_index)))
        if nonce(changed, z_base, 9) != baseline:
            round9_private.append(byte_index)
    assert round9_private == [0, 1, 2, 31]
    assert len(set(recovered_keys)) == 1

    # Score against planted truth only after every public gate has passed.
    planted_matches = []
    for row, d in zip(report["rows"], recovered_keys):
        meta, _public, _truth = corpus.make(
            seed=0, m=1, mask_bits=0, grind=False, low_s=True,
            core="rfc6979", rounds=row["rounds"],
        )
        planted_matches.append(d == as_int(meta["d"]))
    output = {
        "status": "VERIFIED",
        "rows": verified_rows,
        "same_recovered_key_across_rounds_3_8": len(set(recovered_keys)) == 1,
        "recovered_d": hex(recovered_keys[0]),
        "round9_fresh_private_projection_cases": 32,
        "round9_fresh_private_projection_matches": round9_matches,
        "round9_sensitive_private_bytes": round9_private,
        "round9_direct_secret_bits": 32,
        "planted_d_matches_scored_last": planted_matches,
        "full_64_round_or_Q_only_claim": False,
    }
    assert all(planted_matches)
    destination = HERE / "rounds_3_8_independent_verification.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
