#!/usr/bin/env python3
"""ab_tmap.py — A/B: triangular vs full-mixing nonce map, same d, same
curve, same hashes, same disclosed-pair indices. Only the map differs.

Single-instance cells (triangular_full.py) showed triangular SLOWER at
b=12 f=1.0 (296 s vs full-mixing's 103.7 s anchor), but those cells
used different planted d values. This harness holds everything
map-independent fixed and runs both maps per seed.

  python ab_tmap.py B SEED [SOLVER]   # two rows (ts, xs) per cell
"""
import hashlib
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import jacsat  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

import ecdsa_ladder as L  # noqa: E402
import triangular_ladder as T  # noqa: E402

MAPS = {"ts": T.ts_pow_mat, "xs": L.xs_pow_mat}
CHAIN = {"ts": T.ts, "xs": L.xs}


def gen_d(b, seed):
  p, G, n = L.pick_curve(b)
  for salt in range(2000):
    d = int.from_bytes(hashlib.sha256(b"abtmap|%d|%d|%d" % (b, seed, salt)).digest(), "big") % (n - 1) + 1
    kss = {}
    ok = True
    for name, fn in CHAIN.items():
      ks, x = [], d
      for _ in range(L.M_SIGS):
        x = fn(x, b)
        if x == 0 or x >= n or x in ks or math.gcd(x, n) != 1:
          ok = False
          break
        ks.append(x)
      if not ok:
        break
      kss[name] = ks
    if not ok:
      continue
    hs = [int.from_bytes(hashlib.sha256(b"abmsg|%d|%d|%d" % (b, seed, i)).digest(), "big") % n for i in range(L.M_SIGS)]
    out = {}
    for name in MAPS:
      sigs = []
      for i, k in enumerate(kss[name]):
        R = L.ec_mul(k, G, p)
        if R is None:
          ok = False
          break
        r = R[0] % n
        s = pow(k, -1, n) * (hs[i] + r * d) % n
        if r == 0 or s == 0:
          ok = False
          break
        sigs.append((r, s))
      if not ok:
        break
      out[name] = (p, G, n, d, sigs, hs, kss[name])
    if ok:
      return out
  raise RuntimeError("no clean key found")


def build_with(name, b, f, inst):
  orig = L.xs_pow_mat
  L.xs_pow_mat = MAPS[name]
  try:
    return L.build(b, f, inst)
  finally:
    L.xs_pow_mat = orig


def cell(b, seed, name, f, solver):
  insts = gen_d(b, seed)
  inst = insts[name]
  cnf, dv = build_with(name, b, f, inst)
  p, G, n, d_true, sigs, hs, ks = inst
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  known = (1 << (b + L.M_SIGS * b)) - 1
  vals = d_true
  for i, k in enumerate(ks):
    vals |= k << (b + i * b)
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None and out[2] == 0, "planted (d, k) fails its own encoding"
  t0 = time.perf_counter()
  if solver == "jacsat":
    w = jacsat.solve(pos, neg, all_c, nv)
    el = time.perf_counter() - t0
    got = None if w is None else L.extract_d_jacsat(w, b)
  else:
    from pysat.solvers import Cadical195
    with Cadical195(bootstrap_with=[[(v + 1) if s else -(v + 1) for v, s in c] for c in cnf.cls]) as s_:
      sat = s_.solve()
      el = time.perf_counter() - t0
      got = None
      if sat:
        got = sum((1 << j) for j in range(b) if s_.get_model()[j] > 0)
  print("ab,b=%d,seed=%d,map=%s,f=%.2f,solver=%s,vars=%d,clauses=%d,sec=%.3f,d_match=%s"
        % (b, seed, name, f, solver, cnf.nv, len(cnf.cls), el,
           got == d_true if got is not None else "-"), flush=True)


if __name__ == "__main__":
  b, seed = int(sys.argv[1]), int(sys.argv[2])
  solver = sys.argv[3] if len(sys.argv) > 3 else "jacsat"
  for name in ("ts", "xs"):
    cell(b, seed, name, 1.0, solver)
