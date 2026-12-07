#!/usr/bin/env python3
"""blowup.py — decompose jacsat's ECDSA blowup into nodes x per-node
cost. Runs jacsat.solve with the stats hook on the same instance
families as the ladder anchors and prints the decomposition.

  python blowup.py          # cells: b=8 xs, b=12 xs, b=12 ts
"""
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
import ab_tmap as AB  # noqa: E402


def cell(label, cnf, b, d_true):
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, nv, stats=st)
  dt = time.perf_counter() - t0
  got = None if w is None else L.extract_d_jacsat(w, b)
  print("label=%s,clauses=%d,vars=%d,nodes=%d,max_depth=%d,newton=%d,leaf=%d,"
        "sec=%.3f,ms_per_node=%.3f,d_match=%s"
        % (label, len(cnf.cls), cnf.nv, st['nodes'], st['max_depth'],
           st['newton_calls'], st['leaf_calls'], dt,
           1e3 * dt / max(st['nodes'], 1),
           got == d_true if got is not None else "-"), flush=True)


def main():
  inst = L.gen_instance(8)  # full-mixing xs, same anchor as the ladder cells
  cnf, dv = L.build(8, 1.0, inst)
  cell("b8_xs", cnf, 8, inst[3])
  inst = L.gen_instance(12)
  cnf, dv = L.build(12, 1.0, inst)
  cell("b12_xs", cnf, 12, inst[3])
  insts = AB.gen_d(12, 0)  # triangular ts, same-d A/B instance
  cnf, dv = AB.build_with("ts", 12, 1.0, insts["ts"])
  cell("b12_ts", cnf, 12, insts["ts"][3])


if __name__ == "__main__":
  main()
