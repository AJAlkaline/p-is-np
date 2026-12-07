#!/usr/bin/env python3
"""ab_circnewton.py — circuit-Jacobian branch-vote A/B (circprobe).

VERDICT: KILLED by measurement. The exact chain-rule Jacobian is cheap
(~14 ms/node at b8) and sound (d_match=True everywhere), but as branch
guidance it is ANTI-informative on ECDSA gate CNFs:

  control                     155 nodes   15.1s
  ungated votes, all depths   exploded (>8x wall-clock, killed at 110s)
  frontier votes, all depths 3603 nodes   64.5s  (23x)
  frontier votes, depth<=6     574 nodes   18.7s  (3.7x)
  ungated votes, root only     155 nodes   14.0s  (no-op: root boost is
                                                  3138/6572 bits = noise)

Mechanism: jacsat propagates to a fixpoint, so every gate determined by
known vars is already satisfied — remaining "violations" live on free
wires whose values are placeholder phase bits. Voting from phase-induced
violations chases phantom signal, and chained sensitivities point at
upstream primary vars whose unit-propagation pressure is near zero —
exactly wrong for DPLL, which progresses by cascading the frontier. The
clause-level volume sample wins because it targets REAL unsatisfied
clauses. Boolean-difference sensitivity != propagation pressure.

Cells below reproduce the key rows (jacsat deterministic):
  1. rand3 n=100 UNSAT sanity: hook over EMPTY records is a no-op (7247).
  2. ECDSA b=8 control (must be 155 nodes).
  3. ECDSA b=8, frontier votes depth<=6 (the least-bad variant: 574).
The full variant matrix lives in synthetictest/circprobe_sweep.py.

  python ab_circnewton.py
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
import circprobe as CP

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == HERE


def solve_timed(cls, n):
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(*pack(cls, n), stats=st)
  return w, st, time.perf_counter() - t0


def run_cell(tag, cls, n):
  w, st, dt = solve_timed(cls, n)
  print("cell,%s,control,nodes=%d,sec=%.3f" % (tag, st["nodes"], dt),
      flush=True)
  return w


# --- 1. rand3 no-op sanity ---------------------------------------------------
cls, n = gen_rand3(100, 0)
if jacsat.solve(*pack(cls, n)) is not None:
  print("rand3 seed0 SAT — pick another seed", flush=True)
else:
  w, st, dt = solve_timed(cls, n)
  print("cell,rand3unsat,n100,control,nodes=%d,sec=%.3f (want 7247)"
      % (st["nodes"], dt), flush=True)
  hook, hst = CP.make_hook(n, [], [])
  jacsat.BRANCH_HOOK = hook
  try:
    w2, st2, dt2 = solve_timed(cls, n)
  finally:
    jacsat.BRANCH_HOOK = None
  print("cell,rand3unsat,n100,circnewton,nodes=%d,sec=%.3f,hook_calls=%d,"
      "hook_ms=%.0f,boosts=%d (nodes must match control)"
      % (st2["nodes"], dt2, hst["calls"], hst["ms"], hst["boosts"]),
      flush=True)
  assert w2 is None and st2["nodes"] == st["nodes"], "no-op sanity FAILED"

# --- 2. ECDSA b8: control vs least-bad variant -------------------------------
b = 8
inst = L.gen_instance(b)
cnf, dv = L.build(b, 1.0, inst)
cls, n = cnf.cls, cnf.nv
d_true = inst[3]

w = run_cell("ecdsa-b%d" % b, cls, n)
got = L.extract_d_jacsat(w, b) if w is not None else None
print("check,ecdsa-b%d,control,d_match=%s (want 155 nodes)" % (b, got == d_true),
    flush=True)

hook, hst = CP.make_hook(n, cnf.lin_rows, cnf.quads, max_depth=6,
                         frontier=True)
jacsat.BRANCH_HOOK = hook
try:
  w2, st2, dt2 = solve_timed(cls, n)
finally:
  jacsat.BRANCH_HOOK = None
got2 = L.extract_d_jacsat(w2, b) if w2 is not None else None
print("cell,ecdsa-b%d,circnewton-f1-d6,nodes=%d,sec=%.3f,hook_calls=%d,"
    "hook_ms=%.0f,boosts=%d,d_match=%s (KILLED: 3.7x nodes)"
    % (b, st2["nodes"], dt2, hst["calls"], hst["ms"], hst["boosts"],
       got2 == d_true), flush=True)
