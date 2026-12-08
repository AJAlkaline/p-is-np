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

CHB halves the refutation tree on every random-UNSAT seed (~2x,
consistent) but on ECDSA it is seed-dependent noise trending WORSE:
155->88 was luck; the honest set is 20->43, 81->500 (6x!), 1249->1497.
Lookahead forces 3 root vars at b8 (tree 155->78) and exactly 1 at b12
(tree identical) — one deduction level deeper than the fixpoint buys
nothing where it matters. Interpretation: on UNSAT instances there is
no satisfying leaf, so conflict-focused ordering shrinks the
refutation; on this SAT family the tree is a d-entropy sweep (the
carryfirst law) and ordering shuffles the constant — sign included —
without touching the exponent. Both flags ship OFF.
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


def ecdsa_cells(b):
  import ecdsa_ladder as L
  inst = L.gen_instance(b)
  cnf, _dv = L.build(b, 1.0, inst)
  args = pack(cnf.cls, cnf.nv)
  check = lambda w: w is not None and L.extract_d_jacsat(w, b) == inst[3]
  print("ecdsa b=%d: vars=%d clauses=%d (baseline 155 @b8 / 1249 @b12)"
        % (b, args[3], len(cnf.cls)), flush=True)
  run_cell("base", args, check)
  run_cell("chb", args, check, chb=True)
  run_cell("look1_k32", args, check, look=1)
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
  bs = [int(x) for x in sys.argv[1:]] or [8]
  rand3_cells()
  for b in bs:
    ecdsa_cells(b)


if __name__ == "__main__":
  main()
