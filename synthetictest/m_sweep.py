#!/usr/bin/env python3
"""m_sweep.py — how many signatures does key recovery actually need?

M_SIGS in {1, 2, 3} (M=4 already measured in the ladder) x b in {8, 12}
at f = 1.0, both solvers. Monkeypatches ecdsa_ladder.M_SIGS from outside
so the ladder module itself is never edited mid-run. One cell per
subprocess (900 s cap, same semantics as the ladder).

MEASURED (f=1.0): clause count is strictly linear in M (~2500*M clauses
at b=8, ~3170*M at b=12); jacsat time is superlinear in M (b=12:
17.5 / 90.9 / 247.5 / 560.6 s for M = 1/2/3/4). The determination
threshold is solver-INDEPENDENT: M=1 underdetermines at b=8 (both
solvers return a non-planted d) but suffices at b=12 — "signatures
needed" is a property of the instance, not the solver. Halving M is a
~2x clause cut and a disproportionate speedup at the same recovery.

Prints one CSV row per cell: M,b,f,solver,vars,clauses,result,sec,d_match
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

CELL = """
import sys
sys.path.insert(0, {here!r})
import ecdsa_ladder as L
L.M_SIGS = {m}
L.run({b}, {f!r}, {solver!r})
"""

JOBS = [(b, m, solver)
        for b in (8, 12)
        for m in (1, 2, 3)
        for solver in ("cadical", "jacsat")]

print("M,b,f,solver,vars,clauses,result,sec,d_match")
for b, m, solver in JOBS:
  code = CELL.format(here=HERE, m=m, b=b, f=1.0, solver=solver)
  try:
    r = subprocess.run([sys.executable, "-c", code],
                       capture_output=True, text=True, timeout=900)
    lines = r.stdout.strip().splitlines()
    print("M=%d,%s" % (m, lines[-1]) if lines else
          "M=%d,b=%d,f=1.00,%s,ERROR: %s" % (m, b, solver, r.stderr.strip()[-200:]),
          flush=True)
  except subprocess.TimeoutExpired:
    print("M=%d,b=%d,f=1.00,solver=%s,result=TIMEOUT(900s)" % (m, b, solver),
          flush=True)
print("M-SWEEP-DONE", flush=True)
