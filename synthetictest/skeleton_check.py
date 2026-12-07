#!/usr/bin/env python3
"""skeleton_check.py — does the GF(2) lift see exactly the linear
skeleton the encoder emits?

ecdsa_ladder's CNF builder logs every linear fact it creates
(cnf.lin_rows: XOR-gate relations, xor3 chains, clamps, equality
links). jacsat's recover_xors + xor_basis independently recovers the
linear subsystem from the raw clause columns. Three ranks settle the
coverage question (augmented rows [mask | rhs] over GF(2)):

  r_emit            rank of what the encoder emitted
  r_rec             rank of what the lift recovered
  r_both            rank of the union

  r_both == r_rec  =>  the lift sees ALL emitted linear facts (complete)
  r_rec  >  r_emit =>  the lift finds MORE than emitted (merged
                       consequences — consolidation working as intended)
  r_both >  r_rec  =>  the lift MISSES emitted facts (a gap — bug bait)

  python synthetictest/skeleton_check.py [b=8] [b2=12]
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def rank(rows, n):
  """GF(2) rank of affine rows (mask, rhs) via the augmented bit n."""
  aug = [mk | (int(c) << n) for mk, c in rows]
  return len(jacsat.rref(aug, n + 1))


def check(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  pos, neg, all_c, n = L.pack(cnf.cls, cnf.nv)
  emitted = list(cnf.lin_rows)
  recovered = list(jacsat.recover_xors(pos, neg, all_c.bit_count()))
  r_emit = rank(emitted, n)
  r_rec = rank(recovered, n)
  r_both = rank(emitted + recovered, n)
  verdict = ("COMPLETE" if r_both == r_rec else "GAP: lift misses %d emitted dims" % (r_both - r_rec))
  extra = r_rec - r_emit
  print("b=%d: emitted=%d rows (rank %d), recovered=%d rows (rank %d), "
        "union rank %d -> %s%s"
        % (b, len(emitted), r_emit, len(recovered), r_rec, r_both,
           verdict, "; lift adds %d consolidated dims" % extra
           if extra > 0 and r_both == r_rec else ""), flush=True)


def main():
  for b in ([int(x) for x in sys.argv[1:]] or [8, 12]):
    check(b)


if __name__ == "__main__":
  main()
