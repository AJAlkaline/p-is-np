"""Audit the real 69,596-signature secp256k1 corpus with the RFC6979 lab tools.

The corpus is one JSON object per line, fields ``r``, ``s``, ``z`` (decimal in
collect2_state.jsonl; hex strings also accepted), plus chain metadata.  No
truth private key and no truth nonce is stored.  This module is read-only with
respect to the corpus.

  python -m rfc6979lab.real_corpus stats  --corpus collect2_state.jsonl
  python -m rfc6979lab.real_corpus verify --corpus collect2_state.jsonl
  python -m rfc6979lab.real_corpus scan   --corpus collect2_state.jsonl
  python -m rfc6979lab.real_corpus scan   --kind lsb --max 64
  python -m rfc6979lab.real_corpus scan   --kind factors --factors 3,5,7,9,17

The scan is the deterministic-nonce attack from the leaky-nonces report:
assume the DRBG nonce is confined to a structured subset (upper bits zero,
lower bits zero, or divisible by q), turn that into an HNP instance with the
public t=r/s and u=z/s, and run the lab's exact CVP extractor.  A correct
RFC6979 DRBG has no such structure, so every scan should be empty.

For a divisibility test k = q*x the relation is divided by q:

    x = (r/s)*q^-1 * d + (z/s)*q^-1  (mod n),   |x|_n <= n/q.

The symmetric bound loses the sign of x (which low-S normalisation does not
publish), hence the effective leak is log2(q/2), not log2(q).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time

from .crypto import (N, P, G, ec_add, ec_mul, libsecp_grind, libsecp_nonce,
                     noble_nonce, rfc6979_stream)
from .hnp import _cvp, recover_abs

# Collected from the real target public key: compressed 02, x-coordinate below.
XQ = 0x79f7ebdbcdcc8813d2f2dc4b08ff9408567c4a75d516dfb788c9cce2d6a085f2
_HERE = os.path.dirname(os.path.abspath(__file__))
# The full 69,596-row file is public on-chain data and is NOT shipped here
# (25 MB).  This bundle ships a deterministic 2,048-row prefix, byte-identical
# to the first rows of the full file; see ../corpus/README.md for the hashes.
_BUNDLE = os.path.dirname(os.path.dirname(_HERE))      # deadman/
DEFAULT_CORPUS = os.path.join(_BUNDLE, "corpus", "sample.jsonl")


def _int(v):
    if isinstance(v, int):
        return v
    return int(v, 16) if str(v).lower().startswith("0x") else int(v)


def load(path=DEFAULT_CORPUS, limit=None, sh=1):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            o = json.loads(line)
            if sh is not None and o.get("sh", sh) != sh:
                continue
            rows.append((_int(o["r"]), _int(o["s"]), _int(o["z"])))
            if limit and len(rows) >= limit:
                break
    return rows


def t_u(rows):
    t = [r * pow(s, -1, N) % N for r, s, z in rows]
    u = [z * pow(s, -1, N) % N for r, s, z in rows]
    return t, u


def stats(rows):
    n = len(rows)
    R = [r for r, _s, _z in rows]
    S = [s for _r, s, _z in rows]
    Z = [z for _r, _s, z in rows]
    print("n=%d unique_r=%d unique_z=%d" % (n, len(set(R)), len(set(Z))))
    print("low_S(s<=N/2)=%d (%.3f%%)" % (sum(s <= N // 2 for s in S), 100.0 * sum(s <= N // 2 for s in S) / n))
    print("low_R(r<2^255)=%d (%.3f%%)  r<P/2=%d" % (
        sum(r < 1 << 255 for r in R), 100.0 * sum(r < 1 << 255 for r in R) / n,
        sum(r < P // 2 for r in R)))
    print("r bit_lengths:", sorted({r.bit_length() for r in R}))
    print("z bit_length max:", max(z.bit_length() for z in Z))
    print("r bitlen histogram:", _hist(r.bit_length() for r in R))
    print("s bitlen histogram:", _hist(s.bit_length() for s in S))
    print("z bitlen histogram:", _hist(z.bit_length() for z in Z))


def _hist(values):
    h = {}
    for v in values:
        h[v] = h.get(v, 0) + 1
    return " ".join("%d:%d" % (k, h[k]) for k in sorted(h, reverse=True))


def parse_pubkey_hex(pk):
    s = pk.lower()[2:] if pk.lower().startswith("0x") else pk.lower()
    # Compressed SEC1: 02/03 || 32-byte X.  Bare X is also accepted.
    if len(s) == 66 and s[:2] in ("02", "03"):
        parity = int(s[:2], 16) & 1
        x = int(s[2:], 16)
    elif len(s) == 64:
        parity = 0
        x = int(s, 16)
    else:
        raise ValueError("expected compressed 02/03 pubkey or 32-byte x")
    y2 = (pow(x, 3, P) + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if y & 1 != parity:
        y = P - y
    return x, y


def verify_rows(rows, Q, sample=500):
    """Count ECDSA-valid rows under Q; returns (valid, tested)."""
    x, y = Q
    ok = 0
    n = min(sample, len(rows))
    for r, s, z in rows[:n]:
        w = pow(s, -1, N)
        R = ec_add(ec_mul(z * w % N, G), ec_mul(r * w % N, (x, y)))
        if R is not None and R[0] % N == r:
            ok += 1
    return ok, n


def _check_bound(rows, t, u, d, bound, inv=None):
    bad = 0
    for i in range(len(rows)):
        x = (u[i] + t[i] * d) % N
        if inv is not None:
            x = (x * inv) % N
        if x > bound and N - x > bound:
            bad += 1
            break
    return bad


def scan(rows, *, kind="lsb", max_exp=128, tries=64, seed=1):
    """Run a structured-nonce HNP scan.  Prints one line per hypothesis."""
    t, u = t_u(rows)
    n_all = len(rows)
    if kind in ("lsb", "msb"):
        exps = []
        e = 2 if kind == "msb" else 3
        while e <= max_exp:
            exps.append(e)
            e = e + 1 if e < 8 else (e + 2 if e < 16 else (e + 4 if e < 32 else (e + 8 if e < 64 else e + 16)))
        for e in exps:
            bound_bits = 256 - e
            leak = max(1, e - 1)
            m = min(n_all, max(32, int(420 / leak) + 16))
            t0 = time.time()
            if kind == "lsb":
                invq = pow(1 << e, -1, N)
                tt = [v * invq % N for v in t[:m]]
                uu = [v * invq % N for v in u[:m]]
                res = recover_abs(tt, uu, bound_bits, N, tries=tries, seed=seed)
                bad = _check_bound(rows, t, u, res.d, 1 << bound_bits, invq) if res.ok else None
                tag = "k multiple of 2^%d" % e
            else:
                res = recover_abs(t[:m], u[:m], bound_bits, N, tries=tries, seed=seed)
                bad = _check_bound(rows, t, u, res.d, 1 << bound_bits) if res.ok else None
                tag = "|k|_n <= 2^%d" % bound_bits
            msg = ""
            if res.ok:
                msg = "  d=%064x bad=%d pubkey=%s" % (
                    res.d, bad, _pubkey_ok(res.d))
            print("%-22s m=%-4d %-5s %6.1fs%s" % (
                tag, m, "HIT" if res.ok else "null", time.time() - t0, msg),
                flush=True)
        return

    if kind == "factors":
        for q in (3, 5, 7, 9, 11, 13, 17, 31, 65, 257, 1021, 65537):
            B = N // q
            leak = math.log2(N / (2.0 * B))
            m = min(n_all, max(64, int(450 / max(leak, 0.4)) + 24))
            invq = pow(q, -1, N)
            tt = [v * invq % N for v in t[:m]]
            uu = [v * invq % N for v in u[:m]]
            t0 = time.time()
            res = _cvp(tt, uu, N, B, tries=tries, seed=seed, keep=16)
            bad = _check_bound(rows, t, u, res.d, B, invq) if res.ok else None
            print("%-22s m=%-4d %-5s %6.1fs%s" % (
                "k divisible by %d" % q, m, "HIT" if res.ok else "null",
                time.time() - t0,
                ("  d=%064x bad=%d pubkey=%s" % (res.d, bad, _pubkey_ok(res.d)))
                if res.ok else ""), flush=True)
        return
    raise SystemExit("kind must be lsb, msb, or factors")


def _pubkey_ok(d):
    Qx = ec_mul(d % N, G)[0]
    return "x==XQ" if Qx == XQ else "x!=XQ"


def _s_low(k, r, z, d):
    s0 = pow(k, -1, N) * ((z % N) + r * d) % N
    return min(s0, N - s0), s0 > N // 2


def _r_of(k):
    R = ec_mul(k % N, G)
    return None if R is None else R[0] % N


def _conv_a_nonce(d, z):
    """The d_pipeline.conv_a_k convention, for comparison only."""
    import hashlib
    import hmac
    d32 = d.to_bytes(32, "big")
    z32 = (z % (1 << 256)).to_bytes(32, "big")
    ad = bytes(32)
    K0, V0 = bytes(32), b"\x01" * 32
    K1 = hmac.new(K0, V0 + b"\x00" + d32 + z32 + ad, hashlib.sha256).digest()
    V1 = hmac.new(K1, V0, hashlib.sha256).digest()
    K2 = hmac.new(K1, V1 + b"\x01" + d32 + z32 + ad, hashlib.sha256).digest()
    V2 = hmac.new(K2, V1, hashlib.sha256).digest()
    msg = b"\x36" * 32 + K2 + V2 + b"\x00" + d32 + z32 + ad
    return int.from_bytes(hashlib.sha256(msg).digest(), "big")


def check_convention(rows, d, sample=500, max_counter=64):
    """Score a candidate d against the plausible nonce conventions.

    For each convention we ask only: does it predict the published r, and does
    the published low-S s equal min(s0, N-s0)?  The sign of the effective nonce
    is exactly the low-S flip, so min() makes the check sign-independent.
    Prints match counts, the low-R grind counter histogram, and conv-A's
    low-R rate.
    """
    n = min(sample, len(rows))
    hits = {"libsecp_grind": 0, "libsecp_c0": 0, "rfc6979": 0,
            "noble": 0, "conv_a": 0}
    counter_hist = {}
    conv_lowr = 0
    for i, (r, s, z) in enumerate(rows[:n]):
        zb = (z % (1 << 256)).to_bytes(32, "big")
        zm = z % N

        def accepts(k):
            if k <= 0:
                return False
            return _r_of(k) == r and _s_low(k, r, z, d)[0] == s

        k, c = libsecp_grind(d, zb, max_c=max_counter)
        counter_hist[c] = counter_hist.get(c, 0) + 1
        if accepts(k):
            hits["libsecp_grind"] += 1
        if accepts(libsecp_nonce(d, zb, 0)):
            hits["libsecp_c0"] += 1
        if accepts(int.from_bytes(next(rfc6979_stream(d, zb)), "big") % N):
            hits["rfc6979"] += 1
        if accepts(noble_nonce(d, zb)):
            hits["noble"] += 1
        kc = _conv_a_nonce(d, z) % N
        if kc:
            try:
                Rc = ec_mul(kc, G)
                conv_lowr += int(Rc is not None and Rc[0] < P // 2)
            except Exception:
                pass
        if accepts(kc):
            hits["conv_a"] += 1
    print("d=%064x  XQ=%s  sample=%d" % (d, _pubkey_ok(d), n))
    for k, v in hits.items():
        print("  %-16s %d/%d" % (k, v, n))
    print("  libsecp grind counters:", " ".join(
        "%d:%d" % (c, counter_hist[c]) for c in sorted(counter_hist)))
    print("  conv-A low-R (independent of rows): %d/%d" % (conv_lowr, n))
    return hits, counter_hist


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["stats", "verify", "scan", "convention"])
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sample", type=int, default=500)
    ap.add_argument("--d", default=None, help="candidate private key (hex)")
    ap.add_argument("--max-counter", type=int, default=64)
    ap.add_argument("--kind", default="lsb", choices=["lsb", "msb", "factors"])
    ap.add_argument("--max", type=int, default=128, dest="max_exp")
    ap.add_argument("--tries", type=int, default=64)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    rows = load(args.corpus, args.limit)
    if not rows:
        raise SystemExit("empty corpus: %s" % args.corpus)
    if args.cmd == "stats":
        stats(rows)
    elif args.cmd == "verify":
        Q = parse_pubkey_hex("02%064x" % XQ)
        ok, n = verify_rows(rows, Q, args.sample)
        print("verify XQ parity 0: %d/%d" % (ok, n))
    elif args.cmd == "convention":
        if args.d is None:
            raise SystemExit("convention needs --d <hex private key>")
        check_convention(rows, int(args.d.replace("0x", ""), 16),
                         sample=args.sample, max_counter=args.max_counter)
    else:
        scan(rows, kind=args.kind, max_exp=args.max_exp,
             tries=args.tries, seed=args.seed)


if __name__ == "__main__":
    main()
