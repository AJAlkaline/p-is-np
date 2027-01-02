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


def nonce_for_d(d, z):
    return nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS,
    )


def recover_signature(row, Q, *, d_start, d_stop, max_candidates=None,
                      progress_every=0):
    started = time.perf_counter()
    z, r, s = row["z"], row["r"], row["s"]
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    range_candidates = d_stop - d_start
    stats = {
        "candidates_tried": 0,
        "nonce_scalars_evaluated": 0,
        "arithmetic_screen_matches": 0,
        "affine_divisions": 0,
        "division_identities_verified": 0,
        "zero_private_residuals": 0,
        "derived_d_equals_candidate": 0,
        "nonce_recomputation_matches": 0,
        "Q_matches": 0,
        "signature_r_matches": 0,
    }
    match = None
    limit_reached = False
    last_d = None

    for d_candidate in range(d_start, d_stop):
        if max_candidates is not None and stats["candidates_tried"] >= max_candidates:
            limit_reached = True
            break
        nonce = nonce_for_d(d_candidate, z)
        k_raw = int.from_bytes(nonce, "big") % N
        stats["candidates_tried"] += 1
        last_d = d_candidate
        for k_eff in (k_raw, (-k_raw) % N):
            if not k_eff:
                continue
            stats["nonce_scalars_evaluated"] += 1
            # This is equivalent to asking whether affine division would return
            # d_candidate, but avoids constructing 515+256 residual steps for
            # virtually every wrong full-round candidate.
            signature_ok = (s * k_eff - z - r * d_candidate) % N == 0
            if not signature_ok:
                continue
            stats["arithmetic_screen_matches"] += 1
            left = (const_c * k_eff + const_e) % (1 << WIDTH)
            quotient, d_derived, derivation = BitwiseAffineDivisionConstraint(
                left=left, modulus=N,
                quotient_lits_msb=Q_LITS, remainder_lits_msb=D_LITS,
            ).derive()
            stats["affine_divisions"] += 1
            identity_ok = const_c * k_eff + const_e == quotient * N + d_derived
            stats["division_identities_verified"] += identity_ok
            stats["zero_private_residuals"] += derivation["final_private_residual_zero"]
            if not identity_ok or not derivation["final_private_residual_zero"]:
                raise AssertionError("forward residual arithmetic failed")
            candidate_ok = d_derived == d_candidate
            stats["derived_d_equals_candidate"] += candidate_ok
            if not candidate_ok:
                continue
            nonce_ok = nonce_for_d(d_derived, z) == nonce
            stats["nonce_recomputation_matches"] += nonce_ok
            if not nonce_ok:
                continue
            q_ok = ec_mul(d_derived, G) == Q
            stats["Q_matches"] += q_ok
            if not q_ok:
                continue
            point = ec_mul(k_eff, G)
            r_ok = point is not None and point[0] % N == r
            stats["signature_r_matches"] += r_ok
            if not r_ok:
                continue
            match = {
                "d": hex(d_derived),
                "d_hex_256": f"{d_derived:064x}",
                "candidate_d": hex(d_candidate),
                "candidate_projection": hex(d_candidate),
                "k_eff": hex(k_eff),
                "quotient": hex(quotient),
                "nonce": nonce.hex(),
                "arithmetic_identity_match": True,
                "identity_projection_match": True,
                "derived_d_equals_candidate": True,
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
                f"next_d={d_candidate + 1:#x} rate={rate:.2f}/s",
                file=sys.stderr, flush=True,
            )

    completed_range = (
        match is None and not limit_reached
        and stats["candidates_tried"] == range_candidates
    )
    full_range = d_start == FULL_D_START and d_stop == FULL_D_STOP
    if match is not None:
        status = "RECOVERED_AND_VERIFIED"
    elif limit_reached:
        status = "CANDIDATE_LIMIT_REACHED"
    elif completed_range and full_range:
        status = "NOT_FOUND_FULL_VALID_KEY_SPACE"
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
            "d_start": hex(d_start), "d_stop_exclusive": hex(d_stop),
            "range_candidates": range_candidates,
            "max_candidates": max_candidates,
            "completed_range": completed_range,
            "full_valid_private_key_range_selected": full_range,
            "full_valid_private_key_range_exhausted": completed_range and full_range,
            "last_candidate_d": None if last_d is None else hex(last_d),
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
    if not (FULL_D_START <= args.d_start < args.d_stop <= FULL_D_STOP):
        parser.error("require 1 <= d-start < d-stop <= N")
    if args.max_candidates is not None and args.max_candidates <= 0:
        parser.error("--max-candidates must be positive")
    if args.progress_every < 0:
        parser.error("--progress-every cannot be negative")

    started = time.perf_counter()
    results = [
        recover_signature(
            row, Q, d_start=args.d_start, d_stop=args.d_stop,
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
