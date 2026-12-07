#!/usr/bin/env python3
"""fill_ladder.py — the ladder cells the killed sweep never reached,
in priority order: the jacsat payload (f = 1.0, then f = 0.5) first,
small-b cadical next, big-b cadical timeout candidates last so they
cannot starve the cells we actually care about.

Same per-cell subprocess/timeout semantics as ecdsa_ladder.sweep()
(900 s, build + solve included), same CSV row format.

NOTE: the jacsat cells in the original fill were measured on the
pre-budget-gate solver and are SUPERSEDED — re-run any jacsat cell via
`python ecdsa_ladder.py run B F jacsat` rather than quoting this run.
The final consolidated table lives in BENCHMARKS.md (repo root).
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LADDER = os.path.join(HERE, "ecdsa_ladder.py")

JOBS = [
    (8, 1.0, "jacsat"), (12, 1.0, "jacsat"),
    (8, 0.5, "jacsat"), (12, 0.5, "jacsat"),
    (8, 0.5, "cadical"), (12, 0.5, "cadical"),
    (16, 0.5, "cadical"), (20, 0.5, "cadical"),
    (8, 1.0, "cadical"), (12, 1.0, "cadical"),
    (16, 1.0, "cadical"), (20, 1.0, "cadical"),
    (24, 0.5, "cadical"), (24, 1.0, "cadical"),
    (32, 0.0, "cadical"), (32, 0.5, "cadical"), (32, 1.0, "cadical"),
]

print("b,f,solver,vars,clauses,result,sec,d_match")
for b, f, solver in JOBS:
  try:
    r = subprocess.run(
        [sys.executable, LADDER, "run", str(b), str(f), solver],
        capture_output=True, text=True, timeout=900)
    lines = r.stdout.strip().splitlines()
    print(lines[-1] if lines else "b=%d,f=%.2f,%s,ERROR: %s"
          % (b, f, solver, r.stderr.strip()[-200:]), flush=True)
  except subprocess.TimeoutExpired:
    print("b=%d,f=%.2f,solver=%s,result=TIMEOUT(900s)" % (b, f, solver), flush=True)
print("FILL-DONE", flush=True)
