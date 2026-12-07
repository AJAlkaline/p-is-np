#!/usr/bin/env python3
"""prefix_cliff.py — is refutation power per-bit, or is it a cliff?

The question (user, 2026-12-07): if refuting a wrong guess is cheap and
verifying the right one is cheap, why can't you guess the key's high
bits ONE AT A TIME, prune each wrong guess as it lands, and reduce the
b-bit search to 2^(b/2) over 2^b?

The prior cells bracket the answer without measuring the mechanism:
  plant_probe:   TRUE high bits planted  -> tree prunes 2x/bit.
  carryfirst:    high bits guessed FIRST -> 2.2x-5.5x WORSE than native.
  prefix_refute: a COMPLETE wrong high half refutes in 0.10-0.21x of the
                 full tree (the whole prefix over-determines the mod-n
                 quotient; everything snaps shut at once).

This probe measures the middle: at level k, the top k-1 bits are the
TRUE key bits and bit (b-k) — the k-th guess — is flipped WRONG, with
all lower bits left free. nodes(k) is the cost of discovering that the
k-th guess was wrong. The sequential-pruning strategy works iff
nodes(k) is small for small k (early pruning).

VERDICT: the strategy fails, and the reason is exact. Refuting a wrong
k-th high guess with f free bits below costs 2^(f+1)-1 nodes — the
COMPLETE residual binary tree, zero pruning (b8: 255/127/63/33 at
k=1..4; b12: 4095/2047/1023/511/255/127 at k=1..6, the last matching
prefix_refute's independent complete-prefix cell exactly). Solving
costs 0.305x2^b because the right path exits at the SAT leaf; a wrong
guess never exits early. Sequential total = geometric series ~2^(b+1)
= ~6.5x the native solve at b12 (8081 vs 1249; b8: 490 vs 155 = 3.2x,
6.3x against b8's tree-law value 78 — the known upward anomaly),
matching carryfirst's measured 5.5x d-high-first penalty. There is no
cliff: the "cheap" complete-prefix refutation is just the ladder's
last rung.

  python synthetictest/prefix_cliff.py        # b=8 then b=12
  python synthetictest/prefix_cliff.py 12     # one width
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

FULL_SOLVE = {8: 155, 12: 1249, 16: 19985}  # measured f=1.0 node counts


def cliff(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  d = inst[3]
  full = FULL_SOLVE.get(b)
  print("b=%d (full solve = %s nodes):" % (b, full), flush=True)
  tot = 0
  for k in range(1, b // 2 + 1):
    # top k-1 bits TRUE, bit (b-k) flipped: the k-th sequential guess
    # is wrong, everything below still free.
    bits = []
    for j in range(b - 1, b - k - 1, -1):
      bit = (d >> j) & 1
      if j == b - k:
        bit ^= 1
      bits.append((dv[j], bit))
    cls = cnf.cls + [[(v, bool(x))] for v, x in bits]
    st = {}
    t0 = time.perf_counter()
    w = jacsat.solve(*L.pack(cls, cnf.nv), stats=st)
    dt = time.perf_counter() - t0
    assert w is None, "a wrong k-prefix must refute to UNSAT"
    tot += st["nodes"]
    print("  k=%d (bit %2d wrong, %d below free): refuted in %5d nodes, "
          "%6.1fs, %.2fx full tree" % (k, b - k, b - k, st["nodes"], dt,
                                       st["nodes"] / full), flush=True)
  # the all-true high half: what the true path costs after the guesses
  bits = [(dv[j], (d >> j) & 1) for j in range(b - 1, b // 2 - 1, -1)]
  cls = cnf.cls + [[(v, bool(x))] for v, x in bits]
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(*L.pack(cls, cnf.nv), stats=st)
  dt = time.perf_counter() - t0
  assert w is not None, "the true prefix must stay SAT"
  print("  true high-%d planted: SOLVED in %d nodes, %.1fs" % (
      b // 2, st["nodes"], dt), flush=True)
  print("  sequential-strategy total ~ %d nodes (sum of refutes + true "
        "path) vs %d native" % (tot + st["nodes"], full), flush=True)


def main():
  if len(sys.argv) > 1:
    cliff(int(sys.argv[1]))
  else:
    for b in (8, 12):
      cliff(b)


if __name__ == "__main__":
  main()
