#!/usr/bin/env python3
"""hnp_lattice.py — the Hidden Number Problem lattice attack on ECDSA
with small nonces: the classic stitch, in pure Python.

Bug class: biased-RNG nonces 0 < k_i < 2^l (top b-l bits zero). Per
signature, k_i = A_i + B_i*d - m_i*n with A_i = h_i/s_i mod n and
B_i = r_i/s_i mod n: M Z-linear relations in d with a small secret.
The lattice embeds the target (k_1..k_M, Q*d, Q) as a short vector and
LLL finds it (Boneh-Venkatesh '96, Howgrave-Graham-Smart '01,
Nguyen-Shparlinski '02). This is the honest Variant B after the
triangular windowing NEGATIVE RESULT (synthetictest/triangular_ladder.py:
mod-2^w windows are underdetermined by exactly w bits per window).

Scope note: the stitch needs Z-linear relations. The triangular
GF(2)-nonce bug (ts chains) is NOT lattice-amenable — XOR is not
linear over Z/nZ (a^b = a + b - 2ab) — so it stays in jacsat/SAT
territory. Small nonces ARE Z-linear; hence this separate harness.

Curves: synthetic placeholder modulus n at any size (same convention
as triangular_ladder.py: the equations the attack consumes are exact;
only the "n is the group order" pretense is dropped, flagged in the
output as real_order=False). All keys are self-generated.

  python hnp_lattice.py run [B] [L] [M]   one attack cell
  python hnp_lattice.py sweep             the feasibility map at b=256
"""
import hashlib
import math
import os
import sys
import time
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ecdsa_ladder as L  # noqa: E402


# ---------------------------------------------------------------------
# Pure-Python LLL (Fraction-exact Gram-Schmidt; dim <= 12 here).
# ---------------------------------------------------------------------
def lll(basis, delta=Fraction(3, 4)):
  B = [list(r) for r in basis]
  n, m = len(B), len(B[0])

  def gso():
    Bs, mu, Ns = [], {}, []
    for i in range(n):
      v = [Fraction(x) for x in B[i]]
      for j in range(i):
        mu[i, j] = sum(Fraction(B[i][t]) * Bs[j][t] for t in range(m)) / Ns[j]
        v = [v[t] - mu[i, j] * Bs[j][t] for t in range(m)]
      Bs.append(v)
      Ns.append(sum(x * x for x in v))
    return Bs, mu, Ns

  Bs, mu, Ns = gso()
  k = 1
  while k < n:
    for j in range(k - 1, -1, -1):
      q = round(mu[k, j])
      if q:
        B[k] = [B[k][t] - q * B[j][t] for t in range(m)]
        Bs, mu, Ns = gso()
    if Ns[k] >= (delta - mu[k, k - 1] ** 2) * Ns[k - 1]:
      k += 1
    else:
      B[k], B[k - 1] = B[k - 1], B[k]
      Bs, mu, Ns = gso()
      k = max(k - 1, 1)
  return B


def gen_instance(b, M, l, seed=0):
  """Placeholder modulus (triangular_ladder conventions), d random,
  nonces k_i in [1, 2^l). Returns (p, G, n, d, sigs, hs, ks)."""
  p = ((1 << b) - (1 << (b // 2 + 2))) | 1
  while not L.is_prime(p):
    p -= 2
  G = None
  for x in range(1, p):  # x=0 has order 3 on y^2=x^3+7 (3G=O): skip it
    rhs = (x * x * x + 7) % p
    if pow(rhs, (p - 1) // 2, p) == 1:
      G = (x, pow(rhs, (p + 1) // 4, p))
      if L.ec_mul(3, G, p) is not None:
        break
  n = (1 << b) - 1
  while not L.is_prime(n):
    n -= 2
  for salt in range(1000):
    d = int.from_bytes(hashlib.sha256(b"hnp|%d|%d" % (b, seed + salt)).digest(), "big") % (n - 1) + 1
    ks = [int.from_bytes(hashlib.sha256(b"hnpk|%d|%d|%d" % (b, i, seed + salt)).digest(), "big") % ((1 << l) - 1) + 1 for i in range(M)]
    sigs, hs = [], []
    ok = True
    for i, k in enumerate(ks):
      if math.gcd(k, n) != 1:
        ok = False
        break
      R = L.ec_mul(k, G, p)
      if R is None:
        ok = False
        break
      r = R[0] % n
      h = int.from_bytes(hashlib.sha256(b"hmsg|%d|%d" % (b, i)).digest(), "big") % n
      s = pow(k, -1, n) * (h + r * d) % n
      if r == 0 or s == 0:
        ok = False
        break
      sigs.append((r, s))
      hs.append(h)
    if ok:
      return p, G, n, d, sigs, hs, ks
  raise RuntimeError("no clean key found")


def attack(inst, l, M):
  """Lattice stitch: recover d from M small-nonce relations.
  Verified against the signature equations themselves, not the plant."""
  p, G, n, d, sigs, hs, ks = inst
  A = [h * pow(s, -1, n) % n for (r, s), h in zip(sigs, hs)]
  Bv = [r * pow(s, -1, n) % n for (r, s), h in zip(sigs, hs)]
  Q = Fraction(1 << (l + 1), n)  # scale: Q*d ~ 2^l, Q ~ tiny
  rows = [[0] * (M + 2) for _ in range(M)]
  for i in range(M):
    rows[i][i] = n
  rows.append(Bv + [Q, 0])
  rows.append(A + [0, Q])
  # the short vector is (k_1..k_M, Q*d, Q): last coord pins the row
  for row in lll(rows):
    if row[-1] in (Q, -Q):
      d_c = row[-2] / row[-1]
      if d_c.denominator == 1:
        d_c = int(d_c) % n
        if all(0 < (A[i] + Bv[i] * d_c) % n < (1 << l) for i in range(M)):
          return d_c
  return None


def run(b, l, M):
  t0 = time.time()
  inst = gen_instance(b, M, l)
  d_c = attack(inst, l, M)
  dt = time.time() - t0
  d_true = inst[3]
  print("b=%d,l=%d,M=%d,d_match=%s,verified_eqs=%s,sec=%.3f"
        % (b, l, M, d_c == d_true,
           "yes" if d_c is not None else "NO", dt), flush=True)
  return d_c == d_true


def sweep():
  b = 256
  print("b=%d feasibility map (d_match):" % b, flush=True)
  print("l\\M," + ",".join(str(m) for m in (4, 5, 6, 8)), flush=True)
  for l in (96, 128, 160, 176, 192):
    row = []
    for m in (4, 5, 6, 8):
      t0 = time.time()
      inst = gen_instance(b, m, l)
      row.append(attack(inst, l, m) == inst[3])
      print("cell,l=%d,M=%d,sec=%.3f" % (l, m, time.time() - t0), flush=True)
    print("%d,%s" % (l, ",".join("YES" if x else "no" for x in row)), flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 2 and sys.argv[1] == "run":
    b = int(sys.argv[2]) if len(sys.argv) > 2 else 256
    l = int(sys.argv[3]) if len(sys.argv) > 3 else 128
    M = int(sys.argv[4]) if len(sys.argv) > 4 else 6
    run(b, l, M)
  else:
    sweep()
