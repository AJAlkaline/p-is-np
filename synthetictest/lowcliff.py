#!/usr/bin/env python3
"""lowcliff.py — the mirror of prefix_cliff: does refutation of a wrong
guess cost less at the BOTTOM of the carry chain?

prefix_cliff (d-high ladder): wrong k-th-from-top guess with f free bits
below costs EXACTLY 2^(f+1)-1 nodes — the complete residual tree.
carryfirst's mechanism says propagation flows LSB->MSB, so wrong LOW
guesses should surface faster than wrong HIGH ones; the tree law says
low knowledge is worth less (1.7x/bit vs 2x/bit — a low plant leaves
the wrap quotient free). This probe measures the d-low ladder directly:
true bits 0..k-2 planted, bit k-1 flipped WRONG, bits k..b-1 free.

Plus the k-side control: a wrong bottom-4 (and top-4) plant of nonce
k_0 — GF(2)-linear equations on d, so position should NOT matter
(prediction: both == the 4-equation residual tree, 2^(b-3)-1 = 511 at
b12).

  python synthetictest/lowcliff.py        # b=8 cells then b=12 cells
  python synthetictest/lowcliff.py 8      # one width

VERDICT (2026-12-07): the ladder is position-invariant. d-low at b12:
4095/2047/1023/511/255/127 = EXACTLY 2^(f+1)-1, rung-for-rung identical
to the d-high ladder (b8 shows +2..+12 small-rung noise). There is no
cheap end of the key. k-side: position matters less but is not free of
the wrap — k_0 bottom-4 wrong = 511 = 2^9-1 exact at b12, while top-4
wrong = 783: the nonce's TOP bits set its magnitude vs n, so they
couple to the quotient and resist refutation more (asymmetry grows with
width; b8: 33 vs 37). Wrong-hypothesis refutation is full-fare from
every direction: top, bottom, or nonce-side.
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


def refute_with(bits, cnf, b, full, tag):
  cls = cnf.cls + [[(v, bool(x))] for v, x in bits]
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(*L.pack(cls, cnf.nv), stats=st)
  dt = time.perf_counter() - t0
  assert w is None, "a wrong plant must refute to UNSAT"
  print("  %-34s refuted in %5d nodes, %6.1fs, %.2fx full tree"
        % (tag, st["nodes"], dt, st["nodes"] / full), flush=True)


def cliff_low(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  d = inst[3]
  full = FULL_SOLVE.get(b)
  print("b=%d d-LOW ladder (full solve = %s nodes):" % (b, full), flush=True)
  for k in range(1, b // 2 + 1):
    bits = []
    for j in range(0, k):  # bits 0..k-2 true, bit k-1 flipped
      bit = (d >> j) & 1
      if j == k - 1:
        bit ^= 1
      bits.append((dv[j], bit))
    refute_with(bits, cnf, b, full,
                "k=%d (bit %2d wrong, %d above free)" % (k, k - 1, b - k))


def kprobe(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  k0 = inst[6][0]
  full = FULL_SOLVE.get(b)
  print("b=%d nonce k_0 prefix probes (full solve = %s nodes):"
        % (b, full), flush=True)
  for name, js in (("bottom-4", range(0, 4)), ("top-4", range(b - 4, b))):
    lo = js[0] if isinstance(js, range) else js.start
    bits = []
    for j in js:
      bit = (k0 >> j) & 1
      if j == lo:  # minimal error: flip the edge bit
        bit ^= 1
      bits.append((cnf.kv[0][j], bit))
    refute_with(bits, cnf, b, full, "k_0 %s wrong" % name)


def main():
  bs = [int(x) for x in sys.argv[1:]] or [8, 12]
  for b in bs:
    cliff_low(b)
    kprobe(b)


if __name__ == "__main__":
  main()
