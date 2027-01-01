"""Dependency and exhaustive public-recovery sweep for RFC6979 rounds 3..8.

For these reduced rounds the sensitive seed block reads d[31] and a growing
prefix of public z, but no other private byte. Each round is tested against the
canonical projection and then exhaustively searched as an eight-bit binary
tree. Round 9 is included only as a dependency-boundary negative control.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import random
import time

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

WIDTH = 515
Q_LITS = tuple(range(2, 259))
D_LITS = tuple(range(300, 556))
RANDOM_CASES_PER_ROUND = 64


def public_z_bytes(rounds):
    # Sensitive block W[0] = d[31] || z[0:3]; each additional
    # executed round reads one further four-byte word of z.
    return 4 * rounds - 1


def z_mask(rounds):
    count = public_z_bytes(rounds)
    return ((1 << (8 * count)) - 1) << (256 - 8 * count)


def nonce_for(d, z, rounds):
    return nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=rounds,
    )


def projected_nonce(d, z, rounds):
    return nonce_for(d & 0xFF, z & z_mask(rounds), rounds)


def flip_byte(value, byte_index):
    return value ^ (1 << (8 * (31 - byte_index)))


def dependency_tests(rounds):
    rng = random.Random(20261240 + rounds)
    projection_matches = 0
    for _ in range(RANDOM_CASES_PER_ROUND):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        projection_matches += nonce_for(d, z, rounds) == projected_nonce(d, z, rounds)

    d_base = rng.getrandbits(256)
    z_base = rng.getrandbits(256)
    baseline = nonce_for(d_base, z_base, rounds)
    sensitive_private = [
        index for index in range(32)
        if nonce_for(flip_byte(d_base, index), z_base, rounds) != baseline
    ]
    sensitive_public = [
        index for index in range(32)
        if nonce_for(d_base, flip_byte(z_base, index), rounds) != baseline
    ]
    expected_public = list(range(public_z_bytes(rounds)))
    return {
        "rounds": rounds,
        "canonical_private": "d & 0xff (d[31] only)",
        "canonical_public_z_bytes": public_z_bytes(rounds),
        "canonical_public_z_mask": hex(z_mask(rounds)),
        "random_full_to_canonical_cases": RANDOM_CASES_PER_ROUND,
        "random_full_to_canonical_matches": projection_matches,
        "all_projection_checks_passed": projection_matches == RANDOM_CASES_PER_ROUND,
        "sensitive_private_bytes_observed": sensitive_private,
        "sensitive_private_bytes_expected": [31],
        "private_dependency_matches_expected": sensitive_private == [31],
        "sensitive_public_z_bytes_observed": sensitive_public,
        "sensitive_public_z_bytes_expected": expected_public,
        "public_dependency_matches_expected": sensitive_public == expected_public,
    }


def recover_round(meta, public, rounds):
    z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    canonical_z = z & z_mask(rounds)
    matches = []
    nonces = []
    stats = {"branch_nodes": 0, "leaves": 0, "affine_divisions": 0}

    def evaluate_leaf(prefix):
        secret_byte = sum(bit << (7 - index) for index, bit in enumerate(prefix))
        nonce = nonce_for(secret_byte, canonical_z, rounds)
        nonces.append(nonce)
        k_raw = int.from_bytes(nonce, "big") % N
        for k_eff in (k_raw, (-k_raw) % N):
            if not k_eff:
                continue
            left = (const_c * k_eff + const_e) % (1 << WIDTH)
            quotient, d, derivation = BitwiseAffineDivisionConstraint(
                left=left, modulus=N,
                quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
            ).derive()
            stats["affine_divisions"] += 1
            assert quotient * N + d == const_c * k_eff + const_e
            assert derivation["private_bits_derived"] == 256
            assert derivation["final_private_residual_zero"]
            if (d & 0xFF) != secret_byte or ec_mul(d, G) != Q:
                continue
            point = ec_mul(k_eff, G)
            if point is None or point[0] % N != r:
                continue
            matches.append({
                "candidate_secret_byte": secret_byte,
                "candidate_secret_bits_msb": format(secret_byte, "08b"),
                "recovered_d": hex(d),
                "k_eff": hex(k_eff),
                "quotient": hex(quotient),
                "nonce": nonce.hex(),
                "secret_byte_consistent": True,
                "arithmetic_identity_match": True,
                "Q_match": True,
                "signature_r_match": True,
            })
        stats["leaves"] += 1

    def visit(prefix):
        if len(prefix) == 8:
            evaluate_leaf(prefix)
            return
        stats["branch_nodes"] += 1
        for bit in (0, 1):
            visit(prefix + (bit,))

    visit(())
    assert stats["branch_nodes"] == 255
    assert stats["leaves"] == 256
    assert stats["affine_divisions"] == 512
    return {
        "secret_branch_bits": 8,
        "branch_order": "MSB_to_LSB_zero_then_one",
        **stats,
        "distinct_nonces_over_256_secret_bytes": len(set(nonces)),
        "accepted_candidates": len(matches),
        "matches": matches,
    }


def round9_boundary():
    rounds = 9
    rng = random.Random(20261249)
    projection_matches = 0
    for _ in range(RANDOM_CASES_PER_ROUND):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        # Keep z intact to isolate the failure of the eight-bit private projection.
        projection_matches += nonce_for(d, z, rounds) == nonce_for(d & 0xFF, z, rounds)
    d_base = rng.getrandbits(256)
    z_base = rng.getrandbits(256)
    baseline = nonce_for(d_base, z_base, rounds)
    sensitive_private = [
        index for index in range(32)
        if nonce_for(flip_byte(d_base, index), z_base, rounds) != baseline
    ]
    return {
        "rounds": rounds,
        "eight_bit_private_projection_random_cases": RANDOM_CASES_PER_ROUND,
        "eight_bit_private_projection_matches": projection_matches,
        "eight_bit_projection_still_valid": projection_matches == RANDOM_CASES_PER_ROUND,
        "sensitive_private_bytes_observed": sensitive_private,
        "sensitive_private_bytes_expected": [0, 1, 2, 31],
        "private_dependency_matches_expected": sensitive_private == [0, 1, 2, 31],
        "direct_secret_bits_if_enumerated": 32,
        "direct_secret_candidates_if_enumerated": 2 ** 32,
        "recovery_attempted": False,
        "reason": "round 9 reads W[8], introducing d[0], d[1], and d[2]",
    }


def main():
    started = time.perf_counter()
    rows = []
    for rounds in range(3, 9):
        round_started = time.perf_counter()
        dependency = dependency_tests(rounds)
        assert dependency["all_projection_checks_passed"], dependency
        assert dependency["private_dependency_matches_expected"], dependency
        assert dependency["public_dependency_matches_expected"], dependency
        meta, public, _truth = corpus.make(
            seed=0, m=1, mask_bits=0, grind=False, low_s=True,
            core="rfc6979", rounds=rounds,
        )
        recovery = recover_round(meta, public, rounds)
        row = {
            "rounds": rounds,
            "dependency": dependency,
            "recovery": recovery,
            "elapsed_seconds": time.perf_counter() - round_started,
        }
        rows.append(row)
        print(json.dumps({
            "rounds": rounds,
            "private_bytes": dependency["sensitive_private_bytes_observed"],
            "public_z_bytes": dependency["canonical_public_z_bytes"],
            "projection_matches": dependency["random_full_to_canonical_matches"],
            "distinct_nonces": recovery["distinct_nonces_over_256_secret_bytes"],
            "accepted_candidates": recovery["accepted_candidates"],
            "elapsed_seconds": row["elapsed_seconds"],
        }, indent=2), flush=True)

    boundary = round9_boundary()
    assert not boundary["eight_bit_projection_still_valid"], boundary
    assert boundary["private_dependency_matches_expected"], boundary

    # Planted truth is consulted only after all public recovery is complete.
    for row in rows:
        meta, _public, _truth = corpus.make(
            seed=0, m=1, mask_bits=0, grind=False, low_s=True,
            core="rfc6979", rounds=row["rounds"],
        )
        matches = row["recovery"]["matches"]
        row["planted_d_match_scored_last"] = (
            len(matches) == 1 and int(matches[0]["recovered_d"], 16) == as_int(meta["d"])
        )

    all_unique = all(row["recovery"]["accepted_candidates"] == 1 for row in rows)
    all_planted = all(row["planted_d_match_scored_last"] for row in rows)
    output = {
        "status": "ALL_ROUNDS_RECOVERED_AND_VERIFIED" if all_unique and all_planted else "SWEEP_FAILED",
        "method": "exact_dependency_projection+complete_eight_bit_tree+forward_bit_residual_division+Q/r_gates",
        "rounds_tested": [3, 4, 5, 6, 7, 8],
        "rows": rows,
        "round9_boundary": boundary,
        "elapsed_seconds": time.perf_counter() - started,
        "scope": {
            "public_Q_and_r_recovery_checks": True,
            "full_original_CNF_checked_at_every_round": False,
            "full_64_round_claim": False,
            "Q_only_ECDLP_claim": False,
            "general_polynomial_time_claim": False,
        },
    }
    destination = HERE / "rounds_3_8_sweep.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": output["status"],
        "rounds": output["rounds_tested"],
        "unique_recoveries": [row["recovery"]["accepted_candidates"] for row in rows],
        "planted_matches": [row["planted_d_match_scored_last"] for row in rows],
        "round9_private_bytes": boundary["sensitive_private_bytes_observed"],
        "round9_eight_bit_projection_matches": boundary["eight_bit_private_projection_matches"],
        "elapsed_seconds": output["elapsed_seconds"],
    }, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert output["status"] == "ALL_ROUNDS_RECOVERED_AND_VERIFIED"


if __name__ == "__main__":
    main()
