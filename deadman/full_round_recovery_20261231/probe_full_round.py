"""Probe full-round dependency and test the former 8-bit recovery family."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import random
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "lab"),
    str(ROOT / "word_level_recovery_20261231"),
):
    sys.path.insert(0, str(path))

from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py
from word_sword import AffineDivisionConstraint


ROUNDS = 64
WIDTH = 515
QUOTIENT_LITS_MSB = tuple(range(2, 259))
REMAINDER_LITS_MSB = tuple(range(300, 556))


def nonce_for(d: int, z: int) -> bytes:
    return nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=ROUNDS,
    )


def derive_affine(k_eff: int, z: int, r: int, s: int):
    r_inv = pow(r, -1, N)
    const_c = s * r_inv % N
    const_e = -z * r_inv % N
    left = (const_c * k_eff + const_e) % (1 << WIDTH)
    constraint = AffineDivisionConstraint(
        left=left, modulus=N,
        quotient_lits_msb=QUOTIENT_LITS_MSB,
        remainder_lits_msb=REMAINDER_LITS_MSB,
        limb_bits=32,
    )
    quotient, d, report = constraint.derive()
    assert const_c * k_eff + const_e == quotient * N + d
    return quotient, d, report


def dependency_tests():
    rng = random.Random(20261264)
    d_base = rng.getrandbits(256)
    z_base = rng.getrandbits(256)
    baseline = nonce_for(d_base, z_base)
    private_active = []
    message_active = []
    for byte_index in range(32):
        changed = d_base ^ (1 << (8 * (31 - byte_index)))
        if nonce_for(changed, z_base) != baseline:
            private_active.append(byte_index)
    for byte_index in range(32):
        changed = z_base ^ (1 << (8 * (31 - byte_index)))
        if nonce_for(d_base, changed) != baseline:
            message_active.append(byte_index)

    projection_cases = 64
    projection_matches = 0
    for _ in range(projection_cases):
        d = rng.getrandbits(256)
        z = rng.getrandbits(256)
        projection_matches += nonce_for(d, z) == nonce_for(d & 0xFF, z)
    return {
        "private_byte_flips_changing_nonce": private_active,
        "message_byte_flips_changing_nonce": message_active,
        "all_32_private_bytes_observed_active": len(private_active) == 32,
        "all_32_message_bytes_observed_active": len(message_active) == 32,
        "random_low_byte_projection_cases": projection_cases,
        "random_low_byte_projection_matches": projection_matches,
        "structural_private_input_bits": 256,
        "former_reduced_family_private_bits_enumerated": 8,
        "direct_full_secret_input_space": "2^256",
        "note": "Dependency and flip tests do not prove a cryptographic lower bound; they delimit this particular enumeration shortcut.",
    }


def test_former_recovery_family(meta, public):
    row = public[0]
    z, r, s = (as_int(row[key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    matches = []
    divisions = 0
    for low in range(256):
        # This is the former reduced candidate family: all other private bytes
        # are fixed to zero. At full rounds it is not a canonical projection.
        nonce = nonce_for(low, z)
        k_raw = int.from_bytes(nonce, "big") % N
        for k_eff in (k_raw, (-k_raw) % N):
            if k_eff == 0:
                continue
            quotient, d, derivation = derive_affine(k_eff, z, r, s)
            divisions += 1
            if ec_mul(d, G) != Q:
                continue
            point = ec_mul(k_eff, G)
            if point is not None and point[0] % N == r:
                matches.append({
                    "candidate_secret_byte": low,
                    "recovered_d": hex(d),
                    "k_eff": hex(k_eff),
                    "quotient": hex(quotient),
                    "division_identity_verified": derivation["division_identity_verified"],
                })
    return {
        "candidate_secret_bytes_enumerated": 256,
        "affine_divisions_performed": divisions,
        "accepted_candidates": len(matches),
        "matches": matches,
        "coverage": "8 private input bits enumerated; remaining 248 bits fixed to zero",
        "is_full_space_search": False,
    }


def main():
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=ROUNDS,
    )
    dependency = dependency_tests()
    reduced = test_former_recovery_family(meta, public)
    output = {
        "status": "FULL_ROUND_REDUCED_PROJECTION_FAILED",
        "rounds": ROUNDS,
        "method": "full-round dependency probe plus former 8-bit affine candidate family",
        "planted_witness_supplied_to_recovery": False,
        "dependency": dependency,
        "former_recovery_family": reduced,
        "constant_left_hand_side_available_without_nonce_candidate": False,
        "full_round_key_recovered": len(reduced["matches"]) > 0,
        "elapsed_seconds": time.perf_counter() - started,
    }
    destination = HERE / "full_round_dependency.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert dependency["all_32_private_bytes_observed_active"]
    assert dependency["all_32_message_bytes_observed_active"]
    assert dependency["random_low_byte_projection_matches"] == 0
    assert reduced["accepted_candidates"] == 0
    assert not output["full_round_key_recovered"]


if __name__ == "__main__":
    main()
