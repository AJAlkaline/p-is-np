#!/usr/bin/env python3
"""Full 64-round RFC6979 ECDSA public-Q candidate sweep.

Unlike round 9, the full-round canonical private projection is the identity:
all 256 bits of d are input.  This CLI therefore enumerates d over an explicit
range of valid secp256k1 private keys.  The default is every key in [1,N-1],
which is computationally infeasible and is provided for completeness and range
partitioning, not as a claim of practical full-round recovery.

For each candidate d, the full RFC6979 nonce is computed and both effective
nonce signs are screened by the exact ECDSA scalar equation.  Only a screening
match invokes Sword's forward bit-recursive affine division, nonce recomputation,
and the independent Q/r elliptic-curve gates.  No planted/truth input is used.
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
for path in (str(ROOT / "lab"), str(HERE)):
    if path not in sys.path:
        sys.path.insert(0, path)

from bitwise_affine_sword import BitwiseAffineDivisionConstraint
from recover_round9_from_q import (
    D_LITS, Q_LITS, WIDTH,
    parse_cli_int, parse_public_key, read_signatures,
)
from rfc6979lab.crypto import G, N, compressed, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py

ROUNDS = 64
FULL_MASK = (1 << 256) - 1
FULL_D_START = 1
FULL_D_STOP = N  # exclusive: valid private keys are 1..N-1


def nonce_for_projection(secret_projection, z):
    return nonce_bytes_py(
        secret_projection, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS,
    )


def recover_signature(row, Q, *, x_start, x_stop, y_start, y_stop,
                      max_candidates=None, progress_every=0):
    """Sweep a public candidate rectangle and stop at the first accepted d."""
    started = time.perf_counter()
    z, r, s = row["z"], row["r"], row["s"]
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    z_bytes = z.to_bytes(32, "big")
    range_candidates = (x_stop - x_start) * (y_stop - y_start)
    stats = {
        "candidates_tried": 0,
        "affine_divisions": 0,
        "division_identities_verified": 0,
        "zero_private_residuals": 0,
        "projection_consistent": 0,
        "nonce_recomputation_matches": 0,
        "Q_matches": 0,
        "signature_r_matches": 0,
    }
    match = None
    limit_reached = False
    last_x = None
    last_y = None

    for x in range(x_start, x_stop):
        for y in range(y_start, y_stop):
            if max_candidates is not None and stats["candidates_tried"] >= max_candidates:
                limit_reached = True
                break
            secret_projection = (x << 232) | y
            nonce = nonce_for_projection(secret_projection, z)
            k_raw = int.from_bytes(nonce, "big") % N
            stats["candidates_tried"] += 1
            last_x, last_y = x, y
            for k_eff in (k_raw, (-k_raw) % N):
                if not k_eff:
                    continue
                left = (const_c * k_eff + const_e) % (1 << WIDTH)
                quotient, d, derivation = BitwiseAffineDivisionConstraint(
                    left=left, modulus=N,
                    quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
                ).derive()
                stats["affine_divisions"] += 1
                identity_ok = const_c * k_eff + const_e == quotient * N + d
                stats["division_identities_verified"] += identity_ok
                stats["zero_private_residuals"] += derivation["final_private_residual_zero"]
                if not identity_ok or not derivation["final_private_residual_zero"]:
                    raise AssertionError("forward residual arithmetic failed")
                if (d) != secret_projection:
                    continue
                stats["projection_consistent"] += 1
                # This public self-consistency check ensures the derived d itself
                # regenerates the candidate nonce, not merely its projection.
                nonce_ok = nonce_for_projection(d, z) == nonce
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
                signature_ok = (s * k_eff - z - r * d) % N == 0
                if not r_ok or not signature_ok:
                    continue
                match = {
                    "d": hex(d),
                    "d_hex_256": f"{d:064x}",
                    "candidate_projection": hex(secret_projection),
                    "x": hex(x),
                    "y": hex(y),
                    "k_eff": hex(k_eff),
                    "quotient": hex(quotient),
                    "nonce": nonce.hex(),
                    "arithmetic_identity_match": True,
                    "canonical_projection_match": True,
                    "nonce_recomputation_match": True,
                    "Q_match": True,
                    "signature_r_match": True,
                    "signature_equation_match": True,
                    "private_derivation": {
                        key: value for key, value in derivation.items()
                        if key not in {"division_steps", "remainder_steps"}
                    },
                }
                break
            if match is not None:
                break
            if progress_every and stats["candidates_tried"] % progress_every == 0:
                elapsed = time.perf_counter() - started
                rate = stats["candidates_tried"] / max(elapsed, 1e-12)
                print(
                    f"row={row['row_index']} tried={stats['candidates_tried']} "
                    f"next_x={x} rate={rate:.2f}/s",
                    file=sys.stderr, flush=True,
                )
        if match is not None or limit_reached:
            break

    completed_range = (
        match is None and not limit_reached
        and stats["candidates_tried"] == range_candidates
    )
    full_space = (
        x_start == 0 and x_stop == FULL_X_STOP
        and y_start == 0 and y_stop == FULL_Y_STOP
    )
    if match is not None:
        status = "RECOVERED_AND_VERIFIED"
    elif limit_reached:
        status = "CANDIDATE_LIMIT_REACHED"
    elif completed_range and full_space:
        status = "NOT_FOUND_FULL_SPACE"
    elif completed_range:
        status = "NOT_FOUND_IN_RANGE"
    else:
        status = "SWEEP_INCOMPLETE"
    return {
        "status": status,
        "row_index": row["row_index"],
        "source_line": row["source_line"],
        "z": hex(z), "r": hex(r), "s": hex(s),
        "Q_compressed": compressed(Q).hex(),
        "d": match["d"] if match else None,
        "match": match,
        "range": {
            "x_start": hex(x_start), "x_stop_exclusive": hex(x_stop),
            "y_start": hex(y_start), "y_stop_exclusive": hex(y_stop),
            "range_candidates": range_candidates,
            "max_candidates": max_candidates,
            "completed_range": completed_range,
            "full_32_bit_space_selected": full_space,
            "full_32_bit_space_exhausted": completed_range and full_space,
            "last_candidate_x": None if last_x is None else hex(last_x),
            "last_candidate_y": None if last_y is None else hex(last_y),
        },
        "stats": stats,
        "search_stopped_at_first_match": match is not None,
        "elapsed_seconds": time.perf_counter() - started,
    }


def build_parser():
    parser = argparse.ArgumentParser(
        description="Full 64-round RFC6979 ECDSA public-Q candidate sweep",
        epilog=(
            "WARNING: the default range contains N-1 approximately 2^256 keys. "
            "Use --d-start/--d-stop for a deliberate narrow test or partition. "
            "Stop is exclusive. Example: python -B recover_round64_from_q.py "
            "--Q 02... --signatures sigs.jsonl --d-start 1 --d-stop 0x100 "
            "--output result.json"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--Q", "--q", dest="public_key", required=True,
                        help="public key: compressed/uncompressed SEC1, raw X||Y, or Qx,Qy")
    parser.add_argument("--signatures", required=True,
                        help="JSONL file with object rows containing z,r,s")
    parser.add_argument("--row", type=int, default=0,
                        help="zero-based parsed JSONL row to process (default: 0)")
    parser.add_argument("--all", action="store_true",
                        help="process every parsed JSONL row instead of --row")
    parser.add_argument("--d-start", type=parse_cli_int, default=FULL_D_START,
                        help="256-bit candidate d range start, inclusive (default: 1)")
    parser.add_argument("--d-stop", type=parse_cli_int, default=FULL_D_STOP,
                        help="candidate d range stop, exclusive (default: N)")
    parser.add_argument("--max-candidates", type=int, default=None,
                        help="optional diagnostic cap; a capped miss is incomplete")
    parser.add_argument("--progress-every", type=int, default=0,
                        help="write progress to stderr every N candidates (default: off)")
    parser.add_argument("--output", default=None,
                        help="write the complete JSON result to this path")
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
    if not (FULL_X_START <= args.d_start < args.d_stop <= FULL_X_STOP):
        parser.error("require 1 <= d-start < d-stop <= N")
    if args.max_candidates is not None and args.max_candidates <= 0:
        parser.error("--max-candidates must be positive")
    if args.progress_every < 0:
        parser.error("--progress-every cannot be negative")



    started = time.perf_counter()
    results = [
        recover_signature(
            row, Q, d_start=args.d_start, d_stop=args.d_stop
            max_candidates=args.max_candidates,
            progress_every=args.progress_every,
        )
        for row in selected
    ]
    recovered = sum(row["status"] == "RECOVERED_AND_VERIFIED" for row in results)
    output = {
        "status": "RECOVERED_AND_VERIFIED" if recovered == len(results) else (
            "PARTIALLY_RECOVERED" if recovered else results[0]["status"]
        ),
        "model": {
            "curve": "secp256k1", "core": "rfc6979", "rounds": ROUNDS,
            "canonical_private_mask": hex(FULL_MASK),
            "secret_projection": "d (identity; all 256 bits)",
            "valid_private_key_candidates": N - 1,
            "construction": "ECDSA_scalar_screen+finalist_forward_recursive_binary_division",
            "public_acceptance_gates": [
                "ECDSA_signature_equation", "derived_d_equals_candidate",
                "derived_d_nonce_recomputation", "d_times_G_equals_Q",
                "k_eff_times_G_x_mod_N_equals_r",
            ],
        },
        "input": {
            "signatures_path": str(Path(args.signatures).resolve()),
            "jsonl_sha256": input_sha256,
            "jsonl_rows": len(rows),
            "rows_processed": len(selected),
            "planted_or_truth_input_used": False,
        },
        "recovered_rows": recovered,
        "results": results,
        "elapsed_seconds": time.perf_counter() - started,
    }
    rendered = json.dumps(output, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if recovered == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
