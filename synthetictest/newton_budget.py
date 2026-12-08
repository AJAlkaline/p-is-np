#!/usr/bin/env python3
"""newton_budget.py — NEWTON_ACT_BUDGET sweep on the ecdsa ladder.

Gate under test (jacsat.py newton()): a probe whose Jacobian-touched
clause count exceeds NEWTON_ACT_BUDGET is refused up front. History:
one oversized root probe ate ~80% of the pre-cap ecdsa8 solve and
failed; the 512 cap shipped because sub-cap probes still earned
(12.4s with vs 15.4s without). Open question: does a wider cap let the
root probe fire at any width — and does it change the tree?

Cells: budget in {512 (current), 1024, 1536, uncapped} x b in {8,12,16},
ecdsa f=1.0 sigs=4 (the canonical ladder cells: 155 / 1249 / 19985
nodes). jacsat is deterministic: node counts are exact A/B; wall times
are indicative (cells may run under background contention).

  python synthetictest/newton_budget.py 8 12   # fast cells
  python synthetictest/newton_budget.py 16     # ~2h, background

VERDICT (2026-12-07): the budget never changes the tree. Node-identical
at every budget at b8 (155), b12 (1249), and b16 (19,985 at 512 and
1024 before the sweep was killed under contention; the 1536/uncapped
b16 cells are unrun but 8/8 completed cells are identical). At b8 the
uncapped arm costs +1.1s — the root probe runs and FAILS to find an
improving step, exactly the pre-cap profile. newton_calls=1 in every
cell: the probe fires once at the root and is refused or futile at
depth. The cap is pure wall-clock insurance; 512 stays.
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

UNCAPPED = 1 << 62


def cell(b, budget):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  pos, neg, all_c, n = L.pack(cnf.cls, cnf.nv)
  jacsat.NEWTON_ACT_BUDGET = budget
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, n, stats=st)
  dt = time.perf_counter() - t0
  got = None if w is None else L.extract_d_jacsat(w, b)
  print("b=%d,budget=%s: nodes=%d sec=%.1f newton_calls=%d d_match=%s"
          % (b, "uncap" if budget == UNCAPPED else budget,
             st["nodes"], dt, st["newton_calls"],
             got == inst[3] if got is not None else "-"), flush=True)


def main():
  bs = [int(x) for x in sys.argv[1:]] or [8, 12]
  for b in bs:
    for budget in (512, 1024, 1536, UNCAPPED):
      cell(b, budget)


if __name__ == "__main__":
  main()
