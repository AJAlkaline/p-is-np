#!/usr/bin/env python3
"""classhook_sweep.py — branch-candidate class restriction A/B.

coremap.py measured the b12 tree spending 83% of decisions re-guessing
nonce bits; the naive fix (rank by consolidated-basis row count) is dead
on arrival — measured: RREF consolidation makes every primary unknown a
pivot (lev == 1 for all d/k/t bits; no separation). The question that
survives: does restricting branch candidates to a CLASS of primary
unknowns change the tree? This script tests it directly via BRANCH_HOOK:
while any candidate-class var is free, branch only within the class;
otherwise no opinion (hook returns 0, control behavior resumes).

  python synthetictest/classhook_sweep.py b classes...

    b        — ladder size (8 or 12)
    classes  — any of: d (key bits), k (nonce bits), t (quotients)

One CSV line per class: bX,classY,nodes,sec,d_match. Control baselines:
b8 = 155 nodes, b12 = 1249 nodes (f=1.0, seed 0).
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import pack
import ecdsa_ladder as L

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def make_class_hook(varset_mask):
  """BRANCH_HOOK restricting candidates to varset while it has free bits."""

  def hook(free, known, vals, unsat, depth, ctx):
    return free & varset_mask

  return hook


def main():
  b = int(sys.argv[1])
  M, tb = L.M_SIGS, (2 * b + 2).bit_length()
  ranges = {
      "d": (0, b),
      "k": (b, b + M * b),
      "t": (b + M * b, b + M * b + M * tb),
  }
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  packed = pack(cnf.cls, cnf.nv)
  d_true = inst[3]
  for cls_name in sys.argv[2:]:
    mask = 0
    for name in cls_name:  # e.g. "dk" = d + k
      lo, hi = ranges[name]
      mask |= ((1 << (hi - lo)) - 1) << lo
    jacsat.BRANCH_HOOK = make_class_hook(mask)
    st = {}
    try:
      t0 = time.perf_counter()
      w = jacsat.solve(*packed, stats=st)
      dt = time.perf_counter() - t0
    finally:
      jacsat.BRANCH_HOOK = None
    d_match = w is not None and L.extract_d_jacsat(w, b) == d_true
    print("b%d,class-%s,nodes=%d,sec=%.3f,d_match=%s"
          % (b, cls_name, st["nodes"], dt, d_match), flush=True)


if __name__ == "__main__":
  main()
