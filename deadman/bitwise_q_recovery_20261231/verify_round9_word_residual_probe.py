"""Independent verification of the round-9 word/residual boundary probe.

Uses the original reduced-round SHA reference and integer divmod, not the
probe's tracer or BitwiseAffineDivisionConstraint.  The entire bounded public
candidate domain is audited again; planted truth is scored only afterwards.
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
for path in (str(ROOT / "lab"),):
    if path not in sys.path:
        sys.path.insert(0, path)

from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import G, N, ec_mul
import rfc6979lab.sha256_cnf as sha

ROUNDS = 9
M32 = 0xFFFFFFFF
PRIVATE_MASK = (0xFFFFFF << 232) | 0xFF
WIDTH = 515
X_BITS = 6
X_SIZE = 1 << X_BITS
Y_SIZE = 1 << 8


def nonce_for(d, z):
    return sha.nonce_bytes_py(d, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS)


def make_inner_blocks(d, z):
    inner = (
        bytes(x ^ 0x36 for x in bytes(64))
        + bytes([1]) * 32 + b"\x00"
        + d.to_bytes(32, "big") + z.to_bytes(32, "big")
    )
    padded = bytearray(inner)
    bit_length = len(inner) * 8
    padded.append(0x80)
    while len(padded) % 64 != 56:
        padded.append(0)
    padded += bit_length.to_bytes(8, "big")
    blocks = [
        [int.from_bytes(padded[off + 4 * i:off + 4 * i + 4], "big") for i in range(16)]
        for off in range(0, len(padded), 64)
    ]
    return inner, bytes(padded), blocks


def compression(H, block, rounds=ROUNDS):
    return sha._compress_py(H, block, rounds)


def working_state(H, block, rounds):
    out = compression(H, block, rounds)
    return tuple((out[i] - H[i]) & M32 for i in range(8))


def structural_verification():
    rng = random.Random(2026123199)
    projection_matches = 0
    for _ in range(32):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        projection_matches += nonce_for(d, z) == nonce_for(d & PRIVATE_MASK, z)

    layout_matches = 0
    digest_matches = 0
    reconstruction_matches = 0
    late_output_matches = 0
    prestate_matches = 0
    for _ in range(32):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        x = d >> 232
        y = d & 0xFF
        inner, padded, blocks = make_inner_blocks(d, z)
        H0 = compression(list(sha.IV), blocks[0])
        S1 = compression(H0, blocks[1])
        S2 = compression(S1, blocks[2])
        digest = b"".join(v.to_bytes(4, "big") for v in S2)
        digest_matches += digest == sha.sha256_rounds_py(inner, ROUNDS)
        layout_matches += (
            len(blocks) == 3
            and blocks[1][8] == x
            and blocks[2][0] == ((y << 24) | ((z >> 232) & 0xFFFFFF))
        )
        pre = working_state(H0, blocks[1], 8)
        a8, b8, c8, d8, e8, f8, g8, h8 = pre
        S1_e = sha._rotr_i(e8, 6) ^ sha._rotr_i(e8, 11) ^ sha._rotr_i(e8, 25)
        ch = (e8 & f8) ^ ((~e8 & M32) & g8)
        t1_base = (h8 + S1_e + ch + sha.K[8]) & M32
        S0 = sha._rotr_i(a8, 2) ^ sha._rotr_i(a8, 13) ^ sha._rotr_i(a8, 22)
        mj = (a8 & b8) ^ (a8 & c8) ^ (b8 & c8)
        t2 = (S0 + mj) & M32
        x_from_e = ((S1[4] - H0[4] - d8) & M32) - t1_base
        x_from_a = ((S1[0] - H0[0] - t2) & M32) - t1_base
        reconstruction_matches += (x_from_e & M32) == x and (x_from_a & M32) == x

        bit = rng.randrange(24)
        flipped_blocks = list(blocks)
        flipped_blocks[1] = list(blocks[1])
        flipped_blocks[1][8] ^= 1 << bit
        flipped_pre = working_state(H0, flipped_blocks[1], 8)
        flipped_S1 = compression(H0, flipped_blocks[1])
        prestate_matches += flipped_pre == pre
        changed = [i for i in range(8) if S1[i] != flipped_S1[i]]
        late_output_matches += changed == [0, 4]

    d = rng.getrandbits(256)
    z = rng.getrandbits(256)
    _inner, _padded, blocks = make_inner_blocks(d, z)
    H0 = compression(list(sha.IV), blocks[0])
    S1 = compression(H0, blocks[1])
    base_after0 = working_state(S1, blocks[2], 1)
    x_positions = set()
    y_positions = set()
    for bit in range(24):
        altered = [list(block) for block in blocks]
        altered[1][8] ^= 1 << bit
        altered_S1 = compression(H0, altered[1])
        altered_after0 = working_state(altered_S1, altered[2], 1)
        x_positions.update(i for i in range(8) if altered_after0[i] != base_after0[i])
    for bit in range(8):
        altered = [list(block) for block in blocks]
        altered[2][0] ^= 1 << bit
        altered_after0 = working_state(S1, altered[2], 1)
        y_positions.update(i for i in range(8) if altered_after0[i] != base_after0[i])
    overlap = sorted(x_positions & y_positions)
    return {
        "fresh_projection_cases": 32,
        "fresh_projection_matches": projection_matches,
        "layout_cases": 32,
        "layout_matches": layout_matches,
        "reference_inner_digest_matches": digest_matches,
        "x_reconstruction_matches": reconstruction_matches,
        "pre_round8_independence_matches": prestate_matches,
        "only_S1_words_0_and_4_change_matches": late_output_matches,
        "x_positions_after_block2_round0": sorted(x_positions),
        "y_positions_after_block2_round0": sorted(y_positions),
        "x_y_overlap_positions": overlap,
        "passed": (
            projection_matches == 32 and layout_matches == 32
            and digest_matches == 32 and reconstruction_matches == 32
            and prestate_matches == 32 and late_output_matches == 32
            and overlap == [0, 4]
        ),
    }


def private_bit_residual_zero(d):
    residual = d
    for bit_index in range(255, -1, -1):
        place = 1 << bit_index
        if residual >= place:
            residual -= place
    return residual == 0


def audit_bounded_public_domain(z, r, s, Q):
    stats = {key: 0 for key in (
        "divisions", "division_identities", "zero_private_residuals",
        "projection_consistent", "Q_matches", "r_matches", "accepted",
    )}
    matches = []
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    for x_small in range(X_SIZE):
        for y in range(Y_SIZE):
            secret = (x_small << 232) | y
            nonce = nonce_for(secret, z)
            k_raw = int.from_bytes(nonce, "big") % N
            for k_eff in (k_raw, (-k_raw) % N):
                if not k_eff:
                    continue
                left = (const_c * k_eff + const_e) % (1 << WIDTH)
                quotient, d = divmod(left, N)
                stats["divisions"] += 1
                identity = const_c * k_eff + const_e == quotient * N + d
                stats["division_identities"] += identity
                residual_zero = private_bit_residual_zero(d)
                stats["zero_private_residuals"] += residual_zero
                assert identity and residual_zero
                if (d & PRIVATE_MASK) != secret:
                    continue
                stats["projection_consistent"] += 1
                q_ok = ec_mul(d, G) == Q
                stats["Q_matches"] += q_ok
                if not q_ok:
                    continue
                point = ec_mul(k_eff, G)
                r_ok = point is not None and point[0] % N == r
                stats["r_matches"] += r_ok
                if not r_ok:
                    continue
                stats["accepted"] += 1
                matches.append({
                    "candidate_secret_projection": hex(secret),
                    "recovered_d": hex(d),
                    "k_eff": hex(k_eff),
                    "quotient": hex(quotient),
                    "nonce": nonce.hex(),
                })
    return stats, matches


def main():
    started = time.perf_counter()
    source = json.loads((HERE / "round9_word_residual_probe.json").read_text(encoding="utf-8"))
    structural = structural_verification()
    assert structural["passed"], structural
    print(json.dumps({"stage": "independent_structure", "passed": structural["passed"]}, indent=2), flush=True)

    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=ROUNDS,
    )
    z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    stats, matches = audit_bounded_public_domain(z, r, s, Q)
    expected = source["bounded_public_residual_experiment"]["complete_leaf_results"]
    stats_match = stats == expected
    matches_match = matches == [
        {key: row[key] for key in (
            "candidate_secret_projection", "recovered_d", "k_eff", "quotient", "nonce",
        )}
        for row in source["bounded_public_residual_experiment"]["accepted_diagnostic_matches"]
    ]
    assert stats_match, {"expected": expected, "actual": stats}
    assert matches_match

    # Only after the public audit may the planted value be consulted.
    planted = as_int(meta["d"])
    planted_secret = planted & PRIVATE_MASK
    planted_nonce = nonce_for(planted_secret, z)
    planted_k = int.from_bytes(planted_nonce, "big") % N
    r_inv = pow(r, -1, N)
    c = s * r_inv % N
    e = -z * r_inv % N
    planted_gate = False
    for k_eff in (planted_k, (-planted_k) % N):
        quotient, d = divmod((c * k_eff + e) % (1 << WIDTH), N)
        if (
            c * k_eff + e == quotient * N + d
            and d == planted and (d & PRIVATE_MASK) == planted_secret
            and ec_mul(d, G) == Q
        ):
            point = ec_mul(k_eff, G)
            planted_gate |= point is not None and point[0] % N == r
    assert planted_gate

    output = {
        "status": "PASS",
        "source_status": source["status"],
        "structural_verification": structural,
        "bounded_public_audit": {
            "candidate_leaves": X_SIZE * Y_SIZE,
            "actual_full_32_bit_space_searched": False,
            "counts": stats,
            "counts_match_probe": stats_match,
            "accepted_matches_match_probe": matches_match,
            "sound_public_prefix_prunes": source["bounded_public_residual_experiment"]["prefix_tree"]["sound_public_prefix_prunes"],
        },
        "planted_candidate_public_gate_scored_last": planted_gate,
        "full_round9_key_recovered": False,
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "round9_word_residual_independent_verification.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
