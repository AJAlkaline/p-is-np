#!/usr/bin/env python3
"""circprobe_sweep.py — one circprobe variant on one ECDSA size.

  python synthetictest/circprobe_sweep.py b frontier max_depth

    b          — ladder size (8 or 12)
    frontier   — 0/1: vote only on constraints touching a known var
    max_depth  — -1 for all depths, else vote only at depth <= max_depth

Prints one CSV line: variant,nodes,sec,hook_calls,hook_ms,boosts,d_match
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
import circprobe as CP

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def main():
  b = int(sys.argv[1])
  frontier = bool(int(sys.argv[2]))
  max_depth = None if int(sys.argv[3]) < 0 else int(sys.argv[3])
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  hook, hst = CP.make_hook(cnf.nv, cnf.lin_rows, cnf.quads,
                           max_depth=max_depth, frontier=frontier)
  jacsat.BRANCH_HOOK = hook
  st = {}
  try:
    t0 = time.perf_counter()
    w = jacsat.solve(*pack(cnf.cls, cnf.nv), stats=st)
    dt = time.perf_counter() - t0
  finally:
    jacsat.BRANCH_HOOK = None
  d_match = w is not None and L.extract_d_jacsat(w, b) == inst[3]
  print("variant,b%d,f%d,d%s,nodes=%d,sec=%.3f,hook_calls=%d,hook_ms=%.0f,"
        "boosts=%d,d_match=%s"
        % (b, int(frontier), max_depth if max_depth is not None else -1,
           st["nodes"], dt, hst["calls"], hst["ms"], hst["boosts"], d_match),
        flush=True)


if __name__ == "__main__":
  main()
