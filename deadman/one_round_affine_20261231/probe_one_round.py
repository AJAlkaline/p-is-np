"""Test the exact one-round byte projection and public affine recovery.

Only candidate secret bytes and public z/r/s/Q are used during recovery.  The
planted key is read from corpus metadata only after all candidates are scored.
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


Z_TOP3_MASK = ((1 << 24) - 1) << 232
WIDTH = 515
QUOTIENT_LITS_MSB = tuple(range(2, 259))
REMAINDER_LITS_MSB = tuple(range(300, 556))


def canonical_inputs(d: int, z: int) -> tuple[int, int]:
    """Canonical representative of the hypothesized one-round dependency."""
    return d & 0xFF, z & Z_TOP3_MASK


def nonce_for(d: int, z: int) -> bytes:
    return nonce_bytes_py(
        d, z.to_bytes(32, "big"), core="rfc6979", rounds=1,
    )


def projected_nonce(d: int, z: int) -> bytes:
    d_small, z_small = canonical_inputs(d, z)
    return nonce_for(d_small, z_small)


def derive_affine(k_eff: int, z: int, r: int, s: int):
    """Reuse the zero-round exact division after a nonce candidate is fixed."""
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


def dependency_tests(z: int) -> dict[str, object]:
    rng = random.Random(20261231)
    random_cases = 200
    for _ in range(random_cases):
        d = rng.getrandbits(256)
        message = rng.getrandbits(256)
        assert nonce_for(d, message) == projected_nonce(d, message)

    d_base = rng.getrandbits(256)
    z_base = rng.getrandbits(256)
    baseline = nonce_for(d_base, z_base)
    d_byte_flips = 0
    for byte_index in range(31):
        changed = d_base ^ (1 << (8 * (31 - byte_index)))
        assert nonce_for(changed, z_base) == baseline
        d_byte_flips += 1
    z_byte_flips = 0
    for byte_index in range(3, 32):
        changed = z_base ^ (1 << (8 * (31 - byte_index)))
        assert nonce_for(d_base, changed) == baseline
        z_byte_flips += 1

    nonces = [projected_nonce(low, z) for low in range(256)]
    return {
        "random_full_to_canonical_cases": random_cases,
        "irrelevant_d_byte_flips_checked": d_byte_flips,
        "irrelevant_z_byte_flips_checked": z_byte_flips,
        "all_projection_checks_passed": True,
        "distinct_nonces_over_256_secret_bytes": len(set(nonces)),
        "nonce_is_input_independent": len(set(nonces)) == 1,
        "canonical_secret": "d & 0xff (final private-key byte only)",
        "canonical_public_message": "z & (0xffffff << 232) (first three z bytes only)",
    }


def recover_public(meta, public) -> dict[str, object]:
    row = public[0]
    z, r, s = (as_int(row[key]) for key in ("z", "r", "s"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    matches = []
    divisions = 0
    for low in range(256):
        nonce = projected_nonce(low, z)
        k_raw = int.from_bytes(nonce, "big") % N
        for k_eff in (k_raw, (-k_raw) % N):
            if k_eff == 0:
                continue
            quotient, d, derivation = derive_affine(k_eff, z, r, s)
            divisions += 1
            q_ok = ec_mul(d, G) == Q
            if not q_ok:
                continue
            point = ec_mul(k_eff, G)
            r_ok = point is not None and point[0] % N == r
            if not r_ok:
                continue
            matches.append({
                "candidate_secret_byte": low,
                "recovered_d": hex(d),
                "k_eff": hex(k_eff),
                "quotient": hex(quotient),
                "nonce": nonce.hex(),
                "division_identity_verified": derivation["division_identity_verified"],
                "remainder_domain_verified": derivation["remainder_domain_verified"],
                "Q_match": q_ok,
                "signature_r_match": r_ok,
            })
    return {
        "candidate_secret_bytes_enumerated": 256,
        "affine_divisions_performed": divisions,
        "accepted_candidates": len(matches),
        "matches": matches,
    }


def main() -> None:
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=64,
    )
    z = as_int(public[0]["z"])
    dependency = dependency_tests(z)
    recovery = recover_public(meta, public)
    matches = recovery["matches"]
    status = "RECOVERED_AND_VERIFIED" if len(matches) == 1 else "RECOVERY_NOT_UNIQUE_OR_NOT_FOUND"
    output = {
        "status": status,
        "method": "one-round public byte projection + exact affine division + public Q/r gates",
        "rounds": 1,
        "planted_witness_supplied_to_recovery": False,
        "dependency": dependency,
        "recovery": recovery,
        "elapsed_seconds": time.perf_counter() - started,
        "general_rounds_claim": False,
    }
    if len(matches) == 1:
        recovered = int(matches[0]["recovered_d"], 16)
        output["planted_d_match_scored_after_recovery"] = (
            recovered == as_int(meta["d"])
        )
    destination = HERE / "one_round_recovery.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)
    assert status == "RECOVERED_AND_VERIFIED", output
    assert output["planted_d_match_scored_after_recovery"]


if __name__ == "__main__":
    main()
