#!/usr/bin/env python3
"""pubkey_union.py — the full verifier circuit: does constraining d over
BOTH Q = dG (curve arithmetic mod p) AND the ECDSA signature equations
(arithmetic mod n) shrink the search tree vs either circuit alone?

The pubkey half is the lab's first actual EC scalar-multiplication
circuit: double-and-add in Jacobian coordinates (a=0, so doubling is
8 field mults; mixed add with the constant G is 9), field arithmetic
mod p built from ripple adders/subtractors and AND-array multipliers
with restoring-division reduction. The scalar trick: instead of d
(variable top-bit position, point-at-infinity hazard), the circuit
computes (2^b + d)*G starting unconditionally from G — e = 2^b + d has
bit b always set and low bits exactly d's bits — then subtracts the
constant C = 2^b*G. Affine assertion without inversion: X = xQ*Z^2,
Y = yQ*Z^3.

Degenerate mid-chain states (prefix*G in {O, +/-G}, E = -C) are
rejected at generation time by prefix simulation (gen_valid).

Solver note: this circuit is FAT (~150k vars / ~800k clauses at b=8),
so the cells run with use_xor=0 — the recoverable XOR basis would be
O(rows x n) beyond feasibility, and every cell gets the same config so
the comparison stays fair. The sig-only f=1.0 baseline with the full
GF(2) layer remains the 155-node b8 control measured elsewhere.

Cells (mode): pk    = pubkey circuit only (d uniquely determined by
                      dlog injectivity — the determination side)
              u0    = pubkey + signature equations, f=0.0 (nonces free)
              u1    = pubkey + signature equations, f=1.0 (XS layer
                      fully disclosed — max constraint density)

VERDICT (2026-12-07): KILLED BY THE REPRESENTATION WALL before any
solve cell ran. The field ops are validated (exhaustive vs Python
arithmetic at p=13 through actual BCP), but the b=7 pubkey circuit is
251,216 vars / 792,908 clauses, and jacsat's column-major bigint
encoding stores per-variable clause masks up to the variable's highest
clause index: measured 24.91 GB for pos+neg at b=7 (2 * sum_v
top(v)/8), so pack() swaps to death. The union question (does a
second, algebraically different representation of d shrink the tree?)
needs >= 7 bits of dynamic range, and 7 bits already exceeds the
representation. Lean encodings only: the sig-equation family stays
feasible because r is a public constant (no EC circuit). The file is
kept as a working circuit builder — the plant/selftest modes run, the
solve cells need a sparse-clause solver backend (or CaDiCaL) instead
of jacsat's column core.

  python pubkey_union.py            # all three cells at b=8
  python pubkey_union.py 8 pk       # one cell
  python pubkey_union.py 7 selftest # field-op + circuit validation
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


# ---------------------------------------------------------------------
# Gate-level helpers (words are LSB-first lists of var ids)
# ---------------------------------------------------------------------
def consts(cnf):
  if not hasattr(cnf, "_c0"):
    cnf._c0 = cnf.var()
    cnf.clamp(cnf._c0, 0)
    cnf._c1 = cnf.var()
    cnf.clamp(cnf._c1, 1)
  return cnf._c0, cnf._c1


def pad(cnf, w, W):
  c0, _ = consts(cnf)
  return list(w) + [c0] * (W - len(w))


def cword(cnf, val, W):
  return cnf.const_word(val, W)


def not1(cnf, a):
  o = cnf.var()
  cnf.cls.append([(a, True), (o, True)])    # a v o
  cnf.cls.append([(a, False), (o, False)])  # ~a v ~o
  cnf.lin_rows.append(((1 << a) | (1 << o), 1))
  return o


def or2(cnf, a, b):
  o = cnf.var()
  cnf.cls.append([(a, True), (b, True), (o, False)])   # o -> a v b
  cnf.cls.append([(a, False), (o, True)])              # a -> o
  cnf.cls.append([(b, False), (o, True)])              # b -> o
  return o


def xor2(cnf, a, b):
  o = cnf.var()
  cnf.gate_xor(a, b, o)
  return o


def and2(cnf, a, b):
  o = cnf.var()
  cnf.gate_and(a, b, o)
  return o


def mux(cnf, s, x, y):
  """out = x if s else y, via y ^ (s & (x ^ y))."""
  return xor2(cnf, y, and2(cnf, s, xor2(cnf, x, y)))


def full_sub(cnf, a, b, bin_):
  """diff = a ^ b ^ bin (fresh var, xor3-constrained); bout = maj(~a, b, bin)."""
  t = cnf.var()
  cnf.xor3(a, b, t, 0)     # t = a ^ b
  d = cnf.var()
  cnf.xor3(t, bin_, d, 0)  # d = a ^ b ^ bin
  na = not1(cnf, a)
  bout = or2(cnf, or2(cnf, and2(cnf, na, b), and2(cnf, na, bin_)),
             and2(cnf, b, bin_))
  return d, bout


def addw(cnf, a, b, W):
  c0, _ = consts(cnf)
  a, b = pad(cnf, a, W), pad(cnf, b, W)
  cin = c0
  out = []
  for t in range(W):
    s, cin = cnf.full_adder(a[t], b[t], cin)
    out.append(s)
  return out, cin


def subw(cnf, a, b, W):
  c0, _ = consts(cnf)
  a, b = pad(cnf, a, W), pad(cnf, b, W)
  bin_ = c0
  out = []
  for t in range(W):
    d, bin_ = full_sub(cnf, a[t], b[t], bin_)
    out.append(d)
  return out, bin_


def eq_word(cnf, a, b, W):
  a, b = pad(cnf, a, W), pad(cnf, b, W)
  for t in range(W):
    cnf.cls.append([(a[t], False), (b[t], True)])
    cnf.cls.append([(a[t], True), (b[t], False)])
    cnf.lin_rows.append(((1 << a[t]) | (1 << b[t]), 0))


# ---------------------------------------------------------------------
# Field arithmetic mod p (B-bit words, values < p unless noted)
# ---------------------------------------------------------------------
def add_mod(cnf, a, b, p, B):
  s, carry = addw(cnf, a, b, B)
  s1 = s + [carry]
  d, bor = subw(cnf, s1, cword(cnf, p, B + 1), B + 1)
  return [mux(cnf, bor, s1[t], d[t]) for t in range(B)]  # bor -> s < p


def sub_mod(cnf, a, b, p, B):
  d, bor = subw(cnf, a, b, B)
  s, _ = addw(cnf, d, cword(cnf, p, B), B)  # a-b+p < p: low B bits exact
  return [mux(cnf, bor, s[t], d[t]) for t in range(B)]


def mul_raw(cnf, a, b, B):
  """Schoolbook AND-array; sum at width 2B (product < 2^2B, no overflow)."""
  acc = cword(cnf, 0, 2 * B)
  for j in range(B):
    pp = [and2(cnf, a[t], b[j]) for t in range(B)]
    term = [consts(cnf)[0]] * j + pp + [consts(cnf)[0]] * (2 * B - B - j)
    acc, _ = addw(cnf, acc, term, 2 * B)
  return acc


def reduce_mod(cnf, x, p, B):
  """Restoring division: rem < p*2^(i+1) invariant, cond-subtract p<<i."""
  W = len(x)
  rem = list(x)
  for i in range(W - B - 1, -1, -1):
    w = B + i + 1
    rem = rem[:w]
    d, bor = subw(cnf, rem, cword(cnf, p << i, w), w)
    rem = [mux(cnf, bor, rem[t], d[t]) for t in range(w)]
  return pad(cnf, rem, B)[:B]


def mul_mod(cnf, a, b, p, B):
  return reduce_mod(cnf, mul_raw(cnf, a, b, B), p, B)


def sq_mod(cnf, a, p, B):
  return mul_mod(cnf, a, a, p, B)


def const_mul_mod(cnf, c, a, p, B):
  """c*a mod p with c a Python constant: selected plain adds at width
  B+4 (sum < B*p <= 2^(B+4) for B <= 16), then ONE reduction — cheaper
  than a full add_mod per term."""
  c %= p
  W = B + 4
  acc = cword(cnf, 0, W)
  for j in range(B):
    term = cnf.select_word(a[j], (c << j) % p, B)
    acc, _ = addw(cnf, acc, term, W)
  return reduce_mod(cnf, acc, p, B)


# ---------------------------------------------------------------------
# Jacobian point ops on y^2 = x^3 + 7 (a = 0)
# ---------------------------------------------------------------------
def pdbl(cnf, X, Y, Z, p, B):
  """dbl-2001-b: al=3X^2, be=X*Y^2, g=Y^2, de=Z^2;
  X3 = al^2 - 8be, Y3 = al(4be - X3) - 8g^2, Z3 = (Y+Z)^2 - g - de."""
  g = sq_mod(cnf, Y, p, B)
  be = mul_mod(cnf, X, g, p, B)
  al = const_mul_mod(cnf, 3, sq_mod(cnf, X, p, B), p, B)
  de = sq_mod(cnf, Z, p, B)
  X3 = sub_mod(cnf, sq_mod(cnf, al, p, B), const_mul_mod(cnf, 8, be, p, B), p, B)
  Z3 = sub_mod(cnf, sub_mod(cnf, sq_mod(cnf, add_mod(cnf, Y, Z, p, B), p, B),
                            g, p, B), de, p, B)
  Y3 = sub_mod(cnf,
               mul_mod(cnf, al,
                       sub_mod(cnf, const_mul_mod(cnf, 4, be, p, B), X3, p, B),
                       p, B),
               const_mul_mod(cnf, 8, sq_mod(cnf, g, p, B), p, B), p, B)
  return X3, Y3, Z3


def padd_c(cnf, X, Y, Z, C, p, B):
  """Mixed add with constant affine point C=(cx,cy) (Z2=1). Degenerate
  iff the accumulator is +/-C (H=0) — excluded by prefix rejection."""
  cx, cy = C
  Z2 = sq_mod(cnf, Z, p, B)
  U2 = const_mul_mod(cnf, cx, Z2, p, B)
  Z3w = mul_mod(cnf, Z2, Z, p, B)
  S2 = const_mul_mod(cnf, cy, Z3w, p, B)
  H = sub_mod(cnf, U2, X, p, B)
  R = sub_mod(cnf, S2, Y, p, B)
  H2 = sq_mod(cnf, H, p, B)
  H3 = mul_mod(cnf, H2, H, p, B)
  XH2 = mul_mod(cnf, X, H2, p, B)
  X3 = sub_mod(cnf, sub_mod(cnf, sq_mod(cnf, R, p, B), H3, p, B),
               const_mul_mod(cnf, 2, XH2, p, B), p, B)
  Y3 = sub_mod(cnf, mul_mod(cnf, R, sub_mod(cnf, XH2, X3, p, B), p, B),
               mul_mod(cnf, Y, H3, p, B), p, B)
  Z3 = mul_mod(cnf, Z, H, p, B)
  return X3, Y3, Z3


def pmux(cnf, s, S, P, B):
  return tuple([mux(cnf, s, S[k][t], P[k][t]) for t in range(B)]
               for k in range(3))


# ---------------------------------------------------------------------
# The pubkey circuit: acc = (2^b + d)*G by double-and-add from G,
# then subtract C = 2^b*G, assert affine equality with Q = (qx, qy).
# ---------------------------------------------------------------------
def pubkey_circuit(cnf, dv, G, Q, p, B):
  acc = (cword(cnf, G[0], B), cword(cnf, G[1], B), cword(cnf, 1, B))
  for j in range(B - 1, -1, -1):
    acc = pdbl(cnf, acc[0], acc[1], acc[2], p, B)
    S = padd_c(cnf, acc[0], acc[1], acc[2], G, p, B)
    acc = pmux(cnf, dv[j], S, acc, B)
  C = L.ec_mul(1 << B, G, p)
  Cneg = (C[0], (-C[1]) % p)
  acc = padd_c(cnf, acc[0], acc[1], acc[2], Cneg, p, B)
  Z2 = sq_mod(cnf, acc[2], p, B)
  eq_word(cnf, acc[0], const_mul_mod(cnf, Q[0], Z2, p, B), B)
  Z3 = mul_mod(cnf, Z2, acc[2], p, B)
  eq_word(cnf, acc[1], const_mul_mod(cnf, Q[1], Z3, p, B), B)


def prefix_ok(d, b, n):
  """Simulate the double-and-add prefix scalar; reject degenerate chains:
  accumulator O (prefix == 0 mod n), or acc = +/-G exactly when a
  constant add of G is selected (H=0 in the mixed-add formulas), or the
  final subtraction hits E = -C (d == -2^(b+1) mod n)."""
  P = 1
  for j in range(b - 1, -1, -1):
    P *= 2
    if P % n == 0:
      return False
    if (d >> j) & 1:
      if P % n in (1, n - 1):
        return False
      P += 1
      if P % n == 0:
        return False
  return d % n != (-(1 << (b + 1))) % n


def gen_valid(b):
  for seed in range(200):
    inst = L.gen_instance(b, seed)
    if prefix_ok(inst[3], b, inst[2]):
      return inst, seed
  raise RuntimeError("no degeneracy-free key found")


# ---------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------
def cell(b, mode):
  t0 = time.perf_counter()
  inst, seed = gen_valid(b)
  p, G, n, d_true, sigs, hs, ks = inst
  cnf = L.CNF()
  dv = [cnf.var() for _ in range(b)]
  Q = L.ec_mul(d_true, G, p)
  pubkey_circuit(cnf, dv, G, (Q[0], Q[1]), p, b)
  kv = tv = None
  if mode != "pk":
    f = 1.0 if mode == "u1" else 0.0
    cnf, dv2 = L.build(b, f, inst, cnf=cnf, dv=dv)
    assert dv2 is dv
    kv, tv = cnf.kv, cnf.tv
  bt = time.perf_counter() - t0

  # Plant check: fix d (and the true nonce/slack words for union cells);
  # BCP must flow forward through every chain to zero unsatisfied clauses.
  t1 = time.perf_counter()
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  known = (1 << b) - 1
  vals = d_true
  if kv is not None:
    tb = len(tv[0])
    for i, k in enumerate(ks):
      known |= ((1 << b) - 1) << (kv[i][0])
      vals |= k << kv[i][0]
      (r, s), h = sigs[i], hs[i]
      cK = [(s << j) % n for j in range(b)]
      cD = [(r << j) % n for j in range(b)]
      tval = ((b + 1) * n - h + sum(cK[j] for j in range(b) if (k >> j) & 1)
              - sum(cD[j] for j in range(b) if (d_true >> j) & 1))
      assert tval % n == 0 and 0 <= tval // n < (1 << tb)
      tval //= n
      known |= ((1 << tb) - 1) << (tv[i][0])
      vals |= tval << tv[i][0]
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None and out[2] == 0, "plant fails its own encoding"
  pt = time.perf_counter() - t1

  t2 = time.perf_counter()
  st = {}
  w = jacsat.solve(pos, neg, all_c, nv, stats=st, use_xor=False)
  st_time = time.perf_counter() - t2
  got = None if w is None else L.extract_d_jacsat(w, b)
  if w is not None:  # full witness verification, not just the d-bits
    assert all(any((w >> v) & 1 == int(sgn) for v, sgn in c)
               for c in cnf.cls), "witness fails clause check"
  print("b=%d,mode=%s,seed=%d,vars=%d,clauses=%d,build=%.1fs,plant=%.1fs,"
        "result=%s,nodes=%d,solve=%.1fs,d_match=%s,pred_0.305x2^b=%.1f"
        % (b, mode, seed, cnf.nv, len(cnf.cls), bt, pt,
           "SAT" if got is not None else "UNSAT", st.get("nodes", -1),
           st_time, got == d_true if got is not None else "-",
           0.305 * (1 << b)), flush=True)


def selftest():
  """Exhaustive validation of the field ops at tiny width, then a full
  scalar-mul plant at b=7 read back against Python EC arithmetic.
  Catches formula/sign errors before the expensive solve cells."""
  p, B = 13, 4
  for op in ("add", "sub", "mul"):
    for a in range(p):
      for b_ in range(p):
        cnf = L.CNF()
        aw, bw = cword(cnf, a, B), cword(cnf, b_, B)
        r = {"add": add_mod, "sub": sub_mod,
             "mul": lambda c, x, y, q, W: mul_mod(c, x, y, q, W)
             }[op](cnf, aw, bw, p, B)
        pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
        out = jacsat.propagate(pos, neg, all_c, nv, [], 0, 0)
        assert out is not None and out[2] == 0
        got = sum(((out[1] >> v) & 1) << t for t, v in enumerate(r))
        want = {"add": (a + b_) % p, "sub": (a - b_) % p,
                "mul": (a * b_) % p}[op]
        assert got == want, (op, a, b_, got, want)
  print("selftest: add/sub/mul exhaustive at p=13: PASS", flush=True)

  # b=7 pubkey-only plant: no sigs needed, so a bare (curve, d) suffices
  # (the ladder's gen_instance needs 4 valid XS nonces, impossible at b=7)
  p, G, n = L.pick_curve(7)
  d = None
  for cand in range(1, n):
    if prefix_ok(cand, 7, n):
      d = cand
      break
  assert d is not None
  cnf = L.CNF()
  dv = [cnf.var() for _ in range(7)]
  Q = L.ec_mul(d, G, p)
  pubkey_circuit(cnf, dv, G, (Q[0], Q[1]), p, 7)
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  out = jacsat.propagate(pos, neg, all_c, nv, [], (1 << 7) - 1, d)
  assert out is not None and out[2] == 0, "b=7 plant violates the circuit"
  print("selftest: b=7 pubkey plant (d=%d, Q=(%d,%d), vars=%d, "
        "clauses=%d): PASS" % (d, Q[0], Q[1], cnf.nv, len(cnf.cls)),
        flush=True)

  # and the wrong key must not survive the same circuit
  st = {}
  w = jacsat.solve(pos, neg, all_c, nv, stats=st, use_xor=False)
  got = None if w is None else L.extract_d_jacsat(w, 7)
  print("selftest: b=7 solve: nodes=%d d=%s (true %d) match=%s"
        % (st.get("nodes", -1), got, d, got == d), flush=True)
  assert got == d


def main():
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 8
  mode = sys.argv[2] if len(sys.argv) > 2 else "all"
  if mode == "selftest":
    selftest()
    return
  for m in (("pk", "u0", "u1") if mode == "all" else (mode,)):
    cell(b, m)


if __name__ == "__main__":
  main()
