#!/usr/bin/env python3
"""rref_dims.py — who calls rref, with what dimensions, and what for?

profile_nodes.py showed 2 rref calls eating 54% of the b8 wall. rref
eliminates O(rows^2) over n-bit rows, so cost = rows^2 * n/64 word-ops.
This wrapper logs every call (caller, rows, n, seconds) to see whether
the cost is the root XOR-basis consolidation (setup, amortizable) or
the root linear_step re-elimination (recurs per restart).

  python synthetictest/rref_dims.py 8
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
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  pos, neg, all_c, n = pack(cnf.cls, cnf.nv)
  print("b%d: n=%d m=%d" % (b, n, all_c.bit_count()), flush=True)

  real_rref = jacsat.rref
  def timed_rref(rows, ncols):
    import traceback
    caller = traceback.extract_stack(limit=3)[-3].name
    t0 = time.perf_counter()
    out = real_rref(rows, ncols)
    print("rref: caller=%s rows=%d n=%d sec=%.2f"
          % (caller, len(rows), ncols, time.perf_counter() - t0),
          flush=True)
    return out
  jacsat.rref = timed_rref

  real_basis = jacsat.xor_basis
  def timed_basis(eqs, nv):
    t0 = time.perf_counter()
    out = real_basis(eqs, nv)
    if out is not None:
      print("xor_basis: eqs_in=%d rows_out=%d sec=%.2f"
            % (len(eqs), len(out[0]), time.perf_counter() - t0),
            flush=True)
    return out
  jacsat.xor_basis = timed_basis

  t0 = time.perf_counter()
  st = {}
  w = jacsat.solve(pos, neg, all_c, n, stats=st)
  print("nodes=%d sec=%.1f d_match=%s"
      % (st["nodes"], time.perf_counter() - t0,
         w is not None and L.extract_d_jacsat(w, b) == inst[3]),
      flush=True)


if __name__ == "__main__":
  main()
