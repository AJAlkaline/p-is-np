#!/usr/bin/env python3
"""ab_quad.py — encoder-driven quad-collapse preprocessing A/B.

Cells (control vs quad-collapsed; jacsat deterministic, stats hook for
nodes):
  1. rand3 n=100 UNSAT sanity: empty gate tables, must be a no-op
     (identical node count).
  2-3. ECDSA b=8 / b=12, f=1.0: control must reproduce the blowup.py
     baselines exactly (155 / 1249 nodes). The collapse cells report
     the irreducible nonlinear core (surviving gates), residual
     vars/clauses, nodes and time.
Verification: the lifted witness is re-checked against the ORIGINAL
formula (sat_mask) and the recovered d against the plant.

  python ab_quad.py
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "synthetictest"))
sys.path.insert(0, HERE)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import gen_rand3, pack
import ecdsa_ladder as L
import quadcollapse as QC

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == HERE


def solve_timed(cls, n):
  pos, neg, all_c, n = pack(cls, n)
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, n, stats=st)
  return w, st, time.perf_counter() - t0, (pos, neg, all_c)


# --- 1. rand3 no-op sanity ---------------------------------------------------
cls, n = gen_rand3(100, 0)
if jacsat.solve(*pack(cls, n)) is not None:
  print("rand3 seed0 SAT — pick another seed", flush=True)
else:
  w, st, dt, _ = solve_timed(cls, n)
  print("cell,rand3unsat,n100,control,vars=%d,clauses=%d,nodes=%d,sec=%.3f"
        % (n, len(cls), st["nodes"], dt), flush=True)
  basis, core, qc = QC.collapse(n, [], [])          # no gates: no-op
  uf, consts = QC.extract(basis, n)
  cls2, n2, _ = QC.simplify(cls, n, uf, consts)
  w2, st2, dt2, _ = solve_timed(cls2, n2)
  print("cell,rand3unsat,n100,quad,vars=%d,clauses=%d,nodes=%d,sec=%.3f"
        " (must match control)" % (n2, len(cls2), st2["nodes"], dt2),
        flush=True)

# --- 2-3. ECDSA ladder -------------------------------------------------------
import ecdsa_ladder  # noqa: F401  (imported as L above; silence reorder)

for b in (8, 12):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cls, n = cnf.cls, cnf.nv
  d_true = inst[3]

  w, st, dt, (pos, neg, all_c) = solve_timed(cls, n)
  got = L.extract_d_jacsat(w, b) if w is not None else None
  print("cell,ecdsa,b%d,control,vars=%d,clauses=%d,nodes=%d,sec=%.3f,"
        "d_match=%s" % (b, n, len(cls), st["nodes"], dt, got == d_true),
        flush=True)

  t0 = time.perf_counter()
  basis, core, qc = QC.collapse(n, cnf.lin_rows, cnf.quads)
  dtc = time.perf_counter() - t0
  uf, consts = QC.extract(basis, n)
  simp = QC.simplify(cls, n, uf, consts)
  if simp is None:
    print("cell,ecdsa,b%d,quad,UNSAT-AT-ROOT (unexpected!)" % b, flush=True)
    continue
  cls2, n2, pinfo = simp
  w2, st2, dt2, _ = solve_timed(cls2, n2)
  ok = d2 = False
  if w2 is not None:
    w_lift = QC.lift(w2, n, pinfo)
    ok = jacsat.sat_mask(pos, neg, w_lift, n) == all_c
    d2 = L.extract_d_jacsat(w_lift, b) == d_true
  print("cell,ecdsa,b%d,quad,lin=%d,quads=%d,rounds=%d,collapses=%d,"
        "merges=%d,consts=%d,equivs=%d,core_quads=%d,vars=%d->%d,"
        "clauses=%d->%d,collapse_sec=%.2f,nodes=%d,sec=%.3f,"
        "witness_ok=%s,d_match=%s"
        % (b, qc["lin"], len(cnf.quads), qc["rounds"], qc["collapses"],
           qc["merges"], len(consts), sum(1 for r in basis.rows.values()
           if r[0].bit_count() == 2), len(core), n, n2, len(cls), len(cls2),
           dtc, st2["nodes"], dt2, ok, d2), flush=True)
