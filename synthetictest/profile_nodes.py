#!/usr/bin/env python3
"""profile_nodes.py — where does jacsat's per-node time go?

b16 measured 19,985 nodes at 98 ms/node; the tree is already smaller
than CaDiCaL-no-elim's conflict count (24,638), so per-node cost is
the remaining gap vs CDCL. This script decomposes it:

  1. cProfile self-time (tottime) rolled up into the solver's phases:
       planes   _propagate self (ripple counter, unit scan, lazy
                basis scan, delta application) + planes_apply
       gf2      linear_step + rref (root re-elimination)
       newton   newton self + solve_null (Jacobian probe)
       leaf     leaf enumeration
       setup    build_rows / recover_xors / counting_contradiction /
                xor_basis (paid once, amortized over nodes)
  2. a raw bigint-op microbench at the instance's clause-mask width
     (m bits): &, ^, |, bit_count, set-bit iteration — the hardware
     floor any bit-parallel pass pays per wide-mask touch.

  python synthetictest/profile_nodes.py ecdsa 8
  python synthetictest/profile_nodes.py ecdsa 12
  python synthetictest/profile_nodes.py rand3 100 0
"""
import cProfile
import os
import pstats
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import pack, gen_rand3

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

BUCKETS = {
  "planes": {"_propagate", "planes_apply"},
  "gf2": {"linear_step", "rref"},
  "newton": {"newton", "solve_null"},
  "leaf": {"leaf"},
  "setup": {"build_rows", "recover_xors", "counting_contradiction",
        "xor_basis", "propagate"},
}


def microbench(m, reps=2000):
  """ns per primitive op on m-bit masks (the bit-parallel floor)."""
  rng = random.Random(0)
  a = rng.getrandbits(m)
  b = rng.getrandbits(m)
  dense = rng.getrandbits(m)
  t = {}
  def tick(name, fn):
    t0 = time.perf_counter()
    for _ in range(reps):
      fn()
    t[name] = 1e9 * (time.perf_counter() - t0) / reps
  tick("and", lambda: a & b)
  tick("xor", lambda: a ^ b)
  tick("or", lambda: a | b)
  tick("popcount", lambda: a.bit_count())
  # iterate every set bit of a sparse mask (m/64 set bits ~ typical delta)
  sp = a & rng.getrandbits(max(1, m // 64))
  def walk():
    x = sp
    while x:
      x &= x - 1
  tick("bitwalk_%dbits" % sp.bit_count(), walk)
  t["dense"] = dense
  return t


def main():
  fam = sys.argv[1] if len(sys.argv) > 1 else "ecdsa"
  if fam == "ecdsa":
    import ecdsa_ladder as L
    b = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    inst = L.gen_instance(b)
    cnf, dv = L.build(b, 1.0, inst)
    cls_bits = len(cnf.cls)
    label = "ecdsa_b%d" % b
    args = pack(cnf.cls, cnf.nv)
    check = lambda w: w is not None and L.extract_d_jacsat(w, b) == inst[3]
  else:
    nv = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    cls, nv = gen_rand3(nv, seed)
    cls_bits = len(cls)
    label = "rand3_n%d_s%d" % (nv, seed)
    args = pack(cls, nv)
    check = lambda w: w is None  # these seeds are UNSAT (control nodes 7247)

  print("%s: vars=%d clauses=%d (mask width %d bits = %d words)"
      % (label, args[3], cls_bits, cls_bits, -(-cls_bits // 64)), flush=True)

  st = {}
  pr = cProfile.Profile()
  t0 = time.perf_counter()
  w = pr.runcall(jacsat.solve, *args, stats=st)
  dt = time.perf_counter() - t0
  ok = check(w)
  print("nodes=%d sec=%.2f ms_per_node=%.2f ok=%s"
      % (st["nodes"], dt, 1e3 * dt / max(1, st["nodes"]), ok), flush=True)

  stats = pstats.Stats(pr)
  agg = {k: 0.0 for k in BUCKETS}
  agg["other"] = 0.0
  total_self = 0.0
  rows = []
  for (fn, _line, name), (cc, _nc, tt, _ct, _callers) in stats.stats.items():
    if os.path.basename(fn) != "jacsat.py":
      continue
    total_self += tt
    rows.append((tt, cc, name))
    for k, names in BUCKETS.items():
      if name in names:
        agg[k] += tt
        break
    else:
      agg["other"] += tt
  print("\n-- bucket rollup (self time inside jacsat.py) --")
  for k in ("planes", "gf2", "newton", "leaf", "setup", "other"):
    v = agg[k]
    print("  %-7s %7.3fs %5.1f%%  (%6.3f ms/node)"
        % (k, v, 100.0 * v / max(1e-9, total_self),
           1e3 * v / max(1, st["nodes"])))
  print("  total   %7.3fs (jacsat.py self; wall %.3fs)"
      % (total_self, dt))
  print("\n-- top functions by self time --")
  for tt, cc, name in sorted(rows, reverse=True)[:12]:
    print("  %-24s %8d calls %7.3fs %5.1f%%"
        % (name, cc, tt, 100.0 * tt / max(1e-9, total_self)))

  mb = microbench(cls_bits)
  print("\n-- bigint microbench at m=%d bits (%d words) --"
      % (cls_bits, -(-cls_bits // 64)))
  for k, v in mb.items():
    if k != "dense":
      print("  %-16s %8.0f ns/op" % (k, v))


if __name__ == "__main__":
  main()
