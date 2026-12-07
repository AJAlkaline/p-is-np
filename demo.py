#!/usr/bin/env python3
"""demo.py — the one-minute jacsat tour.

Six stations, each printing what it proves, each asserted:

  1. Tseitin parity expander (UNSAT)  — GF(2) linear algebra, zero search;
                                        exponential for resolution/CDCL.
  2. Pigeonhole PHP(7) (UNSAT)        — pure integer counting (cutting
                                        planes fragment); no search at all.
  3. Factoring circuit (SAT)          — the search pipeline: propagation,
                                        XOR basis forcing, Newton probe.
  4. CaDiCaL agreement on 40 random   — verdict cross-check against an
     phase-transition instances          independent solver (needs
                                        python-sat; skipped if absent).
  5. ECDSA toy-curve key recovery     — the synthetic lab: a planted
     (b = 8, full RNG-bug disclosure)    secret key recovered from
                                        simulated signatures, end to end.
  6. secp256k1 key recovery (HNP      — the lattice capstone: a synthetic
     lattice, l=64, M=4 biased nonces)   256-bit d recovered from self-
                                        generated biased-nonce signatures
                                        on the real curve constants,
                                        verified against the pubkey.

  python demo.py
"""
import os
import sys
import time

sys.path.insert(0, "synthetictest")
sys.path.insert(0, ".")  # repo root FIRST: the real jacsat, not the stale copy
import jacsat

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == os.path.abspath("."), (
    "stale jacsat: " + jacsat.__file__
)

T_ALL = time.perf_counter()


def station(title):
  print("\n=== %s ===" % title, flush=True)


def verdict(w):
  return "UNSAT" if w is None else "SAT"


# ---------------------------------------------------------------- 1
station("1/6  Tseitin parity expander — UNSAT by pure GF(2), zero search")
from sat_benchmarks import gen_tseitin_unsat

pos, neg, all_c, n, _ = gen_tseitin_unsat(n_vertices=32)
t0 = time.perf_counter()
w = jacsat.solve(pos, neg, all_c, n)
print("48 vars, %d clauses: %s in %.3fs"
      % (all_c.bit_count(), verdict(w), time.perf_counter() - t0))
assert w is None

# ---------------------------------------------------------------- 2
station("2/6  Pigeonhole PHP(7) — UNSAT by pure integer counting")
from sat_benchmarks import gen_pigeonhole_unsat

pos, neg, all_c, n, _ = gen_pigeonhole_unsat(pigeons=7)
t0 = time.perf_counter()
w = jacsat.solve(pos, neg, all_c, n)
print("7 pigeons, 6 holes (%d vars, %d clauses): %s in %.3fs"
      % (n, all_c.bit_count(), verdict(w), time.perf_counter() - t0))
assert w is None

# ---------------------------------------------------------------- 3
station("3/6  Factoring circuit — SAT via the full pipeline")
from sat_benchmarks import gen_factoring_circuit_sat

pos, neg, all_c, n, _ = gen_factoring_circuit_sat(p=251, q=257, bits=9)
t0 = time.perf_counter()
w = jacsat.solve(pos, neg, all_c, n)
print("251 x 257 (%d vars, %d clauses): %s in %.3fs"
      % (n, all_c.bit_count(), verdict(w), time.perf_counter() - t0))
assert w is not None and jacsat.sat_mask(pos, neg, w, n) == all_c

# ---------------------------------------------------------------- 4
station("4/6  Agreement with CaDiCaL on 40 phase-transition instances")
try:
  from pysat.solvers import Cadical195
except ImportError:
  print("python-sat not installed — skipping (pip install python-sat)")
else:
  from calibrate import gen_rand3, pack, dimacs_cls

  bad = 0
  t0 = time.perf_counter()
  for seed in range(40):
    cls, n = gen_rand3(40, seed)
    pos, neg, all_c, n = pack(cls, n)
    w = jacsat.solve(pos, neg, all_c, n)
    with Cadical195(bootstrap_with=dimacs_cls(cls)) as s:
      if (w is not None) != s.solve():
        bad += 1
      elif w is not None and jacsat.sat_mask(pos, neg, w, n) != all_c:
        bad += 1
  print("40/40 verdicts agree: %s (%.1fs)"
        % ("PASS" if bad == 0 else "FAIL (%d)" % bad, time.perf_counter() - t0))
  assert bad == 0

# ---------------------------------------------------------------- 5
station("5/6  ECDSA toy curve — planted key recovered from signatures")
import ecdsa_ladder as L

inst = L.gen_instance(8)
p, G, nn, d_true, sigs, hs, ks = inst
cnf, dv = L.build(8, 1.0, inst)
pos, neg, all_c, n = L.pack(cnf.cls, cnf.nv)
t0 = time.perf_counter()
w = jacsat.solve(pos, neg, all_c, n)
dt = time.perf_counter() - t0
got = None if w is None else L.extract_d_jacsat(w, 8)
print("b=8, 4 signatures, full RNG-bug disclosure: key %d %s in %.1fs"
      % (d_true, "RECOVERED" if got == d_true else "MISSED (got %r)" % got, dt))
assert got == d_true

# ---------------------------------------------------------------- 6
station("6/6  secp256k1 — synthetic key recovered by HNP lattice (real curve)")
import contextlib
import io

import hnp_secp256k1_demo as D

l, M, seed = 64, 4, 0
t0 = time.perf_counter()
with contextlib.redirect_stdout(io.StringIO()):  # keep the tour prose-only
  d_planted = D.gen(l, M, seed)
d_c, Qx, Qy = D.attack(l, M, seed)
dt = time.perf_counter() - t0
pub_ok = bool(d_c) and D.L.ec_mul(d_c, D.G, D.P) == (Qx, Qy)
print("l=%d, M=%d, real secp256k1 constants: 256-bit d %s in %.1fs "
      "(pubkey_match=%s)"
      % (l, M, "RECOVERED" if d_c == d_planted else "MISSED (got %r)" % d_c,
         dt, pub_ok))
assert d_c == d_planted and pub_ok

print("\ntour complete in %.1fs" % (time.perf_counter() - T_ALL))
