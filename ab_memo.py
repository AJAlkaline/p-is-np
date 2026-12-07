#!/usr/bin/env python3
"""ab_memo.py — nogood-cache A/B (jacsat MEMO / MEMO_FORCE flags).

Hypothesis (from the CaDiCaL decomposition, cdcl_decompose.py): what
separates CDCL from jacsat at b16 is search-time caching of recurring
dead patterns. Two monotone cache forms, both without clause appending,
plane invalidation, or backjumping:

  MEMO        — veto-only: a node whose assignment CONTAINS a cached
                dead pattern retreats chronologically. MEASURED DEAD:
                0 hits on rand3 (2571 entries) / b8 (73) / b12 (621) —
                dead patterns never recur as completed assignments.
  MEMO_FORCE  — adds almost-match forcing: an entry with exactly one
                unmatched bit forces it away from the dead value (the
                asserting-unit half of learning, from the side table).

Cells (jacsat deterministic):
  1. rand3 n=100 UNSAT, all configs: verdict must stay UNSAT.
  2-3. ECDSA b=8 / b=12, f=1.0: control must reproduce 155 / 1249 nodes.
Verification: witness sat_mask + d_match against the plant on SAT cells.

  python ab_memo.py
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

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == HERE

CONFIGS = [("control", False, False), ("memo", True, False),
           ("memo+force", True, True)]


def solve_cfg(cls, n, memo, force):
  jacsat.MEMO = memo
  jacsat.MEMO_FORCE = force
  st = {}
  try:
    t0 = time.perf_counter()
    w = jacsat.solve(*pack(cls, n), stats=st)
    dt = time.perf_counter() - t0
  finally:
    jacsat.MEMO = False
    jacsat.MEMO_FORCE = False
  return w, st, dt


def report(tag, st, dt):
  print("cell,%s,nodes=%d,sec=%.3f,memo_learned=%d,memo_hits=%d,"
      "memo_forced=%d" % (tag, st["nodes"], dt, st["memo_learned"],
                          st["memo_hits"], st["memo_forced"]), flush=True)


# --- 1. rand3 soundness --------------------------------------------------------
cls, n = gen_rand3(100, 0)
for name, memo, force in CONFIGS:
  w, st, dt = solve_cfg(cls, n, memo, force)
  assert w is None, "%s turned UNSAT into SAT — UNSOUND" % name
  if name == "control":
    assert st["nodes"] == 7247, "control drifted: %d" % st["nodes"]
  report("rand3unsat,n100,%s" % name, st, dt)

# --- 2-3. ECDSA ladder ---------------------------------------------------------
for b in (8, 12):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cls, n = cnf.cls, cnf.nv
  d_true = inst[3]
  pos, neg, all_c, _ = pack(cls, n)
  for name, memo, force in CONFIGS:
    w, st, dt = solve_cfg(cls, n, memo, force)
    ok = w2ok = w is not None
    if ok:
      ok = jacsat.sat_mask(pos, neg, w, n) == all_c
    dm = ok and L.extract_d_jacsat(w, b) == d_true
    report("ecdsa,b%d,%s" % (b, name), st, dt)
    print("check,ecdsa,b%d,%s,witness_ok=%s,d_match=%s" % (b, name, ok, dm),
        flush=True)
    if name == "control":
      assert st["nodes"] == (155 if b == 8 else 1249), "baseline drift"
