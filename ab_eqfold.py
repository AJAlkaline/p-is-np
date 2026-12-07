#!/usr/bin/env python3
"""ab_eqfold.py — does width-2 equivalence folding pay?

VERDICT: experiment killed BEFORE implementation by profiling. The
width-2 cover is real (ecdsa8 basis: 23.8% width-2 rows; factor15 ~6%;
see width2_diag.py), but a cProfile of the ecdsa8 solve showed the lazy
basis-row scan at only ~2-5% of runtime — one oversized Newton-probe
elimination was ~80% and was fixed instead (NEWTON_ACT_BUDGET). Folding
had nothing meaningful to win. jacsat.EQ_FOLD below is an unused attr;
both cells run the shipped solver. The build() instance library here is
the canonical one reused by the demo and inline measurement cells.

One cell per invocation (the driver applies shell timeouts):

  python ab_eqfold.py INSTANCE EQFOLD[0|1]
    INSTANCE: rand150 | factor15f0 | factor15f1 | ecdsa8 | factor9b

Prints one CSV row: instance,eqfold,vars,clauses,result,seconds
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
  name, eqfold = sys.argv[1], sys.argv[2] == "1"
  jacsat.EQ_FOLD = eqfold
  pos, neg, all_c, n = build(name)
  t0 = time.perf_counter()
  w = jacsat.solve(pos[:], neg[:], all_c, n)
  dt = time.perf_counter() - t0
  if w is not None:
    assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
  print(
      "%s,eqfold=%d,%d,%d,%s,%.3f"
      % (name, eqfold, n, all_c.bit_count(), "SAT" if w is not None else "UNSAT", dt)
  )
