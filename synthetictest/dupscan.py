#!/usr/bin/env python3
"""dupscan.py — repeated-var clause scan per family.

Hypothesis behind the wall-cell failure (2026-12-07): jacsat's lazy cold
build counts FREE LITERALS per clause (row-wise) while planes_apply
decrements per VAR (occ bitmask has one bit per clause per var). On
clauses with a repeated variable they diverge: same-sign duplicates
(+v | +v | w) make lazy miss unit forcings (stall, unsat != 0);
mixed-sign tautologies (+v | -v | w) make dense var-counting over-force.
dupcheck.py only ever checked tautology COLUMNS and clause-level
duplicates, never repeated literals inside one clause.

  python synthetictest/dupscan.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import ecdsa_ladder as L  # noqa: E402
import pubkey_union as U  # noqa: E402
import calibrate  # noqa: E402


def scan(name, cls):
  dup_ss = dup_ms = wide = empty = unit = worst = 0
  for clause in cls:
    seen = {}
    for v, s in clause:
      if v in seen:
        if seen[v] == s:
          dup_ss += 1
        else:
          dup_ms += 1
      seen[v] = s
    w = len(clause)
    if w == 0:
      empty += 1
    elif w == 1:
      unit += 1
    if w > 7:
      wide += 1
    worst = max(worst, w)
  print("%-18s clauses=%7d  same-sign-dup=%d  mixed-sign=%d  wide=%d  "
        "empty=%d  unit=%d  maxwidth=%d"
        % (name, len(cls), dup_ss, dup_ms, wide, empty, unit, worst),
        flush=True)


def main():
  b = 8
  inst, seed = U.gen_valid(b)
  p, G, n, d_true, sigs, hs, ks = inst
  cnf = L.CNF()
  dv = [cnf.var() for _ in range(b)]
  Q = L.ec_mul(d_true, G, p)
  U.pubkey_circuit(cnf, dv, G, (Q[0], Q[1]), p, b)
  pk_end = len(cnf.cls)
  scan("pubkey-only b%d" % b, cnf.cls)
  cnf, dv = L.build(b, 1.0, inst, cnf=cnf, dv=dv)
  scan("union b%d" % b, cnf.cls)
  scan("union sig-region", cnf.cls[pk_end:])
  c2, _ = L.build(8, 1.0, L.gen_instance(8))
  scan("sig-only b8", c2.cls)
  c3, _ = L.build(12, 1.0, L.gen_instance(12))
  scan("sig-only b12", c3.cls)
  cls3, n3 = calibrate.gen_rand3(100, 0)
  scan("rand3 n100", cls3)


if __name__ == "__main__":
  main()
