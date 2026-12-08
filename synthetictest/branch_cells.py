#!/usr/bin/env python3
"""branch_cells.py — branch-heuristic A/B cells inside jacsat's monotone
design (no learning, no clause appending).

The question (user, 2026-12-07): are there branch-selection algorithms
that reach the satisfying leaf faster without traversing the whole tree?
The measured dead ends so far: PURE_JW (removed, 46x loss on rand150),
WalkSAT raw + GF(2)-flat (killed, walksat.py), Newton budget widening
(node-identical, newton_budget.py). Two untested cells that fit the
design ship behind flags here:

  chb   : conflict-history branching, learning-free (jacsat.CHB). Bump
          act[v] for conflict-clause vars (decision stack for GF(2)/leaf
          contradictions), halve all activities every 256 conflicts,
          branch on max activity over the sample candidate set. The CDCL
          ordering heuristic without the clause database.
  lookN : failed-literal probing at depth < N (jacsat.LOOKAHEAD_DEPTH,
          march-style). Probe both polarities of the top-32 volume
          candidates with warm-clone propagates: a dead polarity forces
          the opposite value; both dead = conflict at this node;
          survivors ranked by product of known-bit gains.

Baselines (flags off, byte-identical path): ecdsa b8 = 155 nodes /
~4.6s, b12 = 1249 / ~56s, rand3 n100 s0 = 7247 (UNSAT) / ~1.5s.

  python synthetictest/branch_cells.py        # b8 cells + rand3 control
  python synthetictest/branch_cells.py 12     # b12 cells
  python synthetictest/branch_cells.py 16 chb look1_k32   # b16, arms only

VERDICT (2026-12-07): KILLED for the ECDSA family; a real but modest
win on random UNSAT only. Nodes (ok=True everywhere):

  family      cell        base    chb     look1   look2
  rand3 s0    UNSAT       7247    3385    7247    -
  rand3 s1    UNSAT       6017    2605    -       -
  rand3 s2    UNSAT       8009    4237    -       -
  ecdsa b8 s0 SAT          155      88      78      78 (3 forced at root)
  ecdsa b8 s100 SAT         20      43      -       -
  ecdsa b8 s200 SAT         81     500      -       -
  ecdsa b12 s0 SAT        1249    1497    1249    1249 (1 forced)
  ecdsa b16 s0 SAT       19985   19985   19985 (0 forced)   -

The b16 parity is EXACT and structural, not an inert flag: a
DECIDE_HOOK trace shows the CHB and volume sequences diverge on only 2
of the first 200 decisions (the very first: var 16 vs var 0) and
reconverge immediately — the two orderings explore isomorphic trees.
The refutation ladder already showed residual trees are EXACTLY
2^(f+1)-1 complete trees; a complete tree's size is order-invariant by
construction, and at b16 that structure dominates absolutely: reorder
the decisions all you like, the tree is the same tree. CHB halves every
random-UNSAT tree (~2x, 3 seeds) but on ECDSA it is seed-dependent
noise trending WORSE below the wall (155->88 luck; 20->43, 81->500,
1249->1497) and exactly nothing AT the wall. Lookahead forces 3 root
vars at b8 (155->78), 1 at b12, 0 at b16 — one deduction level deeper
than the fixpoint buys nothing where it matters. Interpretation: on
UNSAT instances there is no satisfying leaf, so conflict-focused
ordering shrinks the refutation; on this SAT family the tree is a
d-entropy sweep (the carryfirst law) whose SIZE hardens to full
order-invariance at width. Both flags ship OFF.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
from calibrate import pack, gen_rand3  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def run_cell(label, args, check, chb=False, look=0):
  jacsat.CHB = chb
  jacsat.LOOKAHEAD_DEPTH = look
  try:
    st = {}
    t0 = time.perf_counter()
    w = jacsat.solve(*args, stats=st)
    dt = time.perf_counter() - t0
  finally:
    jacsat.CHB = False
    jacsat.LOOKAHEAD_DEPTH = 0
  ok = check(w)
  extra = ""
  if look:
    extra = (" probes=%d forced=%d dead=%d"
             % (st["look_probes"], st["look_forced"], st["look_dead"]))
  print("  %-14s nodes=%-7d sec=%-7.2f ok=%s%s"
        % (label, st["nodes"], dt, ok, extra), flush=True)
  return st["nodes"], dt


def ecdsa_cells(b, arms=("base", "chb", "look1_k32", "look2_k32")):
  import ecdsa_ladder as L
  inst = L.gen_instance(b)
  cnf, _dv = L.build(b, 1.0, inst)
  args = pack(cnf.cls, cnf.nv)
  check = lambda w: w is not None and L.extract_d_jacsat(w, b) == inst[3]
  print("ecdsa b=%d: vars=%d clauses=%d (baseline 155 @b8 / 1249 @b12 / "
        "19985 @b16)" % (b, args[3], len(cnf.cls)), flush=True)
  if "base" in arms:
    run_cell("base", args, check)
  if "chb" in arms:
    run_cell("chb", args, check, chb=True)
  if "look1_k32" in arms:
    run_cell("look1_k32", args, check, look=1)
  if "look2_k32" in arms:
    run_cell("look2_k32", args, check, look=2)


def rand3_cells(n=100, seed=0):
  cls, nv = gen_rand3(n, seed)
  args = pack(cls, nv)
  check = lambda w: w is None  # this seed is UNSAT (baseline 7247)
  print("rand3 n=%d s=%d (UNSAT, baseline 7247)" % (n, seed), flush=True)
  run_cell("base", args, check)
  run_cell("chb", args, check, chb=True)
  run_cell("look1_k32", args, check, look=1)


def main():
  args = sys.argv[1:]
  bs = [int(x) for x in args if x.isdigit()]
  arms = tuple(x for x in args if not x.isdigit())
  if arms:  # explicit arm selection: skip the rand3 control and base
    for b in bs or [8]:
      ecdsa_cells(b, arms)
    return
  rand3_cells()
  for b in bs or [8]:
    ecdsa_cells(b)


if __name__ == "__main__":
  main()
