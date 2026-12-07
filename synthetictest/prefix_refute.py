#!/usr/bin/env python3
"""prefix_refute.py — the third cell of the plant/branch picture: what
does it cost to refute a WRONG high-half key prefix?

plant_probe:  TRUE high bits planted  -> tree prunes 2x/bit (lifting works
              when you already know the answer).
carryfirst:   high bits guessed first -> 2.2x-5.5x WORSE (wrong high
              guesses survive deep; refutation flows LSB->MSB).
this probe:   WRONG high bits planted -> instance is UNSAT; the solver
              must exhaust the prefix's whole subtree. Nodes-to-refute vs
              the 155/1249/19985 full-solve baselines is the price of a
              wrong lift — e.g. inserting the b8 key as the top bits of
              b16, which (independent instances) is wrong w.p. 1 - 2^-8.

Mode "flip" plants the true high half with its lowest planted bit
flipped (a minimal-error wrong prefix); mode "cross" (b=16) literally
plants gen_instance(8)'s key into the top 8 bits.

  python synthetictest/prefix_refute.py            # flip at b=8, b=12
  python synthetictest/prefix_refute.py 16 cross   # the literal b8->b16 lift
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

FULL_SOLVE = {8: 155, 12: 1249, 16: 19985}  # measured node counts, f=1.0


def refute(b, mode="flip"):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  d_true = inst[3]
  if mode == "cross":
    assert b == 16, "cross plants the 8-bit key into b=16's top half"
    wrong_hi = L.gen_instance(8)[3]
  else:
    wrong_hi = (d_true >> (b // 2)) ^ 1  # minimal error: flip one bit
  bits = [(dv[j], (wrong_hi >> (j - b // 2)) & 1) for j in range(b // 2, b)]
  cls = cnf.cls + [[(v, bool(bit))] for v, bit in bits]
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(*L.pack(cls, cnf.nv), stats=st)
  dt = time.perf_counter() - t0
  assert w is None, "a wrong prefix must refute to UNSAT"
  base = FULL_SOLVE.get(b)
  ratio = " (full solve = %d nodes; refute/full = %.2f)" % (
      base, st["nodes"] / base) if base else ""
  print("b=%d,mode=%s: wrong high-%d prefix refuted UNSAT in %d nodes, "
        "%.1fs%s" % (b, mode, b // 2, st["nodes"], dt, ratio), flush=True)


def main():
  if len(sys.argv) > 1:
    refute(int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "flip")
  else:
    for b in (8, 12):
      refute(b)


if __name__ == "__main__":
  main()
