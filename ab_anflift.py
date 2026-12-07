#!/usr/bin/env python3
"""ab_anflift.py — A/B for the ANF monomial-lift propagator (jacsat.ANF_LIFT).

Two jobs:
  1. ORACLE SOUNDNESS: solve many instances with the lift OFF (trusted
     baseline) and ON, assert identical verdicts and valid witnesses.
     This is the guard for the one failure class that has ever produced
     wrong answers here (a propagator corrupting the search state).
  2. A/B: on the families you care about, report nodes + seconds with the
     lift off vs on, so the propagator is justified by measurement, not hope.

  python ab_anflift.py            # soundness sweep + A/B table
  python ab_anflift.py quick      # soundness sweep only (fast)
"""
import os
import sys
import time

sys.path.insert(0, ".")
import jacsat
from calibrate import gen, pack

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == os.path.abspath("."), (
    "stale jacsat: " + jacsat.__file__
)


def solve_with(pos, neg, all_c, n, lift, xl=0):
  jacsat.ANF_LIFT = lift
  jacsat.ANF_LIFT_XL = xl
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos[:], neg[:], all_c, n, stats=st)
  dt = time.perf_counter() - t0
  if w is not None:
    assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
  return w, dt, st


def oracle_sweep():
  """Verdict + witness parity between lift off and lift on, over a spread of
  small/medium random, Tseitin, and PHP instances."""
  jobs = []
  for seed in range(40):
    cls, n = gen("rand3", 20, seed)
    jobs.append(("rand3-20-%d" % seed, cls, n))
  for seed in range(20):
    cls, n = gen("rand3", 40, seed)
    jobs.append(("rand3-40-%d" % seed, cls, n))
  for k in (4, 6, 8):
    cls, n = gen("tseitin", k, 0)
    jobs.append(("tseitin-%d" % k, cls, n))
  for p in range(4, 8):
    cls, n = gen("php", p, 0)
    jobs.append(("php-%d" % p, cls, n))

  bad = 0
  for name, cls, n in jobs:
    pos, neg, all_c, nn = pack(cls, n)
    w_off, _, _ = solve_with(pos, neg, all_c, nn, False)
    for xl in (0, 1):
      w_on, _, st = solve_with(pos, neg, all_c, nn, True, xl)
      if (w_off is None) != (w_on is None):
        bad += 1
        print("  VERDICT MISMATCH %s xl=%d: off=%s on=%s"
              % (name, xl, w_off is None, w_on is None))
  print("oracle sweep (%d instances x {xl=0,1}): %s"
        % (len(jobs), "PASS" if bad == 0 else "FAIL %d" % bad))
  return bad == 0


def ab_table():
  jobs = []
  for seed in range(5):
    cls, n = gen("rand3", 120, seed)
    jobs.append(("rand3-120-%d" % seed, cls, n))
  for k in (8, 10):
    cls, n = gen("tseitin", k, 0)
    jobs.append(("tseitin-%d" % k, cls, n))
  for p in (7, 8):
    cls, n = gen("php", p, 0)
    jobs.append(("php-%d" % p, cls, n))

  print("\ninstance,vars,clauses,verdict,nodes_off,nodes_on,"
        "lift_forced,lift_unsat,sec_off,sec_on")
  for name, cls, n in jobs:
    pos, neg, all_c, nn = pack(cls, n)
    w_off, t_off, s_off = solve_with(pos, neg, all_c, nn, False)
    w_on, t_on, s_on = solve_with(pos, neg, all_c, nn, True, jacsat.ANF_LIFT_XL)
    verdict = "SAT" if w_off is not None else "UNSAT"
    print("%s,%d,%d,%s,%d,%d,%d,%d,%.3f,%.3f" % (
        name, nn, all_c.bit_count(), verdict,
        s_off.get("nodes", 0), s_on.get("nodes", 0),
        s_on.get("lift_forced", 0), s_on.get("lift_unsat", 0),
        t_off, t_on), flush=True)


if __name__ == "__main__":
  ok = oracle_sweep()
  if not ok:
    sys.exit(1)
  if len(sys.argv) < 2 or sys.argv[1] != "quick":
    ab_table()
