#!/usr/bin/env python3
"""plant_probe.py — does b16 recreate b8 plus a residue?

The hypothesis: the b-doubled instance contains the smaller rung's
structure, and solving could cancel all but a remainder. The integer
equation behind the CNF is

    sum_j k_ij * (s_i 2^j mod n)  ==  (b+1)n - h_i
        + sum_j d_j * (r_i 2^j mod n) + sum_t n 2^t * t_it

so each unknown bit enters through ONE constant coefficient. If the
instance truly nested, planting the high half of every unknown (the
bits that only exist at the larger rung) should collapse the tree
toward the smaller rung's node count (155 at b8, 1249 at b12).

Cells at b12 (control 1249): plant d-high4, d-low4, all-k-high4,
all-k-low4, d-all, k-all. Also reports (p, n) and the dyadic prefix
length per signature: the count of j with s*2^j < n, i.e. how many
low coefficients are pure shifts before mod-n wrapping begins (the
"clean triangular" region).

  python synthetictest/plant_probe.py 12
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import pack
import ecdsa_ladder as L

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def factor_small(n):
  facs = []
  x = n
  q = 2
  while q * q <= x and q < (1 << 24):
    while x % q == 0:
      facs.append(q)
      x //= q
    q += 1 if q == 2 else 2
  if x > 1:
    facs.append(x)
  return facs


def main():
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 12
  inst = L.gen_instance(b)
  p, G, n, d, sigs, hs, ks = inst
  print("b%d: p=%d bits=%d, n=%d bits=%d prime=%s" % (
      b, p, p.bit_length(), n, n.bit_length(), L.is_prime(n)), flush=True)
  print("  factor(n) = %s" % (factor_small(n),), flush=True)
  for i, (r, s) in enumerate(sigs):
    pre = sum(1 for j in range(b) if (s << j) < n)
    preD = sum(1 for j in range(b) if (r << j) < n)
    print("  sig%d: dyadic prefix k-coeffs=%d/%d, d-coeffs=%d/%d"
          % (i, pre, b, preD, b), flush=True)

  cnf, dv = L.build(b, 1.0, inst)
  kv0 = b  # kv[i][j] var index = b + i*b + j
  h = b // 3  # "high" segment width: b12 -> high 4 bits (the b8 excess)

  def plant(bits):
    """bits: list of (var, value). Returns node count / sec / d_match."""
    cls = cnf.cls + [[(v, bool(bit))] for v, bit in bits]
    st = {}
    t0 = time.perf_counter()
    w = jacsat.solve(*pack(cls, cnf.nv), stats=st)
    dt = time.perf_counter() - t0
    dm = w is not None and L.extract_d_jacsat(w, b) == d
    return st["nodes"], dt, dm

  cells = [
    ("control", []),
    ("d-high%d" % h, [(dv[j], (d >> j) & 1) for j in range(b - h, b)]),
    ("d-low%d" % h, [(dv[j], (d >> j) & 1) for j in range(h)]),
    ("k-high%d" % h, [(kv0 + i * b + j, (ks[i] >> j) & 1)
                      for i in range(L.M_SIGS) for j in range(b - h, b)]),
    ("k-low%d" % h, [(kv0 + i * b + j, (ks[i] >> j) & 1)
                     for i in range(L.M_SIGS) for j in range(h)]),
    ("d-all", [(dv[j], (d >> j) & 1) for j in range(b)]),
    ("k-all", [(kv0 + i * b + j, (ks[i] >> j) & 1)
               for i in range(L.M_SIGS) for j in range(b)]),
  ]
  print("b%d f=1.0 plant-probe (node counts; control=%d baseline)" % (b, 1249 if b == 12 else -1), flush=True)
  for name, bits in cells:
    nodes, dt, dm = plant(bits)
    print("  %-8s planted=%-3d nodes=%-7d sec=%7.1f d_match=%s"
          % (name, len(bits), nodes, dt, dm), flush=True)


if __name__ == "__main__":
  main()
