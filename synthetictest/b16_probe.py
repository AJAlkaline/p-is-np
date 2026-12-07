#!/usr/bin/env python3
"""b16_probe.py — the b=16 ECDSA cell with the shipped solver.

blowup.py's decomposition estimated ~10-12k nodes at b16 (node growth
~1.7x/bit: 155 at b8, 1249 at b12) against ~85-100 ms/node — i.e. the
900s sweep wall is a node-count wall, not a per-node-cost wall. This
script measures the actual cell: instance size, node count, seconds,
d_match. DECIDE_HOOK doubles as a heartbeat (prints every 500 branch
points) — pure instrumentation, the search is unaffected.

  python synthetictest/b16_probe.py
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


def main():
  b = 16
  t0 = time.perf_counter()
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  print("b16: vars=%d clauses=%d (build %.1fs)"
      % (cnf.nv, len(cnf.cls), time.perf_counter() - t0), flush=True)

  beats = [0]

  def heartbeat(bv, depth):
    beats[0] += 1
    if beats[0] % 500 == 0:
      print("  ... %d branch points, depth=%d, %.0fs elapsed"
          % (beats[0], depth, time.perf_counter() - t0), flush=True)

  jacsat.DECIDE_HOOK = heartbeat
  st = {}
  try:
    w = jacsat.solve(*pack(cnf.cls, cnf.nv), stats=st)
  finally:
    jacsat.DECIDE_HOOK = None
  dt = time.perf_counter() - t0
  d_match = w is not None and L.extract_d_jacsat(w, b) == inst[3]
  print("b16,f=1.0,jacsat,nodes=%d,branch_points=%d,max_depth=%d,"
      "sec=%.1f,ms_per_node=%.0f,d_match=%s"
      % (st["nodes"], beats[0], st["max_depth"], dt,
         1000.0 * dt / max(1, st["nodes"]), d_match), flush=True)


if __name__ == "__main__":
  main()
