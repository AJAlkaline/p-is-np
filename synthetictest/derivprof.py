#!/usr/bin/env python3
"""derivprof.py — the derivation profile: for each key bit, WHEN in the
search does it become known, and by WHOM — a guess or the fixpoint?

coremap showed search decides only the low half of d and propagation
derives the rest; this probe draws the cascade directly. At every
branch node BRANCH_HOOK (inert: returns 0, node counts asserted against
the 155/1249 baselines) snapshots which d-bits sit in `known`;
DECIDE_HOOK marks the bits the search actually branched on.

Per d-bit we report: decided or never-decided (=> purely derived), the
node index of first-known as a fraction of the tree, the depth of
first-known, and in what fraction of branch nodes the bit was known.
If propagation really flows LSB->MSB through the carry chains, the
first-known fractions should climb with bit position.

  python synthetictest/derivprof.py [b=8] [b2=12]
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
from calibrate import pack  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

WANT_NODES = {8: 155, 12: 1249}


def profile(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  pos, neg, all_c, n = pack(cnf.cls, cnf.nv)
  dmask = sum(1 << v for v in dv)

  # root state: bits known before any search get node index 0
  eqs = jacsat.recover_xors(pos, neg, all_c.bit_count())
  known0, _, _ = jacsat.propagate(pos, neg, all_c, n, eqs, 0, 0)

  first = {}        # bit -> first branch-node index where known
  firstd = {}       # bit -> depth at first-known
  seen_ct = [0] * b  # branch nodes where bit was known
  decided = set()
  recs = []

  def on_branch(free, known, vals, unsat, depth, ctx):
    idx = len(recs)
    recs.append(1)
    kd = known & dmask
    t = kd
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      j = dv.index(v)
      if j not in first:
        first[j] = idx
        firstd[j] = depth
      seen_ct[j] += 1
      t &= t - 1
    return 0

  jacsat.BRANCH_HOOK = on_branch
  jacsat.DECIDE_HOOK = lambda bv, depth: decided.add(bv)
  st = {}
  try:
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n, stats=st)
    el = time.perf_counter() - t0
  finally:
    jacsat.BRANCH_HOOK = None
    jacsat.DECIDE_HOOK = None
  assert w is not None and L.extract_d_jacsat(w, b) == inst[3]
  if b in WANT_NODES:
    assert st["nodes"] == WANT_NODES[b], "hooks not inert!"

  nb = len(recs)
  root_bits = [j for j in range(b) if (known0 >> dv[j]) & 1]
  print("derivprof b=%d: %d nodes, %d branch nodes, %.1fs"
      % (b, st["nodes"], nb, el))
  print("root-forced d-bits: %s" % (root_bits or "none"))
  print("bit | how      | first-known node | depth | known-in-nodes")
  for j in range(b):
    v = dv[j]
    if (known0 >> v) & 1:
      print("d%-3d| root     | 0.000            |     0 | %.2f"
          % (j, seen_ct[j] / nb))
    else:
      how = "decided" if v in decided else "derived"
      frac = first.get(j, nb) / nb
      print("d%-3d| %-8s | %.3f            | %5d | %.2f"
          % (j, how, frac, firstd.get(j, -1), seen_ct[j] / nb))
  hi = [j for j in range(b) if j >= b // 2 and j in first]
  lo = [j for j in range(b) if j < b // 2 and j in first]
  if hi and lo:
    print("mean first-known fraction: low half %.3f, high half %.3f"
        % (sum(first[j] for j in lo) / len(lo) / nb,
           sum(first[j] for j in hi) / len(hi) / nb))
  ndec = sum(1 for j in range(b) if dv[j] in decided)
  print("d-bits decided: %d, derived: %d, root: %d"
      % (ndec, b - ndec - len(root_bits), len(root_bits)))
  print(flush=True)


def main():
  bs = [int(x) for x in sys.argv[1:]] or [8]
  for b in bs:
    profile(b)


if __name__ == "__main__":
  main()
