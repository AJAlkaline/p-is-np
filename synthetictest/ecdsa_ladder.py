#!/usr/bin/env python3
"""ecdsa_ladder.py — sliding-scale ECDSA key-recovery benchmark.

Honest toy ladder: curves y^2 = x^3 + 7 over b-bit primes (secp256k1's
shape, scaled down), real EC point arithmetic for key/sign generation,
planted secret d, nonces from a GF(2)-linear chain (an LFSR-class RNG
bug) so that nonce bits are exact GF(2)-linear functions of d.

Attack CNF: with s_i, r_i known constants, each signature equation

    s_i * k_i  ==  h_i + r_i * d   (mod n)

is an INTEGER linear equation in Boolean unknowns — s_i*k_i is the sum
of selected constants sum_j k_ij * (s_i 2^j mod n) — plus an integer
slack t_i absorbing the modulus. No unknown x unknown products anywhere:
the only nonlinearity is adder carry chains. The disclosed fraction f
of the nonce<->key linear relations enters as XOR clause groups (the
layer). f = 0 is clean-signature control (underdetermined: any d' in
the nullspace satisfies the equations — d_match=False is EXPECTED and
is itself the demonstration).

  python ecdsa_ladder.py                  # sweep (subprocesses, timeouts)
  python ecdsa_ladder.py run B F SOLVER   # one row: jacsat | cadical
  python ecdsa_ladder.py stats B          # closed-form size estimate

jacsat is imported from the repo ROOT (this folder holds a stale copy).
"""
import hashlib
import math
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import jacsat  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT, jacsat.__file__

M_SIGS = 4  # signatures per instance


# ---------------------------------------------------------------------
# Toy elliptic curve  y^2 = x^3 + 7  (mod p)   — real arithmetic
# ---------------------------------------------------------------------
def ec_add(P, Q, p):
  if P is None:
    return Q
  if Q is None:
    return P
  (x1, y1), (x2, y2) = P, Q
  if x1 == x2 and (y1 + y2) % p == 0:
    return None
  if P == Q:
    lam = (3 * x1 * x1) * pow(2 * y1, -1, p) % p
  else:
    lam = (y2 - y1) * pow(x2 - x1, -1, p) % p
  x3 = (lam * lam - x1 - x2) % p
  return (x3, (lam * (x1 - x3) - y1) % p)


def ec_mul(k, P, p):
  R = None
  while k:
    if k & 1:
      R = ec_add(R, P, p)
    P = ec_add(P, P, p)
    k >>= 1
  return R


def is_prime(x):
  """Miller-Rabin. Deterministic for x < 2**64 (the known 7-base set);
  above that, 16 fixed prime bases — sound for the synthetic sizes here.
  Same truth values as the original trial division, just fast."""
  if x < 2:
    return False
  small = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)
  for q in small:
    if x % q == 0:
      return x == q
  d, s = x - 1, 0
  while d % 2 == 0:
    d //= 2
    s += 1
  bases = ((2, 325, 9375, 28178, 450775, 9780504, 1795265022)
           if x < (1 << 64) else small + (41, 43, 47, 53))
  for a in bases:
    t = pow(a % x, d, x)
    if t == 1 or t == x - 1:
      continue
    for _ in range(s - 1):
      t = t * t % x
      if t == x - 1:
        break
    else:
      return False
  return True


def ec_order(P, p):
  """Order of P via BSGS in the Hasse window, reduced by prime factors."""
  lo = max(1, p + 1 - 2 * math.isqrt(p))
  s = math.isqrt(4 * math.isqrt(p) + 8) + 1
  baby = {}
  Q = None
  for j in range(s):
    baby[Q] = j
    Q = ec_add(Q, P, p)
  sP = ec_mul(s, P, p)
  cur = ec_mul(lo, P, p)
  M = None
  for i in range(s + 2):
    if cur in baby:
      M = lo + i * s - baby[cur]
      break
    cur = ec_add(cur, sP, p)
  if not M or M <= 0:
    raise RuntimeError("order BSGS failed")
  x = M
  q = 2
  facs = set()
  while q * q <= x:
    while x % q == 0:
      facs.add(q)
      x //= q
    q += 1
  if x > 1:
    facs.add(x)
  for q in facs:
    while M % q == 0 and ec_mul(M // q, P, p) is None:
      M //= q
  return M


def pick_curve(b):
  """b-bit prime p == 7 (mod 12) — avoids the supersingular family
  p == 2 (mod 3) where #E = p+1 and large prime-order subgroups cannot
  exist — with headroom so #E < 2^b; returns G of prime order n."""
  p = (1 << b) - (1 << (b // 2 + 2))
  while p > (1 << (b - 1)):
    p -= 1
    if not (is_prime(p) and p % 12 == 7):
      continue
    for x in range(p):  # bounded: never cycles the same prime twice
      rhs = (x * x * x + 7) % p
      if pow(rhs, (p - 1) // 2, p) != 1:
        continue
      G = (x, pow(rhs, (p + 1) // 4, p))  # p == 3 (mod 4) square root
      n = ec_order(G, p)
      if is_prime(n) and n > (1 << (b - 3)):
        return p, G, n
  raise RuntimeError("no suitable curve at %d bits" % b)


# ---------------------------------------------------------------------
# GF(2)-linear nonce chain (LFSR-class bug): k_i = XS^i(d), pure linear
# ---------------------------------------------------------------------
def xs(x, b):
  mask = (1 << b) - 1
  x ^= (x << 3) & mask
  x ^= x >> 5
  x ^= (x << 7) & mask
  return x & mask


def xs_pow_mat(i, b):
  """Columns of the GF(2)-linear map d -> k_i: M[j] = XS^i(2^j)."""
  cols = []
  for j in range(b):
    x = 1 << j
    for _ in range(i):
      x = xs(x, b)
    cols.append(x)
  return cols


def gen_instance(b, seed=0):
  """Deterministic (p, G, n, d, sigs, h list). Retries d until all
  nonces are valid (distinct, nonzero, invertible mod prime n). The salt
  scan returns the FIRST valid key, so raising the cap never changes an
  instance that previously succeeded — it only rescues (b, M_SIGS)
  combos whose valid chains are rare (nonce validity is a
  rejection sample k < n, so P(valid chain) ~ (n/2^b)^M_SIGS:
  b16/sigs=6 needs ~10^3 salts, sigs=8 ~10^4)."""
  p, G, n = pick_curve(b)
  for salt in range(100000):
    d = int.from_bytes(hashlib.sha256(b"ladder|%d|%d" % (b, seed + salt)).digest(), "big") % (n - 1) + 1
    ks, x = [], d
    ok = True
    for _ in range(M_SIGS):
      x = xs(x, b)
      if x == 0 or x >= n or x in ks:
        ok = False
        break
      ks.append(x)
    if not ok:
      continue
    sigs = []
    hs = []
    for i, k in enumerate(ks):
      R = ec_mul(k, G, p)
      r = R[0] % n
      h = int.from_bytes(hashlib.sha256(b"msg|%d|%d" % (b, i)).digest(), "big") % n
      s = pow(k, -1, n) * (h + r * d) % n
      if r == 0 or s == 0:
        ok = False
        break
      sigs.append((r, s))
      hs.append(h)
    if ok:
      # sanity: every signature verifies against Q = d*G
      Q = ec_mul(d, G, p)
      for (r, s), h in zip(sigs, hs):
        w = pow(s, -1, n)
        assert (ec_add(ec_mul(h * w % n, G, p), ec_mul(r * w % n, Q, p), p)[0] % n) == r
      return p, G, n, d, sigs, hs, ks
  raise RuntimeError("no clean key found")


# ---------------------------------------------------------------------
# CNF builder: ripple-carry adders over selected constants (carry
# chains are the only nonlinearity), XOR quads for the linear layer
# ---------------------------------------------------------------------
class CNF:
  def __init__(self):
    self.cls = []
    self.nv = 0
    # gate-level record for quadcollapse.py (pure logging; CNF unchanged)
    self.lin_rows = []   # (mask, c): XOR of vars in mask == c
    self.quads = []      # (w, cw, u, cu, v, cv): w^cw == (u^cu)*(v^cv)

  def var(self):
    v = self.nv
    self.nv += 1
    return v

  def clamp(self, v, bit):
    self.cls.append([(v, bool(bit))])
    self.lin_rows.append((1 << v, int(bool(bit))))

  def xor3(self, x, y, z, t):
    for bx in (0, 1):
      for by in (0, 1):
        for bz in (0, 1):
          if (bx ^ by ^ bz) != t:
            self.cls.append([(x, bx == 0), (y, by == 0), (z, bz == 0)])
    self.lin_rows.append(((1 << x) | (1 << y) | (1 << z), t))

  def gate_and(self, a, b, o):
    self.cls.extend([[(a, False), (b, False), (o, True)],
                     [(a, True), (o, False)],
                     [(b, True), (o, False)]])
    self.quads.append((o, 0, a, 0, b, 0))

  def gate_xor(self, a, b, o):
    self.cls.extend([
        [(a, False), (b, False), (o, False)],
        [(a, True), (b, True), (o, False)],
        [(a, True), (b, False), (o, True)],
        [(a, False), (b, True), (o, True)]])
    self.lin_rows.append(((1 << a) | (1 << b) | (1 << o), 0))

  def full_adder(self, a, b, cin):
    t1, s, t2, t3, cout = (self.var() for _ in range(5))
    self.gate_xor(a, b, t1)
    self.gate_xor(t1, cin, s)
    self.gate_and(a, b, t2)
    self.gate_and(t1, cin, t3)
    self.cls.extend([[(t2, True), (t3, True), (cout, False)],
                     [(t2, False), (cout, True)],
                     [(t3, False), (cout, True)]])
    self.quads.append((cout, 1, t2, 1, t3, 1))   # cout = t2 OR t3
    return s, cout

  def const_word(self, val, W):
    ws = []
    for t in range(W):
      v = self.var()
      self.clamp(v, (val >> t) & 1)
      ws.append(v)
    return ws

  def select_word(self, x, const, W):
    """Word equal to `const` where x=1 else 0 (AND with constant)."""
    ws = []
    for t in range(W):
      if (const >> t) & 1:
        ws.append(x)
      else:
        v = self.var()
        self.clamp(v, 0)
        ws.append(v)
    return ws

  def add(self, acc, term, W):
    cin = self.var()
    self.clamp(cin, 0)
    out = []
    for t in range(W):
      s, cin = self.full_adder(acc[t], term[t], cin)
      out.append(s)
    return out  # top carry dropped: W is sized to hold the max sum


def build(b, f, inst, cnf=None, dv=None):
  """Encode the signature equations. With cnf/dv given, reuses those d-bit
  vars and appends to the existing circuit (union instances); default path
  is byte-identical to the original."""
  p, G, n, d, sigs, hs, ks = inst
  if cnf is None:
    cnf = CNF()
    dv = [cnf.var() for _ in range(b)]                    # d bits (vars 0..b-1)
  kv = [[cnf.var() for _ in range(b)] for _ in range(M_SIGS)]
  tb = (2 * b + 2).bit_length()                         # slack bit count
  tv = [[cnf.var() for _ in range(tb)] for _ in range(M_SIGS)]

  for i, ((r, s), h) in enumerate(zip(sigs, hs)):
    cK = [(s << j) % n for j in range(b)]
    cD = [(r << j) % n for j in range(b)]
    maxS = (b + 1) * n - h + sum(cK)
    maxT = sum(cD) + n * ((1 << tb) - 1)
    W = max(maxS, maxT).bit_length()
    accS = cnf.const_word((b + 1) * n - h, W)
    accT = cnf.const_word(0, W)
    for j in range(b):
      accS = cnf.add(accS, cnf.select_word(kv[i][j], cK[j], W), W)
      accT = cnf.add(accT, cnf.select_word(dv[j], cD[j], W), W)
    for j in range(tb):
      accT = cnf.add(accT, cnf.select_word(tv[i][j], n << j, W), W)
    for t in range(W):  # accS == accT, bitwise
      cnf.cls.append([(accS[t], False), (accT[t], True)])
      cnf.cls.append([(accS[t], True), (accT[t], False)])
      cnf.lin_rows.append(((1 << accS[t]) | (1 << accT[t]), 0))

  # Disclosed linear layer: bit t of k_i is XOR over the support of
  # column t of XS^i; disclose an evenly spread f-fraction of (i, t).
  pairs = [(i, t) for i in range(M_SIGS) for t in range(b)]
  k_dis = int(round(f * len(pairs)))
  S = sorted({(u * len(pairs)) // k_dis for u in range(k_dis)}) if k_dis else []
  for u in S:
    i, t = pairs[u]
    cols = xs_pow_mat(i + 1, b)
    supp = [j for j in range(b) if (cols[j] >> t) & 1]
    if not supp:
      continue
    prev = kv[i][t]
    for j in supp[:-1]:
      aux = cnf.var()
      cnf.xor3(prev, dv[j], aux, 0)
      prev = aux
    j = supp[-1]  # last link: prev ^ d_j = 0  (equality, 2 clauses)
    cnf.cls.append([(prev, False), (dv[j], True)])
    cnf.cls.append([(prev, True), (dv[j], False)])
    cnf.lin_rows.append(((1 << prev) | (1 << dv[j]), 0))
  cnf.kv, cnf.tv = kv, tv  # exposed for union harnesses / plant checks
  return cnf, dv


def pack(cls, n):
  pos = [0] * n
  neg = [0] * n
  for c, clause in enumerate(cls):
    for v, s in clause:
      (pos if s else neg)[v] |= 1 << c
  return pos, neg, (1 << len(cls)) - 1, n


def extract_d_jacsat(w, b):
  return sum(((w >> j) & 1) << j for j in range(b))


def run(b, f, solver):
  inst = gen_instance(b)
  cnf, dv = build(b, f, inst)
  p, G, n, d_true, sigs, hs, ks = inst

  # Plant check: fix d and the true nonce bits; BCP must flow through
  # every adder chain to a fully satisfied state (validates the encoding).
  pos, neg, all_c, nv = pack(cnf.cls, cnf.nv)
  known = (1 << (b + M_SIGS * b)) - 1
  vals = d_true
  for i, k in enumerate(ks):
    vals |= k << (b + i * b)
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None and out[2] == 0, "planted (d, k) fails its own encoding"

  t0 = time.perf_counter()
  if solver == "jacsat":
    w = jacsat.solve(pos, neg, all_c, nv)
    el = time.perf_counter() - t0
    got = None if w is None else extract_d_jacsat(w, b)
  elif solver == "cadical":
    from pysat.solvers import Cadical195
    with Cadical195(bootstrap_with=[[(v + 1) if s else -(v + 1) for v, s in c] for c in cnf.cls]) as s:
      sat = s.solve()
      el = time.perf_counter() - t0
      got = None
      if sat:
        model = s.get_model()
        got = sum((1 << j) for j in range(b) if model[j] > 0)
  else:
    raise ValueError(solver)
  print("b=%d,f=%.2f,solver=%s,vars=%d,clauses=%d,result=%s,sec=%.3f,d_match=%s"
          % (b, f, solver, cnf.nv, len(cnf.cls),
             "SAT" if got is not None else "UNSAT", el, got == d_true if got is not None else "-"),
        flush=True)


def stats(b):
  """Closed-form size estimate (no build) — for the secp256k1 endpoint."""
  tb = (2 * b + 2).bit_length()
  W = (b + 7)  # ~ bit_length of (4b+1)n
  fa = M_SIGS * (2 * b + tb) * W
  print("b=%d: ~%d full adders, ~%d vars, ~%d clauses (m=%d)"
          % (b, fa, 5 * fa, 17 * fa + 8 * b * b, M_SIGS))


def sweep():
  """jacsat rows stop at b=12 (its per-node fixpoint cost on adder
  chains is the honest wall); cadical rows climb the full ladder."""
  print("b,f,solver,vars,clauses,result,sec,d_match")
  jobs = []
  for f in (0.0, 0.5, 1.0):
    for b in (8, 12):
      jobs.append((b, f, "jacsat"))
    for b in (8, 12, 16, 20, 24, 32):
      jobs.append((b, f, "cadical"))
  for b, f, solver in jobs:
    try:
      r = subprocess.run(
          [sys.executable, os.path.abspath(__file__), "run", str(b), str(f), solver],
          capture_output=True, text=True, timeout=900)
      lines = r.stdout.strip().splitlines()
      print(lines[-1] if lines else "b=%d,f=%.2f,%s,ERROR: %s"
            % (b, f, solver, r.stderr.strip()[-200:]), flush=True)
    except subprocess.TimeoutExpired:
      print("b=%d,f=%.2f,solver=%s,result=TIMEOUT(900s)" % (b, f, solver), flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 3 and sys.argv[1] == "stats":
    stats(int(sys.argv[2]))
  elif len(sys.argv) >= 5 and sys.argv[1] == "run":
    run(int(sys.argv[2]), float(sys.argv[3]), sys.argv[4])
  else:
    sweep()
