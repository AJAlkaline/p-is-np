#!/usr/bin/env python3
"""sigcount.py — is the tree law invariant under signature count?

Every ladder cell to date uses M_SIGS=4. coremap showed the nonce layer
is where the churn lives (83% of b12 decisions are k-bits), and cutting
4 sigs to 2 halves that layer. If the tree is really a d-entropy sweep
(nodes ~= 0.305 x 2^free d-bits), sig count should move per-node cost
only, not node count. If the k-bit churn is load-bearing, fewer sigs
shrink the tree below the law. d_match checks the key stays uniquely
determined (a 1-sig instance may be underdetermined).

  python synthetictest/sigcount.py 8        # sweep sigs 1..4 at b=8
  python synthetictest/sigcount.py 16 2     # single cell
  python synthetictest/sigcount.py 16 2 100 # ... with seed=100

VERDICT (2026-12-07): 2 sigs are the minimal uniquely-determining
disclosure (sigs=1 is underdetermined: d_match=False). The tree law's
0.305x2^b constant is SIG-DEPENDENT at width: b8 (154/159/155) and b12
(1249/1249) are sig-invariant, but b16 breaks it — 71,507 (seed 0) and
91,027 (seed 100) nodes at sigs=2 vs 19,985 at sigs=4: the nonce-layer
"ballast" becomes load-bearing at b16 (more linear rows, deeper root
forcing). Instance variance across seeds is only ~27% — the 3.6-4.6x
sig effect is real, not seed luck. SEED-ALIASING HAZARD: gen_instance
scans salt = seed, seed+1, ... for a valid key, so adjacent seeds
produce the SAME instance whenever the first valid salt >= 1 (seed 0
and seed 1 both give d=11290 at b16/sigs=2 — node-identical re-runs).
Use strides >= 100 for independent draws.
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


def cell(b, sigs, seed=0):
  L.M_SIGS = sigs
  inst = L.gen_instance(b, seed=seed)
  cnf, dv = L.build(b, 1.0, inst)
  d_true = inst[3]
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  # plant check, same as ecdsa_ladder.run: (d, ks) must satisfy the encoding
  known = (1 << (b + sigs * b)) - 1
  vals = d_true
  for i, k in enumerate(inst[6]):
    vals |= k << (b + i * b)
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None and out[2] == 0, "plant fails its own encoding"
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, nv, stats=st)
  dt = time.perf_counter() - t0
  got = None if w is None else L.extract_d_jacsat(w, b)
  print("b=%d,sigs=%d,seed=%d: vars=%d clauses=%d nodes=%d sec=%.1f d_match=%s"
        % (b, sigs, seed, cnf.nv, len(cnf.cls), st["nodes"], dt,
           got == d_true if got is not None else "-"), flush=True)


def main():
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 8
  if len(sys.argv) > 2:
    cell(b, int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 0)
  else:
    for s in (1, 2, 3, 4):
      cell(b, s)


if __name__ == "__main__":
  main()
