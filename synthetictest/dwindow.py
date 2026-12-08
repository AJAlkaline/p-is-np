#!/usr/bin/env python3
"""dwindow.py — the residual-window cell: plant all but 4 bits of d as
constants (unit clauses) and solve only the window.

Two directions, run together:

  mode "low"   plant d[w..b) at their TRUE values, leave d[0..w) free.
               The instance is literally "the b-bit ECDSA circuit as a
               function of the key's low w bits" — derivprof's cascade
               region, the part search actually has to guess.
  mode "high"  plant d[0..b-w), leave d[b-w..b) free. The mirror: the
               part derivprof showed is normally DERIVED once the low
               cascade is known — here the low bits are known from the
               start, so the question is whether the high bits fall to
               propagation without any search at all.

Each cell runs twice: default leaf_vars=16 (a <=16-free-var node is
truth-tabled on the spot, so a 4-bit window measures pure setup) and
leaf_vars=0 (the residual tree shape is visible: bounded by
2^(w+1)-1 = 31 for w=4).

Context: prefix_cliff showed a WRONG high guess at level k costs
exactly 2^(b-k+1)-1 nodes to refute. This cell is the complementary
measurement — what a CORRECT plant buys. The asymmetry between the two
directions is the LSB->MSB cascade made visible.

  python synthetictest/dwindow.py          # b=8 and b=16, both modes
  python synthetictest/dwindow.py 12 6     # b=12 with a 6-bit window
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


def window(b, w, mode):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  d_true = inst[3]
  if mode == "low":
    planted = range(w, b)        # high bits constant, low w free
  else:
    planted = range(0, b - w)    # low bits constant, high w free
  cls = cnf.cls + [[(dv[j], bool((d_true >> j) & 1))] for j in planted]
  for leaf_vars in (16, 0):
    st = {}
    t0 = time.perf_counter()
    sol = jacsat.solve(*L.pack(cls, cnf.nv), stats=st,
                       leaf_vars=leaf_vars)
    dt = time.perf_counter() - t0
    ok = sol is not None and L.extract_d_jacsat(sol, b) == d_true
    print("b=%-2d w=%d %-4s leaf=%-2d: nodes=%-5d %6.2fs  key_ok=%s"
          % (b, w, mode, leaf_vars, st["nodes"], dt, ok), flush=True)
    assert ok


def main():
  args = [int(x) for x in sys.argv[1:]]
  cells = [(args[0], args[1])] if args else [(8, 4), (16, 4)]
  for b, w in cells:
    for mode in ("low", "high"):
      window(b, w, mode)


if __name__ == "__main__":
  main()
