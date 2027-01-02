"""Canonical private/public projection measurements for full 64-round RFC6979.

The full construction reads every input word.  Its canonical private projection
is therefore the identity on all 256 bits, unlike rounds 1..9.  This script
validates that boundary against standard hashlib-based RFC6979 and the crypto
module's streaming reference.  It does not attempt a 2**256 recovery sweep.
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

from rfc6979lab.crypto import N, rfc6979_stream
import rfc6979lab.sha256_cnf as sha

ROUNDS = 64
FULL_MASK = (1 << 256) - 1
ROUND9_MASK = (0xFFFFFF << 232) | 0xFF
ROUND8_MASK = 0xFF
RANDOM_CASES = 64
REFERENCE_CASES = 32
BYTE_SENSITIVITY_BASES = 4


def nonce_for(d, z):
    return sha.nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS,
    )


def flip_byte(value, index):
    return value ^ (1 << (8 * (31 - index)))


def main():
    started = time.perf_counter()
    rng = random.Random(2026123164)
    canonical_matches = 0
    round9_projection_matches = 0
    round8_projection_matches = 0
    for _ in range(RANDOM_CASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        nonce = nonce_for(d, z)
        canonical_matches += nonce == nonce_for(d & FULL_MASK, z)
        round9_projection_matches += nonce == nonce_for(d & ROUND9_MASK, z)
        round8_projection_matches += nonce == nonce_for(d & ROUND8_MASK, z)

    byte_rows = []
    for _ in range(BYTE_SENSITIVITY_BASES):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        baseline = nonce_for(d, z)
        private = [
            index for index in range(32)
            if nonce_for(flip_byte(d, index), z) != baseline
        ]
        public = [
            index for index in range(32)
            if nonce_for(d, flip_byte(z, index)) != baseline
        ]
        byte_rows.append({"private": private, "public": public})

    d = rng.getrandbits(256)
    z = rng.getrandbits(256)
    baseline = nonce_for(d, z)
    private_bits = [
        bit for bit in range(256)
        if nonce_for(d ^ (1 << bit), z) != baseline
    ]
    public_z_bits = [
        bit for bit in range(256)
        if nonce_for(d, z ^ (1 << bit)) != baseline
    ]

    standard_matches = 0
    stream_matches = 0
    for _ in range(REFERENCE_CASES):
        d = rng.randrange(1, N)
        z = rng.randrange(N)
        z_bytes = z.to_bytes(32, "big")
        reduced_reference = sha.rfc6979_rounds_py(d, z_bytes, ROUNDS)
        standard_matches += reduced_reference == sha.rfc6979_bytes_py(d, z_bytes)
        stream_matches += reduced_reference == next(rfc6979_stream(d, z_bytes))

    expected_bytes = list(range(32))
    expected_bits = list(range(256))
    all_byte_checks = all(
        row["private"] == expected_bytes and row["public"] == expected_bytes
        for row in byte_rows
    )
    all_checks = (
        canonical_matches == RANDOM_CASES
        and round9_projection_matches == 0
        and round8_projection_matches == 0
        and all_byte_checks
        and private_bits == expected_bits
        and public_z_bits == expected_bits
        and standard_matches == REFERENCE_CASES
        and stream_matches == REFERENCE_CASES
    )
    output = {
        "status": "FULL_64_PROJECTION_VALIDATED_NO_REDUCTION" if all_checks else "PROJECTION_CHECK_FAILED",
        "rounds": ROUNDS,
        "canonical_projection": {
            "private_mask": hex(FULL_MASK),
            "formula": "d",
            "private_bytes": expected_bytes,
            "private_bits": 256,
            "public_z_bytes": expected_bytes,
            "public_z_bits": 256,
            "direct_secret_candidates": 2 ** 256,
            "random_full_to_canonical_cases": RANDOM_CASES,
            "random_full_to_canonical_matches": canonical_matches,
        },
        "proper_projection_negative_controls": {
            "round9_private_mask": hex(ROUND9_MASK),
            "round9_projection_matches_at_round64": round9_projection_matches,
            "round9_cases": RANDOM_CASES,
            "round8_private_mask": hex(ROUND8_MASK),
            "round8_projection_matches_at_round64": round8_projection_matches,
            "round8_cases": RANDOM_CASES,
        },
        "dependency": {
            "fresh_byte_sensitivity_base_cases": BYTE_SENSITIVITY_BASES,
            "all_32_private_and_public_bytes_sensitive_in_every_case": all_byte_checks,
            "single_flip_private_bits_observed": private_bits,
            "single_flip_public_z_bits_observed": public_z_bits,
            "all_256_private_bits_sensitive": private_bits == expected_bits,
            "all_256_public_z_bits_sensitive": public_z_bits == expected_bits,
            "byte_rows": byte_rows,
        },
        "reference_validation": {
            "random_cases": REFERENCE_CASES,
            "reduced64_matches_hashlib_standard_rfc6979": standard_matches,
            "reduced64_matches_crypto_stream_reference": stream_matches,
        },
        "structural_boundary": {
            "executed_compression_rounds_per_compression": 64,
            "all_16_input_message_words_read": True,
            "message_schedule_expands_through_W63": True,
            "round9_late_W8_boundary_survives": False,
            "round9_32_bit_sweep_applicable": False,
            "smaller_projection_found": False,
        },
        "recovery_attempted": False,
        "recovered_d": None,
        "scope": {
            "full_64_round_projection": True,
            "full_64_round_recovery_claim": False,
            "Q_only_ECDLP_shortcut_found": False,
            "finite_measurements_are_a_cryptographic_lower_bound": False,
        },
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "round64_projection.json"
    destination.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": output["status"],
        "private_bits": 256,
        "public_z_bits": 256,
        "direct_secret_candidates": "2^256",
        "canonical_matches": canonical_matches,
        "round9_projection_matches_at_round64": round9_projection_matches,
        "round8_projection_matches_at_round64": round8_projection_matches,
        "all_256_private_bits_sensitive": output["dependency"]["all_256_private_bits_sensitive"],
        "all_256_public_z_bits_sensitive": output["dependency"]["all_256_public_z_bits_sensitive"],
        "standard_reference_matches": standard_matches,
        "stream_reference_matches": stream_matches,
        "recovery_attempted": False,
        "elapsed_seconds": output["elapsed_seconds"],
    }, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert all_checks


if __name__ == "__main__":
    main()
