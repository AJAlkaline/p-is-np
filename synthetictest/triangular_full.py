#!/usr/bin/env python3
"""triangular_full.py — does a triangular nonce bug help jacsat?

Full-width ladder instance (ecdsa_ladder.py encoder, unchanged) with
the full-mixing xs nonce map swapped for the lower-triangular
ts(x) = x ^ (x << 3). The disclosed-layer relations become much
sparser: ts^i(2^j) = 2^j ^ 2^(j+3i), so nonce bit t is an XOR of
<= 2 key bits (xs gives ~2^3 after mixing). The question measured:
does the cleaner GF(2)-linear subsystem let jacsat climb past the
full-mixing wall (f=1.0: b=12 at 103.7 s, b=16 TIMEOUT(900s))?

  python triangular_full.py run B F SOLVER   # one CSV row per cell
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import jacsat  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

import ecdsa_ladder as L  # noqa: E402
import triangular_ladder as T  # noqa: E402

L.xs_pow_mat = T.ts_pow_mat  # swap the nonce map; encoder is shared


def gen_instance(b):
  inst = T.gen_instance(b, L.M_SIGS)  # ts-chain nonces, real flag
  return inst[:7]  # (p, G, n, d, sigs, hs, ks)


def run(b, f, solver):
  inst = gen_instance(b)
  cnf, dv = L.build(b, f, inst)
  p, G, n, d_true, sigs, hs, ks = inst
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  # plant check (same protocol as ecdsa_ladder.run)
  known = (1 << (b + L.M_SIGS * b)) - 1
  vals = d_true
  for i, k in enumerate(ks):
    vals |= k << (b + i * b)
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None and out[2] == 0, "planted (d, k) fails its own encoding"
  t0 = time.perf_counter()
  if solver == "jacsat":
    w = jacsat.solve(pos, neg, all_c, nv)
    el = time.perf_counter() - t0
    got = None if w is None else L.extract_d_jacsat(w, b)
  else:
    from pysat.solvers import Cadical195
    with Cadical195(bootstrap_with=[[(v + 1) if s else -(v + 1) for v, s in c] for c in cnf.cls]) as s_:
      sat = s_.solve()
      el = time.perf_counter() - t0
      got = None
      if sat:
        model = s_.get_model()
        got = sum((1 << j) for j in range(b) if model[j] > 0)
  print("tri,b=%d,f=%.2f,solver=%s,vars=%d,clauses=%d,sec=%.3f,d_match=%s"
        % (b, f, solver, cnf.nv, len(cnf.cls), el,
           got == d_true if got is not None else "-"), flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 4 and sys.argv[1] == "run":
    run(int(sys.argv[2]), float(sys.argv[3]),
        sys.argv[4] if len(sys.argv) > 4 else "jacsat")
