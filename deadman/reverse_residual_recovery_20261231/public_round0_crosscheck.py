"""Public-only cross-check for the degenerate zero-round RFC6979 circuit.

At rounds=0, every compression maps H to 2*H componentwise mod 2^32.
Therefore all SHA/HMAC outputs, including the DRBG nonce, are input-independent.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "lab"))

from rfc6979lab import corpus
from rfc6979lab.circuit import as_int
from rfc6979lab.crypto import G, N, ec_mul
from rfc6979lab.sha256_cnf import nonce_bytes_py


def main() -> None:
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=0,
    )
    row = public[0]
    r, s, z = (as_int(row[key]) for key in ("r", "s", "z"))
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))

    # These are arbitrary public test inputs, not the planted key or truth.
    nonce_a = nonce_bytes_py(0, bytes(32), core="rfc6979", rounds=0)
    nonce_b = nonce_bytes_py(1, bytes(range(32)), core="rfc6979", rounds=0)
    assert nonce_a == nonce_b
    k_raw = int.from_bytes(nonce_a, "big") % N
    matches = []
    for k_eff in (k_raw, (-k_raw) % N):
        if k_eff == 0:
            continue
        d = (s * k_eff - z) * pow(r, -1, N) % N
        point_q = ec_mul(d, G)
        point_r = ec_mul(k_eff, G)
        if point_q == Q and point_r is not None and point_r[0] % N == r:
            matches.append((d, k_eff))
    assert len(matches) == 1
    d, k_eff = matches[0]
    output = {
        "status": "RECOVERED_AND_VERIFIED",
        "method": "public zero-round constant-output fold plus affine ECDSA inversion",
        "nonce_input_independence_checked": True,
        "k_eff": hex(k_eff),
        "recovered_d": hex(d),
        "Q_match": True,
        "signature_r_match": True,
        "planted_d_match_scored_after_recovery": d == as_int(meta["d"]),
        "general_rounds_claim": False,
    }
    destination = HERE / "public_round0_recovery.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
