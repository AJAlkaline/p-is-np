"""Round-9 word/carry-residual boundary probe.

This does not claim full round-9 recovery.  It validates the exact 32-bit
canonical secret projection, traces the first RFC6979 HMAC inner compressions,
and tests whether the late W[8] addition gives a smaller x/y interface or any
sound public-prefix pruning.  A bounded Cartesian experiment uses Sword's
forward bit-recursive affine division at complete candidate leaves only.
Planted truth is consulted only after all public searching is finished.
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
import rfc6979lab.sha256_cnf as sha

ROUNDS = 9
M32 = 0xFFFFFFFF
PRIVATE_MASK = (0xFFFFFF << 232) | 0xFF
WIDTH = 515
Q_LITS = tuple(range(2, 259))
D_LITS = tuple(range(300, 556))
RANDOM_PROJECTION_CASES = 64
TRACER_RANDOM_CASES = 96
DEPENDENCY_BASE_CASES = 8
DIAGNOSTIC_X_BITS = 6
DIAGNOSTIC_X_SIZE = 1 << DIAGNOSTIC_X_BITS
DIAGNOSTIC_Y_SIZE = 1 << 8


def canonical_d(d):
    return d & PRIVATE_MASK


def split_secret(d):
    db = d.to_bytes(32, "big")
    return int.from_bytes(db[:3], "big"), db[31]


def nonce_for(d, z):
    return sha.nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS,
    )


def state_bytes(H):
    return b"".join(word.to_bytes(4, "big") for word in H)


def traced_compress(H, block, rounds=ROUNDS):
    """Instrumented copy of sha256_cnf._compress_py for diagnostic tracing."""
    W = list(block[:16])
    for t in range(16, rounds):
        s0 = sha._rotr_i(W[t - 15], 7) ^ sha._rotr_i(W[t - 15], 18) ^ (W[t - 15] >> 3)
        s1 = sha._rotr_i(W[t - 2], 17) ^ sha._rotr_i(W[t - 2], 19) ^ (W[t - 2] >> 10)
        W.append((W[t - 16] + s0 + W[t - 7] + s1) & M32)
    a, b, c, d, e, f, g, h = H
    pre_round_states = []
    post_round_states = []
    round8 = None
    for t in range(rounds):
        pre_round_states.append((a, b, c, d, e, f, g, h))
        S1 = sha._rotr_i(e, 6) ^ sha._rotr_i(e, 11) ^ sha._rotr_i(e, 25)
        ch = (e & f) ^ ((~e & M32) & g)
        t1_base = (h + S1 + ch + sha.K[t]) & M32
        t1 = (t1_base + W[t]) & M32
        S0 = sha._rotr_i(a, 2) ^ sha._rotr_i(a, 13) ^ sha._rotr_i(a, 22)
        mj = (a & b) ^ (a & c) ^ (b & c)
        t2 = (S0 + mj) & M32
        if t == 8:
            round8 = {"t1_base_without_W8": t1_base, "t1": t1, "t2": t2, "W8": W[8]}
        h, g, f, e = g, f, e, (d + t1) & M32
        d, c, b, a = c, b, a, (t1 + t2) & M32
        post_round_states.append((a, b, c, d, e, f, g, h))
    out = [(H[i] + v) & M32 for i, v in enumerate((a, b, c, d, e, f, g, h))]
    return out, {
        "input_H": tuple(H),
        "pre_round_states": pre_round_states,
        "post_round_states": post_round_states,
        "round8": round8,
    }


def first_hmac_inner(d, z):
    """Trace HMAC(K=0^32, V=1^32 || 00 || d32 || z32) inner SHA."""
    key = bytes(32)
    message = bytes([1]) * 32 + b"\x00" + d.to_bytes(32, "big") + z.to_bytes(32, "big")
    key_block = key + bytes(64 - len(key))
    inner = bytes(x ^ 0x36 for x in key_block) + message
    padded = bytearray(inner)
    bitlen = len(inner) * 8
    padded.append(0x80)
    while len(padded) % 64 != 56:
        padded.append(0)
    padded += bitlen.to_bytes(8, "big")
    blocks = [
        [int.from_bytes(padded[off + 4 * i:off + 4 * i + 4], "big") for i in range(16)]
        for off in range(0, len(padded), 64)
    ]
    H = list(sha.IV)
    traces = []
    for block in blocks:
        H, trace = traced_compress(H, block)
        traces.append(trace)
    return {
        "message": message,
        "inner": inner,
        "padded": bytes(padded),
        "blocks": blocks,
        "states": [list(trace["post_round_states"][-1]) for trace in traces],
        "chaining_outputs": [
            [(trace["input_H"][i] + trace["post_round_states"][-1][i]) & M32 for i in range(8)]
            for trace in traces
        ],
        "traces": traces,
        "final_H": H,
    }


def validate_projection():
    rng = random.Random(2026123109)
    matches = 0
    for _ in range(RANDOM_PROJECTION_CASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        matches += nonce_for(d, z) == nonce_for(canonical_d(d), z)
    sensitive_rows = []
    for _ in range(DEPENDENCY_BASE_CASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        baseline = nonce_for(d, z)
        private = [
            i for i in range(32)
            if nonce_for(d ^ (1 << (8 * (31 - i))), z) != baseline
        ]
        public = [
            i for i in range(32)
            if nonce_for(d, z ^ (1 << (8 * (31 - i)))) != baseline
        ]
        sensitive_rows.append({"private": private, "public": public})
    private_ok = all(row["private"] == [0, 1, 2, 31] for row in sensitive_rows)
    public_ok = all(row["public"] == list(range(32)) for row in sensitive_rows)
    return {
        "rounds": ROUNDS,
        "canonical_private_mask": hex(PRIVATE_MASK),
        "canonical_formula": "(d & (0xffffff << 232)) | (d & 0xff)",
        "private_bytes_expected": [0, 1, 2, 31],
        "random_full_to_canonical_cases": RANDOM_PROJECTION_CASES,
        "random_full_to_canonical_matches": matches,
        "all_projection_checks_passed": matches == RANDOM_PROJECTION_CASES,
        "fresh_sensitivity_base_cases": DEPENDENCY_BASE_CASES,
        "private_dependency_matches_expected_in_every_case": private_ok,
        "all_32_public_z_bytes_sensitive_in_every_case": public_ok,
        "direct_full_secret_bits": 32,
        "direct_full_secret_candidates": 2 ** 32,
    }


def validate_tracer_and_layout():
    rng = random.Random(2026123110)
    compression_matches = 0
    for _ in range(TRACER_RANDOM_CASES):
        H = [rng.getrandbits(32) for _ in range(8)]
        block = [rng.getrandbits(32) for _ in range(16)]
        actual, _trace = traced_compress(H, block)
        compression_matches += actual == sha._compress_py(H, block, ROUNDS)
    inner_digest_matches = 0
    layout_matches = 0
    for _ in range(RANDOM_PROJECTION_CASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        traced = first_hmac_inner(d, z)
        inner_digest_matches += state_bytes(traced["final_H"]) == sha.sha256_rounds_py(traced["inner"], ROUNDS)
        x, y = split_secret(d)
        zb = z.to_bytes(32, "big")
        expected_w8 = x
        expected_w0 = (y << 24) | int.from_bytes(zb[:3], "big")
        layout_matches += (
            len(traced["blocks"]) == 3
            and traced["blocks"][1][8] == expected_w8
            and traced["blocks"][2][0] == expected_w0
            and traced["blocks"][2][1] == int.from_bytes(zb[3:7], "big")
            and traced["blocks"][2][8] == int.from_bytes(zb[31:32] + b"\x80\x00\x00", "big")
        )
    return {
        "instrumented_compression_random_cases": TRACER_RANDOM_CASES,
        "instrumented_compression_matches_reference": compression_matches,
        "first_inner_sha_random_cases": RANDOM_PROJECTION_CASES,
        "first_inner_sha_digest_matches_reference": inner_digest_matches,
        "word_layout_matches": layout_matches,
        "inner_compression_count": 3,
        "compression_0": "64-byte ipad block; no d or z",
        "compression_1": "V || 00 || d[0:31]; W[8] = 00 || d[0] || d[1] || d[2]",
        "compression_2": "d[31] || z || padding; W[0] = d[31] || z[0] || z[1] || z[2]",
        "x_bits": 24,
        "y_bits": 8,
        "all_reference_checks_passed": (
            compression_matches == TRACER_RANDOM_CASES
            and inner_digest_matches == RANDOM_PROJECTION_CASES
            and layout_matches == RANDOM_PROJECTION_CASES
        ),
    }


def masks(before, after):
    return [hex(a ^ b) for a, b in zip(before, after)]


def words_from_digest(digest):
    return [int.from_bytes(digest[4 * i:4 * i + 4], "big") for i in range(8)]


def dependency_and_final_round_probe():
    rng = random.Random(2026123111)
    reconstruction_cases = 0
    direct_raw_x_exposures = 0
    prestate_independent_cases = 0
    final_t2_independent_cases = 0
    for _ in range(RANDOM_PROJECTION_CASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        base = first_hmac_inner(d, z)
        x, _y = split_secret(d)
        trace = base["traces"][1]
        S1 = base["chaining_outputs"][1]
        pre = trace["pre_round_states"][8]
        H_in = trace["input_H"]
        t1_from_e = (S1[4] - H_in[4] - pre[3]) & M32
        t1_from_a = (S1[0] - H_in[0] - trace["round8"]["t2"]) & M32
        x_from_e = (t1_from_e - trace["round8"]["t1_base_without_W8"]) & M32
        x_from_a = (t1_from_a - trace["round8"]["t1_base_without_W8"]) & M32
        reconstruction_cases += x_from_e == x and x_from_a == x
        direct_raw_x_exposures += sum(word == x for word in S1)
        bit = rng.randrange(24)
        flipped = first_hmac_inner(d ^ (1 << (232 + bit)), z)
        other = flipped["traces"][1]
        prestate_independent_cases += other["pre_round_states"][8] == pre
        final_t2_independent_cases += other["round8"]["t2"] == trace["round8"]["t2"]

    d = rng.getrandbits(256)
    z = rng.getrandbits(256)
    base = first_hmac_inner(d, z)
    base_nonce = words_from_digest(nonce_for(d, z))
    base_S1 = base["chaining_outputs"][1]
    base_S2 = base["chaining_outputs"][2]
    base_block2_round0 = base["traces"][2]["post_round_states"][0]
    rows = []
    union = {
        "x": {"S1": [0] * 8, "S2": [0] * 8, "nonce": [0] * 8, "block2_round0": [0] * 8},
        "y": {"S1": [0] * 8, "S2": [0] * 8, "nonce": [0] * 8, "block2_round0": [0] * 8},
    }
    for group, count, shift in (("x", 24, 232), ("y", 8, 0)):
        for bit in range(count):
            flipped_d = d ^ (1 << (shift + bit))
            other = first_hmac_inner(flipped_d, z)
            other_S1 = other["chaining_outputs"][1]
            other_S2 = other["chaining_outputs"][2]
            other_nonce = words_from_digest(nonce_for(flipped_d, z))
            other_round0 = other["traces"][2]["post_round_states"][0]
            diff = {
                "S1": [a ^ b for a, b in zip(base_S1, other_S1)],
                "S2": [a ^ b for a, b in zip(base_S2, other_S2)],
                "nonce": [a ^ b for a, b in zip(base_nonce, other_nonce)],
                "block2_round0": [a ^ b for a, b in zip(base_block2_round0, other_round0)],
            }
            for stage in diff:
                for i in range(8):
                    union[group][stage][i] |= diff[stage][i]
            rows.append({
                "secret_bit": f"{group}[{bit}]",
                "integer_bit_index": shift + bit,
                "S1_xor_words": [hex(v) for v in diff["S1"]],
                "S2_xor_words": [hex(v) for v in diff["S2"]],
                "nonce_xor_words": [hex(v) for v in diff["nonce"]],
                "block2_post_round0_xor_words": [hex(v) for v in diff["block2_round0"]],
                "S1_changed_bits": sum(v.bit_count() for v in diff["S1"]),
                "S2_changed_bits": sum(v.bit_count() for v in diff["S2"]),
                "nonce_changed_bits": sum(v.bit_count() for v in diff["nonce"]),
            })
    x_rows = [row for row in rows if row["secret_bit"].startswith("x")]
    y_rows = [row for row in rows if row["secret_bit"].startswith("y")]
    x_late_boundary_ok = all(
        all(row["S1_xor_words"][i] == "0x0" for i in (1, 2, 3, 5, 6, 7))
        and row["S1_xor_words"][0] != "0x0"
        and row["S1_xor_words"][4] != "0x0"
        for row in x_rows
    )
    y_absent_from_S1 = all(row["S1_changed_bits"] == 0 for row in y_rows)
    x_round0_positions = sorted({i for row in x_rows for i, value in enumerate(row["block2_post_round0_xor_words"]) if value != "0x0"})
    y_round0_positions = sorted({i for row in y_rows for i, value in enumerate(row["block2_post_round0_xor_words"]) if value != "0x0"})
    overlap = sorted(set(x_round0_positions) & set(y_round0_positions))
    all_nonce_bits_move = all(row["nonce_changed_bits"] > 0 for row in rows)
    return {
        "random_final_round_reconstruction_cases": RANDOM_PROJECTION_CASES,
        "x_reconstructed_from_S1_word0_and_word4_matches": reconstruction_cases,
        "direct_raw_x_word_exposures": direct_raw_x_exposures,
        "pre_round8_state_independent_of_x_cases": prestate_independent_cases,
        "final_round_T2_independent_of_x_cases": final_t2_independent_cases,
        "x_late_W8_boundary_verified_for_all_24_bits": x_late_boundary_ok,
        "y_absent_from_S1_for_all_8_bits": y_absent_from_S1,
        "S1_total_state_bits": 256,
        "S1_x_dependent_word_indices": [0, 4],
        "S1_x_dependent_state_bits_before_bit_diffusion": 64,
        "S1_fixed_word_indices": [1, 2, 3, 5, 6, 7],
        "x_recovery_given_full_S1_and_prestate": "x = ((S1[4]-Hin[4]-d8) mod 2^32 - T1_base) mod 2^32; word 0 gives the same T1 via a9-T2",
        "block2_post_round0_state_order": ["a", "b", "c", "d", "e", "f", "g", "h"],
        "x_sensitive_positions_after_block2_round0": x_round0_positions,
        "y_sensitive_positions_after_block2_round0": y_round0_positions,
        "x_y_overlap_positions_after_block2_round0": overlap,
        "x_y_separate_after_block2_round0": not overlap,
        "all_32_secret_bits_move_final_nonce": all_nonce_bits_move,
        "union_xor_masks": {
            group: {
                stage: [hex(v) for v in values]
                for stage, values in stages.items()
            }
            for group, stages in union.items()
        },
        "per_secret_bit": rows,
        "all_structural_checks_passed": (
            reconstruction_cases == RANDOM_PROJECTION_CASES
            and prestate_independent_cases == RANDOM_PROJECTION_CASES
            and final_t2_independent_cases == RANDOM_PROJECTION_CASES
            and x_late_boundary_ok and y_absent_from_S1
            and overlap and all_nonce_bits_move
        ),
    }


def evaluate_public_candidate(secret, z, r, s, Q, keep_matches=False):
    """Evaluate one complete candidate; no planted/truth input is accepted."""
    nonce = nonce_for(secret, z)
    k_raw = int.from_bytes(nonce, "big") % N
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    stats = {
        "divisions": 0,
        "division_identities": 0,
        "zero_private_residuals": 0,
        "projection_consistent": 0,
        "Q_matches": 0,
        "r_matches": 0,
        "accepted": 0,
    }
    matches = []
    for k_eff in (k_raw, (-k_raw) % N):
        if not k_eff:
            continue
        left = (const_c * k_eff + const_e) % (1 << WIDTH)
        quotient, d, derivation = BitwiseAffineDivisionConstraint(
            left=left, modulus=N,
            quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
        ).derive()
        stats["divisions"] += 1
        identity = const_c * k_eff + const_e == quotient * N + d
        stats["division_identities"] += identity
        stats["zero_private_residuals"] += derivation["final_private_residual_zero"]
        assert identity and derivation["final_private_residual_zero"]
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
        if keep_matches:
            matches.append({
                "candidate_secret_projection": hex(secret),
                "recovered_d": hex(d),
                "k_eff": hex(k_eff),
                "quotient": hex(quotient),
                "nonce": nonce.hex(),
                "Q_match": q_ok,
                "signature_r_match": r_ok,
            })
    return stats, matches


def merge_stats(total, new):
    for key in total:
        total[key] += new[key]


def bounded_public_residual_experiment(z, r, s, Q):
    """Exhaust only x in [0,63], y in [0,255]; this is not the full space."""
    started = time.perf_counter()
    total = {key: 0 for key in (
        "divisions", "division_identities", "zero_private_residuals",
        "projection_consistent", "Q_matches", "r_matches", "accepted",
    )}
    matches = []
    x_states = []
    fixed_S1_words = None
    fixed_words_constant = True
    for x_small in range(DIAGNOSTIC_X_SIZE):
        secret = (x_small << 232)
        traced = first_hmac_inner(secret, z)
        S1 = traced["chaining_outputs"][1]
        x_states.append((S1[0], S1[4]))
        fixed = tuple(S1[i] for i in (1, 2, 3, 5, 6, 7))
        if fixed_S1_words is None:
            fixed_S1_words = fixed
        else:
            fixed_words_constant &= fixed == fixed_S1_words
        for y in range(DIAGNOSTIC_Y_SIZE):
            candidate = secret | y
            stats, accepted = evaluate_public_candidate(candidate, z, r, s, Q, keep_matches=True)
            merge_stats(total, stats)
            matches.extend(accepted)
    leaves = DIAGNOSTIC_X_SIZE * DIAGNOSTIC_Y_SIZE
    depths = []
    for depth in range(DIAGNOSTIC_X_BITS + 8):
        depths.append({
            "prefix_depth": depth,
            "nodes": 1 << depth,
            "complete_nonce_defined": False,
            "public_Q_or_r_predicate_evaluable": False,
            "nodes_pruned_by_public_invariant": 0,
            "nodes_retained": 1 << depth,
        })
    return {
        "diagnostic_only": True,
        "full_32_bit_secret_space_searched": False,
        "x_high_bits_fixed_to_zero": 24 - DIAGNOSTIC_X_BITS,
        "x_enumerated_bits": DIAGNOSTIC_X_BITS,
        "y_enumerated_bits": 8,
        "x_side_candidates": DIAGNOSTIC_X_SIZE,
        "y_side_candidates": DIAGNOSTIC_Y_SIZE,
        "Cartesian_candidate_leaves": leaves,
        "unsearched_actual_candidate_space": 2 ** 32 - leaves,
        "x_side_distinct_64_bit_variable_states": len(set(x_states)),
        "x_side_full_S1_state_bits_carried": 256,
        "x_side_variable_S1_bits_carried": 64,
        "x_side_fixed_192_bits_constant": fixed_words_constant,
        "y_side_can_resume_without_x_state": False,
        "join_type_required": "Cartesian product of (S1(x), y), not an equality join",
        "candidate_pairs_after_state_join": leaves,
        "work_reduction_from_meet_in_the_middle": False,
        "prefix_tree": {
            "branch_order": "six low-x bits MSB-to-LSB, then eight y bits MSB-to-LSB",
            "internal_nodes": sum(row["nodes"] for row in depths),
            "sound_public_prefix_prunes": 0,
            "reason": "Q and r are defined only after a complete nonce and complete derived d exist",
            "depths": depths,
        },
        "complete_leaf_results": total,
        "accepted_diagnostic_matches": matches,
        "carry_residual_conclusion": (
            "Every affine division reaches zero residual after emitting 256 d bits, "
            "including divisions for candidates later rejected; this gives no wrong-prefix discriminator."
        ),
        "elapsed_seconds": time.perf_counter() - started,
    }


def main():
    started = time.perf_counter()
    projection = validate_projection()
    assert projection["all_projection_checks_passed"]
    assert projection["private_dependency_matches_expected_in_every_case"]
    assert projection["all_32_public_z_bytes_sensitive_in_every_case"]
    print(json.dumps({"stage": "projection", "matches": projection["random_full_to_canonical_matches"]}, indent=2), flush=True)

    layout = validate_tracer_and_layout()
    assert layout["all_reference_checks_passed"], layout
    dependency = dependency_and_final_round_probe()
    assert dependency["all_structural_checks_passed"], {
        key: value for key, value in dependency.items() if key != "per_secret_bit"
    }
    print(json.dumps({
        "stage": "compression_boundary",
        "S1_variable_bits": dependency["S1_x_dependent_state_bits_before_bit_diffusion"],
        "x_y_overlap_after_next_round": dependency["x_y_overlap_positions_after_block2_round0"],
    }, indent=2), flush=True)

    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=ROUNDS,
    )
    z, r, s = (as_int(public[0][key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    # Only z,r,s,Q cross into the public search.  meta.d and truth stay outside.
    bounded = bounded_public_residual_experiment(z, r, s, Q)
    print(json.dumps({
        "stage": "bounded_public_residual_experiment",
        "leaves": bounded["Cartesian_candidate_leaves"],
        "divisions": bounded["complete_leaf_results"]["divisions"],
        "accepted": bounded["complete_leaf_results"]["accepted"],
        "sound_public_prefix_prunes": bounded["prefix_tree"]["sound_public_prefix_prunes"],
        "elapsed_seconds": bounded["elapsed_seconds"],
    }, indent=2), flush=True)

    # Truth/planted-d scoring starts only after the public experiment is over.
    planted = as_int(meta["d"])
    planted_secret = canonical_d(planted)
    planted_stats, planted_matches = evaluate_public_candidate(
        planted_secret, z, r, s, Q, keep_matches=True,
    )
    planted_public_gate_ok = (
        planted_stats["accepted"] >= 1
        and any(int(row["recovered_d"], 16) == planted for row in planted_matches)
    )
    recovered_diagnostic_d = None
    diagnostic_matches = bounded["accepted_diagnostic_matches"]
    if len(diagnostic_matches) == 1:
        recovered_diagnostic_d = diagnostic_matches[0]["recovered_d"]
    planted_scoring = {
        "planted_candidate_public_gates_pass": planted_public_gate_ok,
        "planted_candidate_divisions": planted_stats["divisions"],
        "planted_inside_bounded_diagnostic_domain": split_secret(planted)[0] < DIAGNOSTIC_X_SIZE,
        "planted_matches_unique_diagnostic_recovery": (
            recovered_diagnostic_d is not None and int(recovered_diagnostic_d, 16) == planted
        ),
        "full_round9_planted_key_recovered": False,
    }

    output = {
        "status": "BOUNDARY_MEASURED_NO_FULL_ROUND9_RECOVERY",
        "method": "exact_round9_compression_trace+word_dependency_probe+bounded_forward_bit_residual_leaves",
        "rounds": ROUNDS,
        "recovered_d": None,
        "full_round9_recovery": False,
        "planted_witness_supplied_to_public_search": False,
        "projection": projection,
        "layout_and_reference_validation": layout,
        "word_dependency": dependency,
        "bounded_public_residual_experiment": bounded,
        "planted_scoring_after_search": planted_scoring,
        "structural_conclusion": {
            "late_x_addition_gives_64_variable_S1_bits": True,
            "full_256_bit_chaining_state_reconstructable_from_64_variable_bits_plus_public_constants": True,
            "x_y_independent_meet_in_the_middle_join_found": False,
            "sound_internal_prefix_pruning_found": False,
            "bounded_experiment_reduces_actual_round9_work": False,
            "finite_measurements_prove_cryptographic_lower_bound": False,
        },
        "scope": {
            "reduced_round_9_only": True,
            "full_64_round_claim": False,
            "Q_only_ECDLP_claim": False,
            "general_polynomial_time_or_P_equals_NP_claim": False,
        },
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "round9_word_residual_probe.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": output["status"],
        "full_round9_recovery": output["full_round9_recovery"],
        "S1_variable_bits": 64,
        "x_y_overlap_positions": dependency["x_y_overlap_positions_after_block2_round0"],
        "bounded_leaves": bounded["Cartesian_candidate_leaves"],
        "bounded_accepted": bounded["complete_leaf_results"]["accepted"],
        "sound_public_prefix_prunes": bounded["prefix_tree"]["sound_public_prefix_prunes"],
        "planted_candidate_public_gates_pass": planted_public_gate_ok,
        "elapsed_seconds": output["elapsed_seconds"],
    }, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert planted_public_gate_ok


if __name__ == "__main__":
    main()
