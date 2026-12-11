"""Closed-form key recovery from one signature, for read-truncated rounds.

The claim this file exists to make precise
------------------------------------------
A reduced-round SHA-256 compression reads only the message words up to its
round count.  For the libsecp seed `d || z || data`, that means the DRBG output
`k = HMAC_DRBG(d, z)` is a function of a *prefix of the key's byte positions*
plus one straggler byte, and of nothing else:

    k(d, z) = K_r( project_r(d), z )

where `project_r` keeps `visible_bytes(r)` (below) and the rest of `d` is
invisible to the hash.  `K_r` is not injective on the key space -- it has
2**(256 - bits(r)) keys per output -- but the ECDSA signature *is* injective in
the key, given the output:

    s * k  =  z + r * d      (mod n)        d = (s k - z) / r

so a signature supplies, for free, the inverse of the lossy part.  Enumerating
the *image* of `K_r` therefore recovers `d` exactly: for each visible class v,
compute k_v, solve the linear equation for d_v, and keep the v whose d_v falls
back into the same class.  One signature; no ECDLP; no SAT solver; no lattice.

Cost is 2**bits(r) HMAC chains, with `bits(r)` in the table of `visible_bits`:

    rounds   0   1..8    9    10    11    12    13    14    15     >=16
    bits     0    8     32    64    96   128   160   192   224     256

So the "information in the key" is not a constant 32 or 56 bits: it is 8 bits
for every round count up to 8, 32 at nine, and 256 from sixteen onwards.  A
benchmark that reports "the key has N bits of structure" is reporting N for a
number it chose, and must say which.

Everything here is exact for the *truncated* signer.  At `rounds=64`,
`bits=256` and the same function is exhaustive search; that is not a bug in
the function, it is the statement `P =/= NP` wearing its uniform.

Usage
-----
    python -m rfc6979lab.derive --rounds 8           # full scan (2**8), ~ms
    python -m rfc6979lab.derive --rounds 9           # seeded (2**32 too slow)
    python -m rfc6979lab.derive --rounds 9 --full    # if you have an hour/GPU

The library entry point is `derive_key(z, r, s, rounds, qx=None, seeded=None)`;
`None` where no key exists (a signature that no key of the given model can
produce is UNSAT in CNF form and `None` here).
"""
from __future__ import annotations

import time

from .crypto import N, G, ec_mul
from .sha256_cnf import libsecp_rounds_py


# --------------------------------------------------------------------- masks
def visible_bytes(rounds: int):
    """Byte positions of `d` (0 = most significant) which `rounds` can read.

    Derivation, verified by one-bit flips in `analysis/MEASUREMENTS.md` §1:
    the seed layout is  ipad(64) || V(32) || 0x00 || d(32) || z(32) || 0(32),
    so `d` begins one byte into W8 of the second compression block, and
    `d[31]` is the first byte of W0 of the third block.  A compression of `r`
    rounds reads W[0..r-1]; hence:

      r == 0          nothing
      1 <= r <= 8     the third block's W0 exists but its rounds do not; the
                      *first* round of block 3 is only reached at r >= 1, and
                      W0 there carries d[31] -- only d[31] is read
      9 <= r <= 15    W8..W(r-1) of block 2 are read: d[0..(4r-34)] plus d[31]
      r >= 16         all of d
    """
    if rounds <= 0:
        return []
    if rounds < 9:
        return [31]
    last = min(31, 4 * (rounds - 8) - 2)
    return list(range(last + 1)) + ([31] if last < 31 else [])


def visible_bits(rounds: int) -> int:
    return 8 * len(visible_bytes(rounds))


def embed(value: int, mask, width: int = 32) -> bytes:
    """Big-endian 32-byte key with `value` packed into the `mask` positions."""
    out = bytearray(width)
    for i, b in enumerate(reversed(mask)):      # mask[0] is the most significant
        out[b] = (value >> (8 * i)) & 0xFF
    return bytes(out)


def extract(buf: bytes, mask) -> int:
    v = 0
    for b in mask:
        v = (v << 8) | buf[b]
    return v


def project(d: int, rounds: int) -> int:
    return extract(d.to_bytes(32, "big"), visible_bytes(rounds))


def drbg(d: int, z32: bytes, rounds: int, q: int = N) -> int:
    """The signer's nonce for key `d`, message bytes `z32`, `rounds` rounds."""
    out = libsecp_rounds_py(d, z32, b"\x00" * 32, rounds)
    return int.from_bytes(out, "big") % q


# ------------------------------------------------------------------ recovery
def derive_key(z: int, r: int, s: int, rounds: int, *, qx: int | None = None,
               seeded: int | None = None, start: int = 0, max_tried: int | None = None):
    """Recover the 256-bit key from ONE signature under the truncated model.

    z     message hash (int)
    r, s  the signature, as published (s may be the low-S complement; both
          sign conventions are tried, so low-S normalisation costs nothing)
    rounds  the signer's round count; must match the implementation
    qx    optional public-key x; when given, the result is checked against it
    seeded  optional visible-class to try *first* (skips the scan; for tests)
    start / max_tried  optional scan window (for tests and partial runs)

    Returns (d, v, tried, seconds) with d == None if the window closed first.
    """
    mask = visible_bytes(rounds)
    bits = 8 * len(mask)
    z32 = z.to_bytes(32, "big")
    rinv = pow(r, -1, N)

    def try_class(v: int):
        k = drbg(int.from_bytes(embed(v, mask), "big"), z32, rounds)
        if not k:
            return None
        # s*k = z + r*d, with the sign ambiguous because low-S destroys it.
        # The class test is free; the EC tests are only paid on a hit.
        for sg in (1, -1):
            d = (sg * s * k - z) % N * rinv % N
            if extract(d.to_bytes(32, "big"), mask) != v:
                continue
            if ec_mul(k, G)[0] % N != r:          # this k really is the nonce
                continue
            if qx is not None and ec_mul(d, G)[0] != qx:
                continue
            return d
        return None

    t0 = time.time()
    if seeded is not None:
        d = try_class(seeded & ((1 << bits) - 1))
        return d, seeded, 1, time.time() - t0

    tried = 0
    total = 1 << bits
    v = start
    while v < total:
        if max_tried is not None and tried >= max_tried:
            break
        tried += 1
        d = try_class(v)
        if d is not None:
            return d, v, tried, time.time() - t0
        v += 1
    return None, None, tried, time.time() - t0


# ----------------------------------------------------------------------- CLI
def main(argv=None):
    import argparse
    import hashlib

    from . import corpus

    ap = argparse.ArgumentParser(description="quotient inversion of a truncated signer")
    ap.add_argument("--rounds", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--full", action="store_true",
                    help="scan all 2**bits classes (only sane for rounds<=9)")
    ap.add_argument("--max-tried", type=int, default=None)
    a = ap.parse_args(argv)

    meta, pub, _ = corpus.make(seed=a.seed, m=1, mask_bits=0, grind=False,
                               low_s=True, core="libsecp", rounds=a.rounds)
    d = int(meta["d"], 16)
    z, r, s = (int(pub[0][k], 16) for k in ("z", "r", "s"))
    qx = ec_mul(d, G)[0]
    bits = visible_bits(a.rounds)
    print("rounds=%d  visible_bits=%d  classes=2**%d  d=%064x"
          % (a.rounds, bits, bits, d))

    seeded = None
    if not a.full:
        seeded = project(d, a.rounds)
        print("seeded run on class %#x (full scan would be 2**%d)"
              % (seeded, bits))
    t0 = time.time()
    rec, v, tried, dt = derive_key(z, r, s, a.rounds, qx=qx, seeded=seeded,
                                   max_tried=a.max_tried)
    print("recovered=%s  class=%s  tried=%d  %.3fs  %s"
          % (rec == d, ("%#x" % v) if v is not None else "None", tried, dt,
             "verify" if rec == d else rec))
    if rec is not None and rec != d:
        print("WARNING: candidate != planted; first candidate of a signature is")
        print("         not guaranteed unique at low rounds -- re-sign to check")
    return 0 if rec == d else 1


if __name__ == "__main__":
    raise SystemExit(main())
