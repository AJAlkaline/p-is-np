#!/usr/bin/env python3
"""
synthlab.py — synthetic ECDSA key-recovery lab. Pure stdlib, no dependencies.

Plant a private key, generate a signing corpus with a chosen nonce weakness,
and recover the key with the textbook attack for that weakness.

The thesis (the same one the SAT work validated): recovery works exactly
when the nonce generator contains recoverable algebraic structure, and
fails when it doesn't.

  model=none     — conv-A deterministic nonces (control: recovery MUST fail)
  model=reuse    — one k signs everything (the 2010 PlayStation 3 bug)
  model=counter  — k_i = k_0 + i, increments public (broken embedded RNGs)
  model=short    — k_i < 2^kbits (hidden number problem; lattice recovery)

Attacks are exact and self-verifying: a candidate d is only reported if it
verifies every signature in the corpus (and the public key, if supplied).

Usage:
  python synthlab.py demo                                  # full table
  python synthlab.py gen --model reuse --sigs 32 --out corpus.jsonl
  python synthlab.py recover --model reuse --corpus corpus.jsonl
  python synthlab.py recover --model short --kbits 64 --corpus corpus.jsonl
"""
import argparse, hashlib, hmac, json, random, time
from fractions import Fraction

N  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
P  = 2**256 - 2**32 - 977
G  = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
      0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)

# ---------------- secp256k1 (affine; clarity over speed) ----------------
def padd(a, b):
    if a is None: return b
    if b is None: return a
    (x1, y1), (x2, y2) = a, b
    if x1 == x2 and (y1 + y2) % P == 0: return None
    if a == b: l = 3 * x1 * x1 * pow(2 * y1, -1, P) % P
    else:      l = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (l * l - x1 - x2) % P
    return x3, (l * (x1 - x3) - y1) % P

def pmul(k, pt=G):
    r = None
    while k:
        if k & 1: r = padd(r, pt)
        pt = padd(pt, pt); k >>= 1
    return r

def pubx(d):
    return pmul(d)[0]

def verify_sig(Q, r, s, z):
    """Standard ECDSA verification of (r, s, z) against public point Q."""
    w = pow(s, -1, N)
    X = padd(pmul(z * w % N), pmul(r * w % N, Q))
    return X is not None and X[0] % N == r

# ---------------- signing / corpus generation ----------------
def conv_a_k(d32, z32, adata=bytes(32)):
    """The project's deterministic nonce function (RFC6979-style, conv-A)."""
    K0 = bytes(32); V0 = b"\x01" * 32
    K1 = hmac.new(K0, V0 + b"\x00" + d32 + z32 + adata, hashlib.sha256).digest()
    V1 = hmac.new(K1, V0, hashlib.sha256).digest()
    K2 = hmac.new(K1, V1 + b"\x01" + d32 + z32 + adata, hashlib.sha256).digest()
    V2 = hmac.new(K2, V1, hashlib.sha256).digest()
    k = hashlib.sha256(b"\x36" * 32 + K2 + V2 + b"\x00" + d32 + z32 + adata).digest()
    return int.from_bytes(k, "big") % N

def sign(d, z, k):
    r = pmul(k)[0] % N
    return r, ((z + r * d) * pow(k, -1, N)) % N, z

def gen_corpus(d, model, m, seed=1, kbits=64):
    """m signatures from key d with the chosen nonce weakness -> [(r,s,z)]."""
    rng = random.Random(seed)
    d32 = d.to_bytes(32, "big")
    k0 = rng.randrange(1, N)
    rows = []
    for i in range(m):
        z = int.from_bytes(hashlib.sha256(b"synthetic tx %d" % i).digest(), "big")
        if   model == "none":    k = conv_a_k(d32, z.to_bytes(32, "big"))
        elif model == "reuse":   k = k0
        elif model == "counter": k = (k0 + i) % N
        elif model == "short":   k = rng.randrange(1, 1 << kbits)
        else: raise ValueError("unknown model: " + model)
        rows.append(sign(d, z, k))
    return rows

# ---------------- exact lattice machinery (Fraction-exact LLL) ----------------
def gso(B):
    n, dim = len(B), len(B[0])
    Bf = [[Fraction(x) for x in row] for row in B]
    mu = [[Fraction(0)] * n for _ in range(n)]
    Bn = [Fraction(0)] * n
    for i in range(n):
        for j in range(i):
            if Bn[j] == 0: continue
            mu[i][j] = sum(B[i][k] * Bf[j][k] for k in range(dim)) / Bn[j]
            for k in range(dim): Bf[i][k] -= mu[i][j] * Bf[j][k]
        Bn[i] = sum(x * x for x in Bf[i])
    return Bf, mu, Bn

def lll(B, delta=Fraction(3, 4)):
    """LLL-reduce the rows of B (int or Fraction entries). Exact arithmetic.
    Size-reduction updates mu incrementally; full GSO only after swaps."""
    B = [list(row) for row in B]
    n = len(B)
    Bf, mu, Bn = gso(B)
    k = 1
    while k < n:
        for j in range(k - 1, -1, -1):
            q = round(mu[k][j])
            if q:
                B[k] = [B[k][i] - q * B[j][i] for i in range(len(B[0]))]
                for i in range(j):
                    mu[k][i] -= q * mu[j][i]
                mu[k][j] -= q
        if Bn[k] >= (delta - mu[k][k - 1] ** 2) * Bn[k - 1]:
            k += 1
        else:
            B[k], B[k - 1] = B[k - 1], B[k]
            Bf, mu, Bn = gso(B)
            k = max(k - 1, 1)
    return B

# ---------------- attacks (exact, self-verifying) ----------------
def check(d, rows, qx=None):
    """A candidate d must verify EVERY signature (and pubkey, if given)."""
    if not (1 <= d < N): return False
    Q = pmul(d)
    if qx is not None and Q[0] != qx: return False
    return all(verify_sig(Q, r, s, z) for r, s, z in rows)

def atk_reuse(rows, qx=None):
    """Duplicate r <=> same k. (s1-s2)k = z1-z2, then d = (s1 k - z1)/r."""
    by_r = {}
    for r, s, z in rows:
        if r in by_r and by_r[r][0] != s:
            s1, z1 = by_r[r]
            k = (z1 - z) * pow(s1 - s, -1, N) % N
            d = (s1 * k - z1) * pow(r, -1, N) % N
            if check(d, rows, qx): return d
        by_r.setdefault(r, (s, z))
    return None

def atk_counter(rows, qx=None):
    """k_i = k_0 + i with public increments: s_i k0 - r_i d = z_i - s_i*i.
    Two signatures give a 2x2 linear system mod N."""
    for a in range(len(rows)):
        for b in range(a + 1, len(rows)):
            (r0, s0, z0), (r1, s1, z1) = rows[a], rows[b]
            e0 = (z0 - s0 * a) % N
            e1 = (z1 - s1 * b) % N
            det = (r0 * s1 - r1 * s0) % N
            if det == 0: continue
            di = pow(det, -1, N)
            d = (s0 * e1 - s1 * e0) * di % N
            if check(d, rows, qx): return d
    return None

def atk_hnp(rows, kbits, qx=None):
    """Short nonces (0 <= k_i < 2^kbits) as a hidden number problem.
    k_i = u_i + t_i d (mod N) with t_i = r_i/s_i, u_i = z_i/s_i.
    Kannan embedding: the short vector (k_0..k_{m-1}, kap*d/N, kap) is
    recovered directly by LLL when the gap N^(m/(m+2)) / 2^kbits is large."""
    m = len(rows)
    kap = 1 << kbits
    T = [r * pow(s, -1, N) % N for r, s, z in rows]
    U = [z * pow(s, -1, N) % N for r, s, z in rows]
    B = [[Fraction(0)] * (m + 2) for _ in range(m + 2)]
    for i in range(m): B[i][i] = N
    for i in range(m): B[m][i] = T[i]
    B[m][m] = Fraction(kap, N)
    for i in range(m): B[m + 1][i] = U[i]
    B[m + 1][m + 1] = kap
    R = lll(B)
    for v in R:
        for sgn in (1, -1):
            if sgn * v[m + 1] != kap: continue
            if any((sgn * v[i]).denominator != 1 for i in range(m)): continue
            ks = [int(sgn * v[i]) % N for i in range(m)]
            for i in range(m):
                if pmul(ks[i])[0] % N != rows[i][0]: break
            else:
                d = (rows[0][1] * ks[0] - rows[0][2]) * pow(rows[0][0], -1, N) % N
                if check(d, rows, qx): return d
    return None

# ---------------- IO ----------------
def save_corpus(rows, path):
    with open(path, "w") as f:
        for r, s, z in rows:
            f.write(json.dumps({"r": r, "s": s, "z": z}) + "\n")

def load_corpus(path):
    return [(j["r"], j["s"], j["z"]) for j in
            (json.loads(l) for l in open(path) if l.strip())]

ATTACKS = {"reuse": atk_reuse, "counter": atk_counter}

# ---------------- demo ----------------
def demo():
    d = int.from_bytes(hashlib.sha256(b"synthetic-lab master key").digest(), "big") % N
    qx = pubx(d)
    print("planted d =", hex(d))
    print("pubkey x  =", hex(qx))
    print()
    print("%-10s %6s %6s   %-9s %s" % ("model", "sigs", "kbits", "recovered", "seconds"))
    print("-" * 52)
    cases = [("none", 32, None), ("reuse", 32, None), ("counter", 32, None),
             ("short", 8, 64), ("short", 8, 128), ("short", 10, 160)]
    for model, m, kb in cases:
        rows = gen_corpus(d, model, m, kbits=kb or 64)
        t0 = time.time()
        if model == "none":
            rec = atk_reuse(rows, qx) or atk_counter(rows, qx)
        elif model == "short":
            rec = atk_hnp(rows, kb, qx)
        else:
            rec = ATTACKS[model](rows, qx)
        el = time.time() - t0
        ok = "yes" if rec == d else ("WRONG!" if rec else "no")
        note = "" if model != "none" else "   <- control: structure absent, nothing to find"
        print("%-10s %6d %6s   %-9s %.2f%s" % (model, m, kb or "-", ok, el, note))
    print()
    print("Reading the table: reuse/counter fall to one modular equation;")
    print("short nonces fall to a lattice; proper deterministic nonces expose")
    print("no structure and no attack applies. That is the same lesson as the")
    print("SAT scaling plot, one layer up: structure present -> polynomial,")
    print("structure absent -> nothing to recover.")

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("demo")
    g = sub.add_parser("gen")
    g.add_argument("--model", required=True, choices=["none", "reuse", "counter", "short"])
    g.add_argument("--sigs", type=int, default=32)
    g.add_argument("--kbits", type=int, default=64)
    g.add_argument("--seed", type=int, default=1)
    g.add_argument("--passphrase", default="synthetic-lab master key")
    g.add_argument("--out", default="corpus.jsonl")
    r = sub.add_parser("recover")
    r.add_argument("--model", required=True, choices=["reuse", "counter", "short"])
    r.add_argument("--kbits", type=int, default=64)
    r.add_argument("--corpus", default="corpus.jsonl")
    r.add_argument("--pubx", default=None, help="hex, optional extra gate")
    a = ap.parse_args()
    if a.cmd == "demo" or a.cmd is None:
        demo(); return
    if a.cmd == "gen":
        d = int.from_bytes(hashlib.sha256(a.passphrase.encode()).digest(), "big") % N
        rows = gen_corpus(d, a.model, a.sigs, seed=a.seed, kbits=a.kbits)
        save_corpus(rows, a.out)
        print("planted d =", hex(d), " (passphrase-derived; keep it secret)")
        print("wrote %d rows -> %s" % (len(rows), a.out))
        return
    if a.cmd == "recover":
        rows = load_corpus(a.corpus)
        qx = int(a.pubx, 16) if a.pubx else None
        t0 = time.time()
        d = atk_hnp(rows, a.kbits, qx) if a.model == "short" else ATTACKS[a.model](rows, qx)
        if d is None:
            print("FAILED: no candidate verified against the full corpus [%.2fs]" % (time.time() - t0))
        else:
            print("RECOVERED d =", hex(d), " [%.2fs, verified against %d sigs]" % (time.time() - t0, len(rows)))

if __name__ == "__main__":
    main()
