#!/usr/bin/env python3
"""triangular_ladder.py — NEGATIVE RESULT, proved and measured:
windowed key recovery against a TRIANGULAR nonce bug is underdetermined
by exactly w bits per window, so "16 passes x 16 bits = 256-bit key" is
NOT achievable by mod-2^w windowing.

Setup: nonce map ts(x) = x ^ (x << 3) is lower-triangular over GF(2)
(bit t of every nonce depends only on key bits 0..t), and the window
compares the signature equation s*k - h - r*d = m*n (m = exact integer
quotient) mod 2^hi with raw shifted terms — truncation is valid, nonce
relations fold cleanly, prefix validation works. The failure is pure
information theory:

  Unknowns per window: w key bits + M*w slack bits (m_i mod 2^hi,
  pinned by d since n is odd).
  Equations per window: M*w bit-equations.
  => each window admits exactly 2^w solutions for the d segment:
  the per-signature quotient slack absorbs the window's content.

Measured: b=32, w=8, M=4 — exactly 256 = 2^8 distinct d-segments
satisfy window 0 (CaDiCaL enumeration), including the planted one;
jacsat returned a different valid segment (255 != 31), and window 1's
prefix validator correctly fired on it.

Why the full-width ladder (ecdsa_ladder.py) escapes: mod-n residues in
the shifted terms compress the quotient slack to ~log(b) bits, making
the system overdetermined — and that compression is precisely what
breaks mod-2^w truncation. Compression and truncation are incompatible.
Determination needs either the full-width system or a slack-free
stitch (HNP lattice, Variant B).

Kept as the proof vehicle: encoding consistency (plant checks pass),
offline constant folding with carry-in, prefix validation (a wrong
recovered prefix fails the build loudly, by construction).

  python triangular_ladder.py run B W [F] [M] [SOLVER]
      prints one CSV row per window plus a summary; the loop stops at
      the first MISMATCH (the expected outcome).
  python triangular_ladder.py sweep
      b in {16, 32, 64}, w=16 (subprocesses).

Curves: b <= 20 uses ecdsa_ladder.pick_curve (real prime-order curves,
BSGS-verified). b > 20 uses a synthetic placeholder modulus n: prime-order
search gets exponentially expensive in b (measured: 7 s at b=16, 198 s at
b=20), but the signing equations the attack consumes — s*k - h - r*d =
m*n over the integers — remain exact; only the "n is the group order"
pretense is dropped, and it is flagged in the run output.
"""
import hashlib
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import jacsat  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT, jacsat.__file__

import ecdsa_ladder as L  # noqa: E402  (curve machinery reuse)


# ---------------------------------------------------------------------
# Triangular nonce map: ts(x) = x ^ (x << 3) — output bit t depends
# only on input bits <= t (left shift never moves bits down).
# ---------------------------------------------------------------------
def ts(x, b):
  mask = (1 << b) - 1
  return (x ^ ((x << 3) & mask)) & mask


def ts_pow_mat(i, b):
  """Columns of the GF(2)-linear map d -> k_i: M[j] = ts^i(2^j).
  Column j has no bits below j, so output bit t reads only inputs <= t."""
  cols = []
  for j in range(b):
    x = 1 << j
    for _ in range(i):
      x = ts(x, b)
    cols.append(x)
  return cols


def gen_instance(b, M=4, seed=0):
  """(p, G, n, d, sigs, hs, ks, real_order). b <= 20: real curve with
  verified prime order. b > 20: synthetic placeholder n (see header)."""
  if b <= 20:
    p, G, n = L.pick_curve(b)
    real = True
  else:
    p = ((1 << b) - (1 << (b // 2 + 2))) | 1  # odd: p -= 2 must stay odd
    while not L.is_prime(p):
      p -= 2
    for x in range(1, p):  # x=0 has order 3 on y^2=x^3+7 (3G=O): skip it
      rhs = (x * x * x + 7) % p
      if pow(rhs, (p - 1) // 2, p) == 1:
        G = (x, pow(rhs, (p + 1) // 4, p))
        if L.ec_mul(3, G, p) is not None:
          break
    n = (1 << b) - 1
    while not L.is_prime(n):
      n -= 2
    real = False
  for salt in range(1000):
    d = int.from_bytes(hashlib.sha256(b"tladder|%d|%d" % (b, seed + salt)).digest(), "big") % (n - 1) + 1
    ks, x = [], d
    ok = True
    for _ in range(M):
      x = ts(x, b)
      if x == 0 or x >= n or x in ks or math.gcd(x, n) != 1:
        ok = False
        break
      ks.append(x)
    if not ok:
      continue
    sigs, hs = [], []
    for i, k in enumerate(ks):
      R = L.ec_mul(k, G, p)
      if R is None:  # synthetic n: ord(G) unrelated to n; k*G = O is a bad salt
        ok = False
        break
      r = R[0] % n
      h = int.from_bytes(hashlib.sha256(b"tmsg|%d|%d" % (b, i)).digest(), "big") % n
      s = pow(k, -1, n) * (h + r * d) % n
      if r == 0 or s == 0:
        ok = False
        break
      sigs.append((r, s))
      hs.append(h)
    if ok:
      if real:  # verify against Q = d*G (only meaningful with true order)
        Q = L.ec_mul(d, G, p)
        for (r, s), h in zip(sigs, hs):
          w = pow(s, -1, n)
          assert (L.ec_add(L.ec_mul(h * w % n, G, p), L.ec_mul(r * w % n, Q, p), p)[0] % n) == r
      return p, G, n, d, sigs, hs, ks, real
  raise RuntimeError("no clean key found")


# ---------------------------------------------------------------------
# Windowed CNF builder with build-time constant folding. A wire is
# ('c', bit) or ('v', var-index); gates reduce constants eagerly, so
# recovered-prefix logic emits NOTHING and wrong prefixes fail loudly.
# ---------------------------------------------------------------------
class WCNF:
  def __init__(self):
    self.cls = []
    self.nv = 0

  def var(self):
    v = ('v', self.nv)
    self.nv += 1
    return v

  @staticmethod
  def const(bit):
    return ('c', int(bit))

  @staticmethod
  def val(w):
    return w[1] if w[0] == 'c' else None

  def clamp(self, w, bit):
    if w[0] == 'c':
      assert w[1] == bit, "constant-fold contradiction: prefix wrong"
    else:
      self.cls.append([(w[1], bool(bit))])

  def eq2(self, a, b):
    """a == b: both const -> validate; one const -> clamp; else 2 clauses."""
    va, vb = self.val(a), self.val(b)
    if va is not None and vb is not None:
      assert va == vb, "constant-fold contradiction: prefix wrong"
    elif va is not None:
      self.clamp(b, va)
    elif vb is not None:
      self.clamp(a, vb)
    else:
      self.cls.append([(a[1], False), (b[1], True)])
      self.cls.append([(a[1], True), (b[1], False)])

  def xor2(self, a, b, out):
    """out = a ^ b with folding. Clause convention: literal (v, sgn) is
    satisfied iff x_v == sgn; a clause forbids the all-literals-false
    pattern, i.e. to forbid x_v = bit emit (v, not bit)."""
    va, vb = self.val(a), self.val(b)
    if va is not None and vb is not None:
      self.clamp(out, va ^ vb)
    elif va is not None:
      if va:  # out = NOT b: (out,b) in {(0,1),(1,0)}; forbid (0,0),(1,1)
        self.cls.extend([[(out[1], True), (b[1], True)],
                         [(out[1], False), (b[1], False)]])
      else:  # out = b
        self.eq2(out, b)
    elif vb is not None:
      self.xor2(b, a, out)
    else:
      self.cls.extend([
          [(out[1], False), (a[1], True), (b[1], True)],    # forbids (0,0,1)
          [(out[1], True), (a[1], True), (b[1], False)],    # forbids (0,1,0)
          [(out[1], True), (a[1], False), (b[1], True)],    # forbids (1,0,0)
          [(out[1], False), (a[1], False), (b[1], False)],  # forbids (1,1,1)
      ])

  def and2(self, a, b, out):
    """out = a & b with folding."""
    va, vb = self.val(a), self.val(b)
    if va is not None and vb is not None:
      self.clamp(out, va & vb)
    elif va is not None:
      if va:
        self.eq2(out, b)
      else:
        self.clamp(out, 0)
    elif vb is not None:
      self.and2(b, a, out)
    else:
      self.cls.extend([[(a[1], False), (b[1], False), (out[1], True)],
                       [(a[1], True), (out[1], False)],
                       [(b[1], True), (out[1], False)]])

  def full_adder(self, a, b, cin):
    va, vb, vc = self.val(a), self.val(b), self.val(cin)
    if va is not None and vb is not None and vc is not None:
      return WCNF.const(va ^ vb ^ vc), WCNF.const((va & vb) | (vc & (va ^ vb)))
    t1, s, t2, t3, cout = (self.var() for _ in range(5))
    self.xor2(a, b, t1)
    self.xor2(t1, cin, s)
    self.and2(a, b, t2)
    self.and2(t1, cin, t3)
    v2, v3 = self.val(t2), self.val(t3)
    if v2 is not None and v3 is not None:
      self.clamp(cout, v2 | v3)
    elif v2 is not None:
      if v2:
        self.clamp(cout, 1)
      else:
        self.eq2(cout, t3)
    elif v3 is not None:
      if v3:
        self.clamp(cout, 1)
      else:
        self.eq2(cout, t2)
    else:
      self.cls.extend([[(t2[1], True), (t3[1], True), (cout[1], False)],
                       [(t2[1], False), (cout[1], True)],
                       [(t3[1], False), (cout[1], True)]])
    return s, cout


def const_word(val, W):
  return [WCNF.const((val >> t) & 1) for t in range(W)]


def select_word(cnf, x, const, W):
  """Word equal to `const` where x=1 else 0 (AND with constant). Folds."""
  if cnf.val(x) is not None:
    return const_word(const if cnf.val(x) else 0, W)
  return [x if (const >> t) & 1 else WCNF.const(0) for t in range(W)]


def add(cnf, acc, term, W):
  """Ripple-carry over [0, W); folds wherever both operands are constant.
  Top carry dropped: the window compares mod 2^W."""
  cin = WCNF.const(0)
  out = []
  for t in range(W):
    s, cin = cnf.full_adder(acc[t], term[t], cin)
    out.append(s)
  return out


def build_window(inst, b, f, lo, hi, d_known, t_known, M):
  """CNF for key bits [lo, hi). The window compares, per signature,
      s*k - h - r*d = m*n        (m = (s*k - h - r*d)/n, exact integer)
  mod 2^hi. Raw shifted terms s<<j / r<<j keep downward-triangularity:
  terms j >= hi vanish mod 2^hi. n odd, so m is pinned mod 2^hi — each
  window recovers the next (hi-lo) bits of d AND of every slack m_i.
  d bits [0, lo) and slack bits [0, lo) fold as constants from earlier
  windows (offline, no clauses); k bits < lo are layer-evaluated
  constants; k bits in [lo, hi) are disclosed XOR relations over d
  bits <= t (triangularity). Returns (cnf, dv, tv): dv the new key-bit
  vars, tv the new slack-bit vars (bits [lo, hi) of each m_i)."""
  p, G, n, d, sigs, hs, ks, real = inst
  W = hi  # truncation width: equality mod 2^hi
  cnf = WCNF()
  dv = [cnf.var() for _ in range(hi - lo)]
  dd = [WCNF.const((d_known >> t) & 1) if t < lo else dv[t - lo] for t in range(hi)]

  pairs = [(i, t) for i in range(M) for t in range(b)]
  k_dis = int(round(f * len(pairs)))
  S = sorted({(u * len(pairs)) // k_dis for u in range(k_dis)}) if k_dis else set()
  disclosed = {pairs[u] for u in S}

  tv = []
  for i, ((r, s), h) in enumerate(zip(sigs, hs)):
    cK = [s << j for j in range(hi)]  # raw shifts: %n wrap breaks mod-2^W truncation
    cD = [r << j for j in range(hi)]
    cols = ts_pow_mat(i + 1, b)
    kb = []
    for t in range(hi):
      supp = [j for j in range(b) if (cols[j] >> t) & 1]
      if t < lo:
        par = 0
        for j in supp:  # all support < t < lo: known by triangularity
          par ^= (d_known >> j) & 1
        kb.append(WCNF.const(par))
        continue
      if (i, t) not in disclosed:
        kb.append(cnf.var())  # undisclosed nonce bit: free unknown
        continue
      par = 0
      for j in supp:
        if j < lo:
          par ^= (d_known >> j) & 1
      wire = WCNF.const(par)
      for j in supp:  # chain the in-window support into one wire
        if j >= lo:
          aux = cnf.var()
          cnf.xor2(wire, dd[j], aux)
          wire = aux
      kb.append(wire)

    # fully-constant terms (t, j < lo) fold offline into init words
    ks_c = sum(cK[t] for t in range(lo) if kb[t][1])
    ds_c = sum(cD[t] for t in range(lo) if (d_known >> t) & 1)
    ms_c = sum((n << j) for j in range(lo) if (t_known[i] >> j) & 1)
    accS = const_word((-h + ks_c) % (1 << W), W)
    accT = const_word((ds_c + ms_c) % (1 << W), W)
    tvi = [cnf.var() for _ in range(hi - lo)]
    tv.append(tvi)
    for t in range(lo, hi):  # only var terms pay adder logic
      accS = add(cnf, accS, select_word(cnf, kb[t], cK[t], W), W)
      accT = add(cnf, accT, select_word(cnf, dd[t], cD[t], W), W)
    for j in range(lo, hi):
      accT = add(cnf, accT, select_word(cnf, tvi[j - lo], n << j, W), W)
    for t in range(lo):  # all constant: free validator of the prefix
      assert cnf.val(accS[t]) == cnf.val(accT[t]), "prefix wrong at bit %d" % t
    for t in range(lo, hi):
      cnf.eq2(accS[t], accT[t])
  return cnf, dv, tv


def pack(cls, n):
  return L.pack(cls, n)


def extract(w, var_ids):
  return sum(((w >> v) & 1) << j for j, v in enumerate(var_ids))


def planted_t(inst, b):
  """The slack each windowed signature solves for:
  m_i = (s*k_i - h_i - r_i*d) / n  (exact integer, sign included).
  Window [lo, hi) recovers m_i's bits [lo, hi)."""
  p, G, n, d, sigs, hs, ks, real = inst
  out = []
  for (r, s), h, k in zip(sigs, hs, ks):
    num = s * k - h - r * d
    assert num % n == 0, "slack is not n-divisible"
    out.append(num // n)
  return out


def recover(b, w, f, M, solver):
  inst = gen_instance(b, M)
  p, G, n, d_true, sigs, hs, ks, real = inst
  tp = planted_t(inst, b)
  print("b=%d,w=%d,f=%.2f,M=%d,solver=%s,real_order=%s"
          % (b, w, f, M, solver, real), flush=True)
  d_rec, t_rec, total = 0, [0] * M, 0.0
  ok = True
  for lo in range(0, b, w):
    hi = min(lo + w, b)
    cnf, dv, tv = build_window(inst, b, f, lo, hi, d_rec, t_rec, M)
    pos, neg, all_c, nv = pack(cnf.cls, cnf.nv)
    if f == 1.0:  # plant check: prefix + true slacks must satisfy the window
      known = (1 << (hi - lo)) - 1
      vals = (d_true >> lo) & known
      for i, tvi in enumerate(tv):
        for j, v in enumerate(tvi):
          known |= 1 << v[1]
          if (tp[i] >> (lo + j)) & 1:
            vals |= 1 << v[1]
      out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
      assert out is not None and out[2] == 0, "planted prefix fails window encoding"
    t0 = time.perf_counter()
    if solver == "jacsat":
      w_sol = jacsat.solve(pos, neg, all_c, nv)
      dt = time.perf_counter() - t0
    else:
      from pysat.solvers import Cadical195
      with Cadical195(bootstrap_with=[[(v + 1) if s else -(v + 1) for v, s in c] for c in cnf.cls]) as s_:
        sat = s_.solve()
        dt = time.perf_counter() - t0
        model = s_.get_model() if sat else []
        w_sol = 0
        for j, v in enumerate(model):
          if v > 0:
            w_sol |= 1 << j
    seg = extract(w_sol, [v[1] for v in dv])
    want = (d_true >> lo) & ((1 << (hi - lo)) - 1)
    match = seg == want
    ok = ok and match
    for i, tvi in enumerate(tv):
      t_rec[i] |= extract(w_sol, [v[1] for v in tvi]) << lo
    d_rec |= seg << lo
    total += dt
    print("window=[%d,%d),vars=%d,clauses=%d,seg=%s,sec=%.3f"
          % (lo, hi, nv, len(cnf.cls),
             "OK" if match else "MISMATCH(%d!=%d)" % (seg, want), dt),
          flush=True)
    if not match:  # underdetermined window: stop (expected; see header)
      break
  print("SUMMARY,b=%d,w=%d,f=%.2f,solver=%s,d_match=%s,total_sec=%.3f"
          % (b, w, f, solver, d_rec == d_true and ok, total), flush=True)


def sweep():
  for b in (16, 32, 64):
    try:
      r = subprocess.run(
          [sys.executable, os.path.abspath(__file__), "run", str(b), "16"],
          capture_output=True, text=True, timeout=900)
      print(r.stdout.strip(), flush=True)
    except subprocess.TimeoutExpired:
      print("b=%d TIMEOUT(900s)" % b, flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 3 and sys.argv[1] == "run":
    b, w = int(sys.argv[2]), int(sys.argv[3])
    f = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    M = int(sys.argv[5]) if len(sys.argv) > 5 else 4
    solver = sys.argv[6] if len(sys.argv) > 6 else "jacsat"
    recover(b, w, f, M, solver)
  else:
    sweep()
