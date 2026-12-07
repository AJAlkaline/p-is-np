#!/usr/bin/env python3
"""ab_extvar.py — extension variables (bounded variable addition, BVA) as an
ER-flavored preprocessing pass for jacsat.

The idea (Manthey-Heule-Biere 2012, "Automated Reencoding of Boolean
Formulas"): introduce t <-> (la OR lb) for the literal pair whose
co-occurrence across clauses gives positive gain (occurrences - 3
definition clauses), rewrite those clauses with t, repeat under a
budget. Soundness is structural: extension definitions preserve
satisfiability in both directions (any satisfying assignment of the
original extends uniquely to the extension vars; any satisfying
assignment of the extension restricts to the original). UNSAT verdicts
on extended formulas are cross-checked against CaDiCaL; SAT witnesses
are restricted to the original variables and re-verified against the
ORIGINAL clauses.

Cells (control vs BVA; jacsat is deterministic; stats hook gives nodes):
  A. rand3 phase-transition UNSAT growth curve, n = 60..150 — a family
     with proven exponential resolution lower bounds (Chvatal-Szemeredi
     1988). The signal, if any: a bent node-growth curve.
  B. ECDSA ladder b=8 / b=12, f=1.0 — regression control against the
     blowup.py baseline (expect exactly 155 nodes @ b=8, 1249 @ b=12
     in the control cells).

  python ab_extvar.py
"""
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "synthetictest"))
sys.path.insert(0, HERE)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import gen_rand3, pack, dimacs_cls
from pysat.solvers import Cadical195

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == HERE


# ---------------------------------------------------------------------
# BVA: bounded variable addition on clause lists [(var, sign), ...]
# ---------------------------------------------------------------------
def _lid(l):
  v, s = l
  return 2 * v + (1 if s else 0)


def _lit(i):
  return (i >> 1, bool(i & 1))


def _neg(l):
  v, s = l
  return (v, not s)


def bva(cls, n, budget, min_gain=1):
  """Greedy BVA. Returns (cls2, n2, added, bva_sec)."""
  t0 = time.perf_counter()
  cls = [tuple(sorted(set(c))) for c in cls]
  cls = [c for c in cls if not any(_neg(l) in set(c) for l in c)]
  cls = list(dict.fromkeys(cls))
  added = 0
  for _ in range(budget):
    # occurrence masks per literal id
    occ = [0] * (2 * n)
    for ci, c in enumerate(cls):
      bit = 1 << ci
      for l in c:
        occ[_lid(l)] |= bit
    # pair counts (canonical by literal id)
    cnt = Counter()
    for c in cls:
      ids = [_lid(l) for l in c]
      for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
          a, b = ids[i], ids[j]
          cnt[(a, b) if a < b else (b, a)] += 1
    if not cnt:
      break
    (a, b), k = cnt.most_common(1)[0]
    if k - 3 < min_gain:
      break
    la, lb = _lit(a), _lit(b)
    t = n
    n += 1
    added += 1
    co = occ[a] & occ[b]
    out = []
    for ci, c in enumerate(cls):
      if (co >> ci) & 1:
        c = tuple(x for x in c if _lid(x) not in (a, b)) + ((t, True),)
        out.append(tuple(sorted(set(c))))
      else:
        out.append(c)
    # definition of t <-> (la OR lb)
    out.append((_neg(la), (t, True)))
    out.append((_neg(lb), (t, True)))
    out.append((la, lb, (t, False)))
    cls = list(dict.fromkeys(out))
  return cls, n, added, time.perf_counter() - t0


# ---------------------------------------------------------------------
# one cell: solve cls with/without BVA, verify, print CSV row
# ---------------------------------------------------------------------
def cadical_verdict(cls):
  with Cadical195(bootstrap_with=dimacs_cls(cls)) as s:
    return s.solve()


def cell(family, param, cls, n, budget):
  pos0, neg0, all_c0, n0 = pack(cls, n)
  # control
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos0, neg0, all_c0, n0, stats=st)
  dt0 = time.perf_counter() - t0
  v0 = w is not None
  ok0 = (not v0) or jacsat.sat_mask(pos0, neg0, w & ((1 << n0) - 1), n0) == all_c0
  print("cell,%s,%s,control,vars=%d,clauses=%d,ext=0,bva_sec=0.000,"
        "nodes=%d,sec=%.3f,verdict=%s,ok=%s"
        % (family, param, n0, len(cls), st["nodes"], dt0,
           "SAT" if v0 else "UNSAT", ok0), flush=True)
  # BVA variant
  cls2, n2, added, bsec = bva(cls, n, budget)
  pos, neg, all_c, n2 = pack(cls2, n2)
  st2 = {}
  t0 = time.perf_counter()
  w2 = jacsat.solve(pos, neg, all_c, n2, stats=st2)
  dt = time.perf_counter() - t0
  v2 = w2 is not None
  agree = v2 == cadical_verdict(cls2)  # CaDiCaL on the EXTENDED formula
  ok2 = agree and ((not v2) or jacsat.sat_mask(
      pos0, neg0, w2 & ((1 << n0) - 1), n0) == all_c0)
  print("cell,%s,%s,bva,vars=%d,clauses=%d,ext=%d,bva_sec=%.2f,"
        "nodes=%d,sec=%.3f,verdict=%s,ok=%s"
        % (family, param, n2, len(cls2), added, bsec, st2["nodes"], dt,
           "SAT" if v2 else "UNSAT", ok2), flush=True)


# ---------------------------------------------------------------------
# A. rand3 phase-transition UNSAT growth curve (CaDiCaL-filtered seeds)
# ---------------------------------------------------------------------
print("# A. rand3 UNSAT growth curve (resolution-exponential family)",
      flush=True)
for nv in (60, 80, 100, 120, 150):
  for seed in range(100):
    cls, n = gen_rand3(nv, seed)
    if not cadical_verdict(cls):
      break
  else:
    continue
  cell("rand3unsat", "n%d_s%d" % (nv, seed), cls, n, budget=400)

# ---------------------------------------------------------------------
# B. ECDSA ladder regression control vs BVA
# ---------------------------------------------------------------------
print("# B. ECDSA ladder (control must reproduce blowup.py nodes)",
      flush=True)
import ecdsa_ladder as L

for b in (8, 12):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cell("ecdsa", "b%d" % b, cnf.cls, cnf.nv, budget=150)
