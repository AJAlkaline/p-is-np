#!/usr/bin/env python3
"""ab_purejw.py — does the pure-literal + Jeroslow-Wang branch score pay?

VERDICT (measured 2026-12-04): NO. Lost on every family — factor9b
0.47 vs 0.53, factor15f1 1.49 vs 2.86, factor15f0 6.95 vs 7.43,
ecdsa8 59.0 vs 69.1, and catastrophically on rand150 UNSAT (11.4 s vs
529.5 s, 46x). The heuristic body and the PURE_JW flag were REMOVED from
jacsat.py after measurement; this script is kept as the record. Setting
jacsat.PURE_JW below is now a harmless no-op (both cells run the shipped
solver).

One cell per invocation (the driver applies shell timeouts):

  python ab_purejw.py INSTANCE PUREJW[0|1]
    INSTANCE: rand150 | factor15f0 | factor15f1 | ecdsa8 | factor9b

Prints one CSV row: instance,purejw,vars,clauses,result,seconds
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


def build(name):
  if name == "rand150":
    from calibrate import gen, pack

    cls, n = gen("rand3", 150, 0)
    return pack(cls, n)
  if name in ("factor15f0", "factor15f1"):
    from structured_factor import build as sf_build, pack as sf_pack

    cls, n, p, q, S = sf_build(15, 1.0 if name.endswith("f1") else 0.0)
    return (*sf_pack(cls, n), n)
  if name == "ecdsa8":
    import ecdsa_ladder as L

    inst = L.gen_instance(8)
    cnf, dv = L.build(8, 1.0, inst)
    return L.pack(cnf.cls, cnf.nv)
  if name == "factor9b":
    from sat_benchmarks import gen_factoring_circuit_sat

    pos, neg, all_c, nv, desc = gen_factoring_circuit_sat(p=251, q=257, bits=9)
    return pos, neg, all_c, nv
  raise ValueError(name)


if __name__ == "__main__":
  name, purejw = sys.argv[1], sys.argv[2] == "1"
  jacsat.PURE_JW = purejw
  pos, neg, all_c, n = build(name)
  t0 = time.perf_counter()
  w = jacsat.solve(pos[:], neg[:], all_c, n)
  dt = time.perf_counter() - t0
  if w is not None:
    assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
  print(
      "%s,purejw=%d,%d,%d,%s,%.3f"
      % (name, purejw, n, all_c.bit_count(), "SAT" if w is not None else "UNSAT", dt)
  )
