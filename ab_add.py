#!/usr/bin/env python3
"""ab_add.py — redundant-ADDITION A/B (quadcollapse.augment).

Substitution mode (ab_quad.py) halved the instance but the tree grew
back 1.8-2.3x: relabeling destroyed the branch-order landscape. This
variant keeps every original clause and variable and ADDS the closure's
narrow derived facts (units, equivalences, weight-3 XOR cosets) as
extra clauses — 2628 constants + 741 equivalences + 224 XORs at b8,
all sound consequences, exact-deduped.

Cells (jacsat deterministic; control = no augmentation):
  1. rand3 n=100 UNSAT sanity: empty closure basis -> no-op (7247).
  2-3. ECDSA b=8 / b=12, f=1.0: control must reproduce the blowup.py
     baselines exactly (155 / 1249 nodes).
Verification: witness sat_mask against the ORIGINAL clause list;
recovered d against the plant.

  python ab_add.py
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
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(*pack(cls, n), stats=st)
  return w, st, time.perf_counter() - t0


# --- 1. rand3 no-op sanity ---------------------------------------------------
cls, n = gen_rand3(100, 0)
if jacsat.solve(*pack(cls, n)) is not None:
  print("rand3 seed0 SAT — pick another seed", flush=True)
else:
  w, st, dt = solve_timed(cls, n)
  print("cell,rand3unsat,n100,control,nodes=%d,sec=%.3f (want 7247)"
      % (st["nodes"], dt), flush=True)
  basis, core, qc = QC.collapse(n, [], [])
  cls2, ast = QC.augment(cls, n, basis)
  w2, st2, dt2 = solve_timed(cls2, n)
  print("cell,rand3unsat,n100,add,nodes=%d,sec=%.3f,added=%d"
      " (nodes must match control)"
      % (st2["nodes"], dt2, len(cls2) - len(cls)), flush=True)
  assert w2 is None and st2["nodes"] == st["nodes"], "no-op sanity FAILED"

# --- 2-3. ECDSA ladder -------------------------------------------------------
for b in (8, 12):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cls, n = cnf.cls, cnf.nv
  d_true = inst[3]

  w, st, dt = solve_timed(cls, n)
  got = L.extract_d_jacsat(w, b) if w is not None else None
  print("cell,ecdsa,b%d,control,vars=%d,clauses=%d,nodes=%d,sec=%.3f,"
        "d_match=%s" % (b, n, len(cls), st["nodes"], dt, got == d_true),
        flush=True)

  t0 = time.perf_counter()
  basis, core, qc = QC.collapse(n, cnf.lin_rows, cnf.quads)
  cls2, ast = QC.augment(cls, n, basis)
  dta = time.perf_counter() - t0
  w2, st2, dt2 = solve_timed(cls2, n)
  ok = got2 = False
  if w2 is not None:
    pos, neg, all_c, _ = pack(cls, n)
    ok = jacsat.sat_mask(pos, neg, w2, n) == all_c
    got2 = L.extract_d_jacsat(w2, b) == d_true
  print("cell,ecdsa,b%d,add,units=%d,equivs=%d,xors=%d,dup=%d,"
        "clauses=%d->%d,augment_sec=%.2f,nodes=%d,sec=%.3f,"
        "witness_ok=%s,d_match=%s"
        % (b, ast["units"], ast["equivs"], ast["xors"], ast["dup"],
           len(cls), len(cls2), dta, st2["nodes"], dt2, ok, got2),
        flush=True)
