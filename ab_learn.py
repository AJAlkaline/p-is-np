#!/usr/bin/env python3
"""ab_learn.py — the honest question: does clause learning pay?

VERDICT (measured): NO, not in this design. Learning storms on easy
instances (thousands of cached clauses that only slow propagation), no
wins on the hard ones, and the 1UIP/backjump protocol produced the only
wrong verdicts jacsat has ever returned — the counter planes want a
static clause set, and GF(2)-forced variables have no clausal reason
for conflict analysis. Learning ships DISABLED (jacsat.LEARN=False);
setting it True below is experimental and NOT trusted. Kept as the
record of the investigation.

One cell per invocation (the driver applies shell timeouts):

  python ab_learn.py INSTANCE LEARN[0|1]
    INSTANCE: phase42 | rand150 | factor15 | ecdsa8

Prints one CSV row: instance,learn,vars,clauses,result,seconds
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
  if name == "phase42":
    from clausegenerator import gen_phase_transition_3sat
    from calibrate import pack

    cls, n, _ = gen_phase_transition_3sat(42)
    return pack(cls, n)
  if name == "rand150":
    from calibrate import gen, pack

    cls, n = gen("rand3", 150, 0)
    return pack(cls, n)
  if name == "factor15":
    from structured_factor import build as sf_build, pack as sf_pack

    cls, n, p, q, S = sf_build(15, 0.0)
    return (*sf_pack(cls, n), n)
  if name == "ecdsa8":
    import ecdsa_ladder as L

    inst = L.gen_instance(8)
    cnf, dv = L.build(8, 1.0, inst)
    return L.pack(cnf.cls, cnf.nv)
  raise ValueError(name)


if __name__ == "__main__":
  name, learn = sys.argv[1], sys.argv[2] == "1"
  jacsat.LEARN = learn
  pos, neg, all_c, n = build(name)
  t0 = time.perf_counter()
  w = jacsat.solve(pos[:], neg[:], all_c, n)
  dt = time.perf_counter() - t0
  if w is not None:
    assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
  print(
      "%s,learn=%d,%d,%d,%s,%.3f"
      % (name, learn, n, all_c.bit_count(), "SAT" if w is not None else "UNSAT", dt)
  )
