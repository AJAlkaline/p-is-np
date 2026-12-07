#!/usr/bin/env python3
"""ab_backjump.py — A/B: 1UIP non-chronological backjumping vs chronological
backtracking with identical learned clauses (jacsat.BACKJUMP on/off).

ARCHIVAL. Clause learning itself was measured a net loss on every
family (storms on easy instances, no wins on hard ones) and ships
disabled (jacsat.LEARN=False); its backjump protocol produced the only
wrong verdicts the solver ever returned. With LEARN=False the BACKJUMP
toggle is inert — both modes below run the identical shipped solver.
Kept as the record of the learning investigation, and as the harness to
revive if learning is ever reattempted. Each instance is solved twice
in-process; witnesses are verified.

  python ab_backjump.py            # full A/B (ECDSA b=8 row is slow)
  python ab_backjump.py quick      # skip the ECDSA row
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


def time_solve(pos, neg, all_c, n):
  out = []
  for bj in (True, False):
    jacsat.BACKJUMP = bj
    t0 = time.perf_counter()
    w = jacsat.solve(pos[:], neg[:], all_c, n)
    dt = time.perf_counter() - t0
    if w is not None:
      assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
    out.append((dt, w is not None))
  assert out[0][1] == out[1][1], "verdict disagreement between modes"
  return [dt for dt, _ in out]


def main():
  from calibrate import gen, pack as cpack
  from structured_factor import build as sf_build, pack as sf_pack

  jobs = []
  cls, n = gen("rand3", 150, 0)
  jobs.append(("rand3-150", *cpack(cls, n)))
  cls, n, p, q, S = sf_build(15, 0.0)
  jobs.append(("factor-15-f0", *sf_pack(cls, n), n))
  if len(sys.argv) < 2 or sys.argv[1] != "quick":
    import ecdsa_ladder as L

    inst = L.gen_instance(8)
    cnf, dv = L.build(8, 1.0, inst)
    jobs.append(("ecdsa-b8-f1", *L.pack(cnf.cls, cnf.nv)))

  print("instance,vars,clauses,backjump_sec,chrono_sec,speedup")
  for name, pos, neg, all_c, n in jobs:
    bj, ch = time_solve(pos, neg, all_c, n)
    print(
        "%s,%d,%d,%.3f,%.3f,%.2fx" % (name, n, all_c.bit_count(), bj, ch, ch / bj),
        flush=True,
    )


if __name__ == "__main__":
  main()
