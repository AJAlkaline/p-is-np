"""
Deterministic nonce generation (RFC 6979) -- mechanics and failure modes.

[1] RFC 6979 HMAC-DRBG: nonce k is derived deterministically from
    (private key d, message hash z).  No RNG at signing time.
[2] Determinism: same (d, z) -> same k (safe); z and z+1 -> independent k.
[3] The fault-attack tradeoff: if an attacker can glitch the signer into
    reusing the derived k over a DIFFERENT message hash, one pair of
    signatures exposes d in one line of algebra.  Random nonces defeat
    this; deterministic nonces make it systematic.
[4] The HNP link: if the deterministic derivation is biased (e.g. a
    buggy hash/truncation), EVERY signature leaks identically -- feed the
    signatures straight into the lattice attack from hnp_scaled_attack.py.
"""

import hashlib
import hmac as hmac_mod
import random
import math

from hnp_scaled_attack import (is_prime, next_prime, dsa_sign,
                               build_hnp_lattice, lll, try_recover)

rng = random.Random(2026)


# ----------------------------------------------------------------------
def build_group16():
    q = next_prime(1 << 15)
    k = 1 << 15
    while not is_prime(k * q + 1):
        k += 1
    p = k * q + 1
    h = 2
    while (g := pow(h, (p - 1) // q, p)) == 1:
        h += 1
    return p, q, g


# ----------------------------------------------------------------------
# RFC 6979 (HMAC-SHA256 DRBG), simplified to qlen <= 256 bits
# ----------------------------------------------------------------------
def rfc6979_nonce(d, z, q):
    qlen = q.bit_length()
    rolen = (qlen + 7) // 8
    bx = d.to_bytes(rolen, "big")
    bh = (z % q).to_bytes(rolen, "big")          # bits2octets(H(m))
    V = b"\x01" * 32
    K = b"\x00" * 32
    K = hmac_mod.new(K, V + b"\x00" + bx + bh, hashlib.sha256).digest()
    V = hmac_mod.new(K, V, hashlib.sha256).digest()
    K = hmac_mod.new(K, V + b"\x01" + bx + bh, hashlib.sha256).digest()
    V = hmac_mod.new(K, V, hashlib.sha256).digest()
    while True:
        V = hmac_mod.new(K, V, hashlib.sha256).digest()
        T = int.from_bytes(V, "big") >> (256 - qlen)   # leftmost qlen bits
        if 1 <= T < q:
            return T
        K = hmac_mod.new(K, V + b"\x00", hashlib.sha256).digest()
        V = hmac_mod.new(K, V, hashlib.sha256).digest()


def hamming(a, b):
    return bin(a ^ b).count("1")


def main():
    print("=" * 72)
    print("DETERMINISTIC WALLET SIGNING (RFC 6979): MECHANICS & FAILURE MODES")
    print("=" * 72)

    p, q, g = build_group16()
    d = rng.randrange(2, q)
    y = pow(g, d, p)
    print(f"\n[1] Group: q = {q:,} ({q.bit_length()} bits).  "
          f"Private d = {d:,}, public y = g^d mod p.")

    # --- determinism ---
    z1, z2 = 12345, 12346
    k_a, k_b = rfc6979_nonce(d, z1, q), rfc6979_nonce(d, z1, q)
    k_c = rfc6979_nonce(d, z2, q)
    print(f"\n[2] Determinism:")
    print(f"    k(d, z={z1}) computed twice : {k_a} == {k_b} -> {k_a == k_b}")
    print(f"    k(d, z={z2})                : {k_c}  "
          f"(Hamming distance to k_a: {hamming(k_a, k_c)} of {q.bit_length()} bits)")
    print("    -> no RNG needed at signing time; same message, same nonce,")
    print("    and re-signing the SAME message leaks nothing new.")

    r, s = dsa_sign(z1, d, k_a, g, p, q)
    w = pow(s, -1, q)
    u1, u2 = z1 * w % q, r * w % q
    X = pow(g, u1, p) * pow(pow(g, d, p), u2, p) % p
    print(f"    signature (r={r}, s={s}) verifies: {X % q == r}")

    # --- fault attack ---
    print(f"\n[3] Fault attack (the deterministic tradeoff):")
    print("    Attacker glitches the signer: k is derived from z1, but the")
    print("    signature is computed over a different hash z2 (same k, new z).")
    r2, s2 = dsa_sign(z2, d, k_a, g, p, q)     # SAME k_a, different message
    print(f"    honest sig : (r={r},  s={s})")
    print(f"    faulted sig: (r={r2}, s={s2})   same r: {r == r2}")
    k_rec = (z1 - z2) * pow((s - s2) % q, -1, q) % q
    d_rec = (s * k_rec - z1) * pow(r, -1, q) % q % q
    print(f"    recovered k' = {k_rec}  (== true k: {k_rec == k_a})")
    print(f"    recovered d' = {d_rec:,}   g^d' == y: {pow(g, d_rec, p) == y}")
    print("    -> with random nonces the glitch produces a fresh k and")
    print("       nothing is learned; determinism makes the reuse systematic.")

    # --- biased derivation -> HNP ---
    print(f"\n[4] If the deterministic derivation is BIASED (buggy hash,")
    print("    truncation bug, weak DRBG), every signature leaks identically:")
    m, leak = 10, 3
    B = q >> leak
    sigs, rs = [], []
    for i in range(m):
        z = rng.randrange(1, q)
        k_bad = rfc6979_nonce(d, z, q) & (B - 1)   # simulated bug: top bits masked
        if k_bad == 0:
            k_bad = 1
        r_i, s_i = dsa_sign(z, d, k_bad, g, p, q)
        sigs.append((r_i * pow(s_i, -1, q) % q, z * pow(s_i, -1, q) % q))
        rs.append(r_i)
    red = lll(build_hnp_lattice(sigs, q, B))
    hit = try_recover(red, rs, y, g, p, q, B, 1.0, slack=2)
    print(f"    {m} signatures with top-{leak}-bit-masked deterministic nonces")
    print(f"    lattice attack: d' = {hit[0]:,}  correct: {hit[0] == d}")
    print("    -> bias in a deterministic scheme is WORSE than a biased RNG:")
    print("       perfectly repeatable, no statistical noise, same leak every time.")


if __name__ == "__main__":
    main()
