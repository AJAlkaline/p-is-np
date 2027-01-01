#!/usr/bin/env python3
"""Canonical-prefix bitwise d recovery with exact Sword residual verification.

The canonical nonce-dependent bits are climbed MSB-to-LSB as an exact prefix
tree.  A nonce and the affine ECDSA residual exist only at complete leaves, so
this implementation does not claim Q-based or residual pruning at internal
prefix nodes.  At each leaf, forward bit-recursive division emits all 256 d
bits once, the growing mask/prefix and zero-residual invariant are checked,
and the independent Q/r gates decide acceptance.  The selected candidate can
then be verified by the hybrid Sword engine or the general reverse solver.

This is an exact progressive search, not a claim of polynomial-time pruning.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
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
    str(ROOT / "lab"), str(HERE),
):
    if path not in sys.path:
        sys.path.insert(0, path)

from bitwise_affine_sword import (
    BitwiseAffineDivisionConstraint, ForwardBitwiseReverseSwordOfOrigin,
)
from recover_round9_from_q import parse_cli_int, parse_public_key, read_signatures
from reverse_sword import ReverseSwordOfOrigin
from two_round_bitwise_recovery import build_folded_instance
from rfc6979lab.crypto import G, N, compressed, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py

WIDTH = 515
Q_LITS = tuple(range(2, 259))
D_LITS = tuple(range(300, 556))
FULL_D_MASK = (1 << 256) - 1


def canonical_layout(rounds):
    """Exact RFC6979 seed-word read boundary for the reduced compression."""
    if rounds == 0:
        private_bytes = []
        z_bytes = 0
    elif rounds <= 8:
        private_bytes = [31]
        z_bytes = 4 * rounds - 1
    elif rounds < 16:
        private_bytes = list(range(4 * rounds - 33)) + [31]
        z_bytes = 32
    else:
        private_bytes = list(range(32))
        z_bytes = 32
    bit_positions = [
        255 - (8 * byte + bit)
        for byte in private_bytes for bit in range(8)
    ]
    mask = sum(1 << position for position in bit_positions)
    z_mask = ((1 << (8 * z_bytes)) - 1) << (256 - 8 * z_bytes) if z_bytes else 0
    return {
        "private_bytes": private_bytes,
        "bit_positions_msb_order": bit_positions,
        "bits": len(bit_positions),
        "mask": mask,
        "z_bytes": z_bytes,
        "z_mask": z_mask,
    }


def embed_projection(ordinal, layout):
    """Embed an ordinal into a full 256-bit projection using canonical bit order."""
    bits = layout["bits"]
    projection = 0
    for depth, position in enumerate(layout["bit_positions_msb_order"]):
        bit = (ordinal >> (bits - 1 - depth)) & 1
        projection |= bit << position
    return projection


def nonce_for(projection, z, layout, rounds, canonical=True):
    """Compute nonce from a full 256-bit projection."""
    nonce_z = z & layout["z_mask"] if canonical else z
    return nonce_bytes_py(
        projection, nonce_z.to_bytes(32, "big"), core="rfc6979", rounds=rounds,
    )


def validate_bit_prefixes(d, secret_projection, derivation, layout, keep_trace=False):
    """Visit every derived d bit once and verify its exact prefix residual."""
    canonical_positions = set(layout["bit_positions_msb_order"])
    prefix = 0
    prefix_mask = 0
    trace = []
    checked = 0
    canonical_checked = 0
    for index, step in enumerate(derivation["remainder_steps"]):
        bit_index = 255 - index
        bit = int(step["bit"])
        prefix = (prefix << 1) | bit
        prefix_mask = (prefix_mask << 1) | 1
        remaining = 255 - index
        expected_residual = d - (prefix << remaining)
        residual_after = int(step["residual_after"], 16)
        checked += 1
        if residual_after != expected_residual or bit_index != step["d_bit_index"]:
            return False, checked, canonical_checked, trace
        is_canonical = bit_index in canonical_positions
        if is_canonical:
            canonical_checked += 1
            expected_bit = (secret_projection >> bit_index) & 1
            if bit != expected_bit:
                return False, checked, canonical_checked, trace
        if keep_trace:
            trace.append({
                "depth": index + 1,
                "d_bit_index": bit_index,
                "bit": bit,
                "prefix_mask": hex(prefix_mask),
                "prefix_value": hex(prefix),
                "residual_after": step["residual_after"],
                "canonical_bit_checked": is_canonical,
                "public_Q_prefix_certificate": False,
            })
    ok = (
        checked == 256 and prefix_mask == FULL_D_MASK and prefix == d
        and int(derivation["remainder_steps"][-1]["residual_after"], 16) == 0
        and canonical_checked == layout["bits"]
    )
    return ok, checked, canonical_checked, trace


def verify_selected_with_sword(row, Q, k_eff, engine, time_limit):
    """Verify a recovered d through the Sword's forward bit-recursive construction."""
    fake_meta = {"Qx": Q[0], "Qy": Q[1]}
    instance = build_folded_instance(fake_meta, [row], k_eff)
    arithmetic = BitwiseAffineDivisionConstraint(
        left=instance["left_value"], modulus=N,
        quotient_lits_msb=tuple(reversed(instance["quotient_lits"])),
        remainder_lits_msb=tuple(instance["d_lits"]),
    )
    common = dict(
        gates=instance["gates"], preprocess="index", global_xor=False,
        residual_anf=False, elimination_rup=True, branch_clause_limit=5000,
        max_branch_depth=64, time_limit=time_limit, local_check_budget=20000,
    )
    if engine == "hybrid":
        solver = ForwardBitwiseReverseSwordOfOrigin(
            instance["nvars"], instance["clauses"], arithmetic=arithmetic, **common,
        )
    else:
        solver = ReverseSwordOfOrigin(instance["nvars"], instance["clauses"], **common)
    started = time.perf_counter()
    result = solver.solve()
    output = {
        "engine": engine,
        "solver_status": result.status,
        "solver_method": result.method,
        "nvars": instance["nvars"], "clauses": len(instance["clauses"]),
        "reverse_steps": result.steps,
        "solve_seconds": time.perf_counter() - started,
    }
    if result.model is None:
        return output
    model_d = 0
    for lit in instance["d_lits"]:
        model_d = (model_d << 1) | int(bool(result.model[abs(lit)]))
    bad = sum(not any(
        result.model.get(abs(lit), False) == (lit > 0) for lit in clause
    ) for clause in instance["clauses"])
    output.update({
        "model_d": hex(model_d),
        "full_cnf_bad_clauses": bad,
        "model_verified": bad == 0,
    })
    return output


def recover_signature(row, Q, rounds, layout, *, max_leaves, progress_every,
                      engine, sword_time_limit, projection_start=0, projection_stop=None):
    """Climb the canonical projection tree and verify complete candidates.

    Internal nodes represent a canonical bit prefix only.  No nonce, affine
    left-hand side, or public Q/r predicate exists there, so the exact search
    cannot honestly report a residual contradiction until a leaf is reached.
    """
    started = time.perf_counter()
    z, r, s = row["z"], row["r"], row["s"]
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    total_ordinals = 1 << layout["bits"]
    stop_ordinal = total_ordinals if projection_stop is None else projection_stop
    range_leaves = stop_ordinal - projection_start

    stats = {
        "branch_nodes": 0,
        "total_branch_edges": 0,
        "leaves": 0,
        "sign_attempts": 0,
        "affine_divisions": 0,
        "derived_bits_checked": 0,
        "canonical_bits_checked": 0,
        "canonical_prefix_rejections": 0,
        "projection_consistent": 0,
        "nonce_recomputation_matches": 0,
        "Q_matches": 0,
        "signature_r_matches": 0,
        "sound_public_prefix_prunes": 0,
        "pruned_by_residual": 0,
        "partitioned_range_leaf_iteration": False,
    }
    match = None
    limit_reached = False
    last_ordinal = None

    def evaluate_leaf(ordinal):
        """Evaluate one complete canonical projection and both nonce signs."""
        nonlocal match, last_ordinal
        stats["leaves"] += 1
        last_ordinal = ordinal
        if progress_every and stats["leaves"] % progress_every == 0:
            elapsed = time.perf_counter() - started
            rate = stats["leaves"] / max(elapsed, 1e-12)
            print(
                f"row={row['row_index']} leaves={stats['leaves']} "
                f"ordinal={ordinal:#x} rate={rate:.2f}/s",
                file=sys.stderr, flush=True,
            )

        secret_projection = embed_projection(ordinal, layout)
        nonce = nonce_for(secret_projection, z, layout, rounds, canonical=True)
        k_raw = int.from_bytes(nonce, "big") % N
        for k_eff in (k_raw, (-k_raw) % N):
            if not k_eff:
                continue
            stats["sign_attempts"] += 1
            left = (const_c * k_eff + const_e) % (1 << WIDTH)
            quotient, d, derivation = BitwiseAffineDivisionConstraint(
                left=left, modulus=N, quotient_lits_msb=Q_LITS,
                remainder_lits_msb=D_LITS,
            ).derive()
            stats["affine_divisions"] += 1
            assert const_c * k_eff + const_e == quotient * N + d

            ok, checked, canonical_checked, _ = validate_bit_prefixes(
                d, secret_projection, derivation, layout,
            )
            stats["derived_bits_checked"] += checked
            stats["canonical_bits_checked"] += canonical_checked
            if not ok:
                stats["canonical_prefix_rejections"] += 1
                continue
            stats["projection_consistent"] += 1

            nonce_ok = nonce_for(d, z, layout, rounds, canonical=False) == nonce
            stats["nonce_recomputation_matches"] += nonce_ok
            if not nonce_ok:
                continue
            q_ok = ec_mul(d, G) == Q
            stats["Q_matches"] += q_ok
            if not q_ok:
                continue
            point = ec_mul(k_eff, G)
            r_ok = point is not None and point[0] % N == r
            stats["signature_r_matches"] += r_ok
            if not r_ok:
                continue
            signature_ok = (s * k_eff - z - r * d) % N == 0
            assert signature_ok

            ok, _, _, trace = validate_bit_prefixes(
                d, secret_projection, derivation, layout, keep_trace=True,
            )
            assert ok and len(trace) == 256
            sword = verify_selected_with_sword(row, Q, k_eff, engine, sword_time_limit)
            match = {
                "d": hex(d), "d_hex_256": f"{d:064x}",
                "candidate_ordinal": ordinal,
                "canonical_private_mask": hex(layout["mask"]),
                "canonical_private_prefix": hex(secret_projection),
                "final_derived_d_mask": hex(FULL_D_MASK),
                "final_derived_d_prefix": hex(d),
                "k_eff": hex(k_eff), "quotient": hex(quotient),
                "nonce": nonce.hex(),
                "arithmetic_identity_match": True,
                "nonce_recomputation_match": True,
                "Q_match": True, "signature_r_match": True,
                "signature_equation_match": True,
                "derived_bits_emitted_once": 256,
                "bit_prefix_trace": trace,
                "selected_candidate_sword": sword,
            }
            return True
        return False

    def leaf_limit_hit():
        return max_leaves is not None and stats["leaves"] >= max_leaves

    def visit_prefix(prefix_ordinal, depth):
        """Depth-first climb over canonical bits; no sound internal pruning."""
        nonlocal limit_reached
        if match is not None or limit_reached:
            return
        if depth == layout["bits"]:
            if leaf_limit_hit():
                limit_reached = True
                return
            evaluate_leaf(prefix_ordinal)
            return
        stats["branch_nodes"] += 1
        for bit in (0, 1):
            if match is not None or limit_reached:
                return
            if leaf_limit_hit():
                limit_reached = True
                return
            stats["total_branch_edges"] += 1
            visit_prefix((prefix_ordinal << 1) | bit, depth + 1)

    full_space = projection_start == 0 and stop_ordinal == total_ordinals
    if full_space:
        visit_prefix(0, 0)
    else:
        # A partition need not align to an internal prefix.  Iterate its exact
        # leaves rather than claiming that unvisited prefix nodes were climbed.
        stats["partitioned_range_leaf_iteration"] = True
        for ordinal in range(projection_start, stop_ordinal):
            if match is not None or limit_reached:
                break
            if leaf_limit_hit():
                limit_reached = True
                break
            evaluate_leaf(ordinal)

    completed_range = (
        match is None and not limit_reached and stats["leaves"] == range_leaves
    )
    if match is not None:
        status = "RECOVERED_AND_VERIFIED"
    elif limit_reached:
        status = "LEAF_LIMIT_REACHED"
    elif completed_range and full_space:
        status = "NOT_FOUND_FULL_CANONICAL_SPACE"
    elif completed_range:
        status = "NOT_FOUND_IN_RANGE"
    else:
        status = "SEARCH_INCOMPLETE"

    return {
        "status": status, "row_index": row["row_index"], "source_line": row["source_line"],
        "z": hex(z), "r": hex(r), "s": hex(s), "Q_compressed": compressed(Q).hex(),
        "d": match["d"] if match else None, "match": match,
        "range": {
            "projection_start": hex(projection_start),
            "projection_stop_exclusive": hex(stop_ordinal),
            "range_leaves": range_leaves, "max_leaves": max_leaves,
            "completed_range": completed_range,
            "full_canonical_space_selected": full_space,
            "full_canonical_space_exhausted": completed_range and full_space,
            "last_ordinal": None if last_ordinal is None else hex(last_ordinal),
        },
        "stats": stats,
        "prefix_semantics": {
            "canonical_prefix_order": "canonical private bits MSB-to-LSB",
            "arithmetic_d_prefix_order": "all 256 d bits MSB-to-LSB",
            "each_derived_bit_visited_once": True,
            "public_Q_certificate_available_at_internal_prefix": False,
            "sound_public_prefix_prunes": 0,
            "internal_prefix_residual_prunes": 0,
            "reason": "a nonce and affine residual exist only at a complete canonical leaf",
        },
        "construction": "canonical_prefix_DFS+forward_bit_residual_leaves+Sword_candidate_verification",
        "elapsed_seconds": time.perf_counter() - started,
    }


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Canonical-prefix bitwise d recovery with exact Sword residual verification\n"
            "\n"
            "Climb the canonical projection prefix MSB→LSB.  At a complete leaf, derive\n"
            "all 256 d bits through the forward bit-recursive residual, verify the zero\n"
            "residual, then apply independent nonce/Q/r gates and Sword CNF verification.\n"
            "No public Q or residual pruning is claimed at internal prefix nodes."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--Q", "--q", dest="public_key", required=True)
    parser.add_argument("--signatures", required=True)
    parser.add_argument("--rounds", type=int, required=True, choices=range(0, 65))
    parser.add_argument("--row", type=int, default=0)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--projection-start", type=parse_cli_int, default=0)
    parser.add_argument("--projection-stop", type=parse_cli_int, default=None)
    parser.add_argument("--max-leaves", type=int, default=None)
    parser.add_argument("--progress-every", type=int, default=0)
    parser.add_argument("--engine", choices=("hybrid", "reverse"), default="hybrid")
    parser.add_argument("--sword-time-limit", type=float, default=30.0)
    parser.add_argument("--output", default=None)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    Q = parse_public_key(args.public_key)
    rows, input_sha256 = read_signatures(args.signatures)
    if args.all and args.row != 0:
        parser.error("--all cannot be combined with a nondefault --row")
    selected = rows if args.all else None
    if selected is None:
        if not 0 <= args.row < len(rows):
            parser.error(f"--row must be in [0,{len(rows) - 1}]")
        selected = [rows[args.row]]
    layout = canonical_layout(args.rounds)
    total = 1 << layout["bits"]
    stop = total if args.projection_stop is None else args.projection_stop
    if not (0 <= args.projection_start < stop <= total):
        parser.error("require 0 <= projection-start < projection-stop <= 2^canonical_bits")
    if args.max_leaves is not None and args.max_leaves <= 0:
        parser.error("--max-leaves must be positive")
    if args.progress_every < 0:
        parser.error("--progress-every cannot be negative")
    if args.sword_time_limit <= 0:
        parser.error("--sword-time-limit must be positive")

    started = time.perf_counter()
    results = [
        recover_signature(
            row, Q, args.rounds, layout,
            projection_start=args.projection_start, projection_stop=stop,
            max_leaves=args.max_leaves, progress_every=args.progress_every,
            engine=args.engine, sword_time_limit=args.sword_time_limit,
        )
        for row in selected
    ]
    recovered = sum(row["status"] == "RECOVERED_AND_VERIFIED" for row in results)
    output = {
        "status": "RECOVERED_AND_VERIFIED" if recovered == len(results) else (
            "PARTIALLY_RECOVERED" if recovered else results[0]["status"]
        ),
        "method": "canonical_prefix_DFS+forward_bit_residual_leaves+Sword_candidate_verification",
        "model": {
            "curve": "secp256k1", "core": "rfc6979", "rounds": args.rounds,
            "canonical_private_mask": hex(layout["mask"]),
            "canonical_private_bytes": layout["private_bytes"],
            "canonical_secret_bits": layout["bits"],
            "canonical_candidates": total,
            "canonical_public_z_bytes": layout["z_bytes"],
            "construction": "canonical_prefix_DFS+forward_bit_residual_leaves+Sword_candidate_verification",
            "engine": args.engine,
            "Q_role": "independent final public-key gate, not a prefix CNF constraint",
        },
        "input": {
            "signatures_path": str(Path(args.signatures).resolve()),
            "jsonl_sha256": input_sha256, "jsonl_rows": len(rows),
            "rows_processed": len(selected), "planted_or_truth_input_used": False,
        },
        "recovered_rows": recovered, "results": results,
        "elapsed_seconds": time.perf_counter() - started,
    }
    rendered = json.dumps(output, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if recovered == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
