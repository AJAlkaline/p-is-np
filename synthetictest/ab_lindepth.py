#!/usr/bin/env python3
"""ab_lindepth.py — how deep should full GF(2) re-elimination run?

_linear_step_ (substitute the assignment into the consolidated XOR
basis, re-eliminate, fire what surfaces) is strictly stronger than the
lazy per-row basis scan used below the root: it catches forced units
that only appear after rows cancel each other. It was priced out of
deep nodes (~0.2-1s/node in pure Python); the numpy rref reprices it.
LIN_DEPTH=D runs the full step at every node of depth < D.

Question: does the extra forcing shrink the tree enough to pay for
itself? Node counts and wall per depth cap.

  python synthetictest/ab_lindepth.py 8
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
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 8
  depths = [int(x) for x in sys.argv[2:]] or [1, 2, 3, 4, 6]
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  args = pack(cnf.cls, cnf.nv)
  print("b%d: vars=%d clauses=%d" % (b, cnf.nv, len(cnf.cls)), flush=True)
  for D in depths:
    jacsat.LIN_DEPTH = D
    st = {}
    t0 = time.perf_counter()
    w = jacsat.solve(*args, stats=st)
    dt = time.perf_counter() - t0
    ok = w is not None and L.extract_d_jacsat(w, b) == inst[3]
    print("LIN_DEPTH=%-4s nodes=%-6d sec=%7.2f ms/node=%6.1f d_match=%s"
          % (D, st["nodes"], dt, 1e3 * dt / max(1, st["nodes"]), ok),
          flush=True)
  jacsat.LIN_DEPTH = 1


if __name__ == "__main__":
  main()
