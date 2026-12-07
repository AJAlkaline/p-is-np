#!/usr/bin/env python3
"""dupcheck.py — is the clause set itself carrying dead weight?

jacsat's per-node cost scales with the clause-mask WIDTH m (every
bitwise pass touches m/64 words), so any sound clause-set consolidation
shaves every operation downstream. Two cheaply measurable candidates,
both sound to remove:

  tautology   clause holds both v and ~v: pos[v] & neg[v] != 0.
              Always satisfied; deleting changes nothing.
  duplicate   identical literal multiset; one copy suffices.

(Subsumption and equivalence folding were already probed and killed:
see the verdict registry.)

  python synthetictest/dupcheck.py ecdsa 8
  python synthetictest/dupcheck.py rand3 100 0
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

from calibrate import pack, gen_rand3


def check(cls, n, label):
  pos, neg, all_c, _ = pack(cls, n)
  m = len(cls)
  t0 = time.perf_counter()
  taut = 0
  for v in range(n):
    taut |= pos[v] & neg[v]
  n_taut = taut.bit_count()
  seen = {}
  dups = 0
  for c, clause in enumerate(cls):
    key = frozenset(clause)
    if key in seen:
      dups += 1
    else:
      seen[key] = c
  print("%s: vars=%d clauses=%d  tautologies=%d  exact_duplicates=%d"
      "  (%.2f%% removable)  [%.2fs]"
      % (label, n, m, n_taut, dups,
         100.0 * max(0, n_taut - 0) / m if m else 0.0,
         time.perf_counter() - t0), flush=True)
  # removable fraction counts each clause once: tautological OR duplicate
  dead = taut
  # duplicate ids are not directly the frozenset index; recount via masks:
  print("  (m-width reduction if removed: %d -> %d bits, %.1f%%)"
      % (m, m - n_taut - dups, 100.0 * (n_taut + dups) / m), flush=True)


def main():
  fam = sys.argv[1] if len(sys.argv) > 1 else "ecdsa"
  if fam == "ecdsa":
    import ecdsa_ladder as L
    b = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    inst = L.gen_instance(b)
    cnf, dv = L.build(b, 1.0, inst)
    check(list(cnf.cls), cnf.nv, "ecdsa_b%d" % b)
  else:
    nv = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    cls, nv = gen_rand3(nv, seed)
    check(cls, nv, "rand3_n%d_s%d" % (nv, seed))


if __name__ == "__main__":
  main()
