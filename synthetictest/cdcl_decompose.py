#!/usr/bin/env python3
"""cdcl_decompose.py — what actually carries CaDiCaL on the b=16 cell?

CaDiCaL solves ecdsa b16/f=1.0 in ~28 s while jacsat needs 19,985 nodes
/ 1953 s. "CDCL wins because of conflict learning" is an assertion; the
alternative hypothesis is that CaDiCaL's PREPROCESSING (bounded variable
elimination, subsumption, blocked clauses, probing, and its own XOR /
Gaussian-elimination layer) shrinks the instance before/around the
search. This script decomposes the gap by selectively disabling
simplification stages (option names verified against strings embedded
in the bundled pysolvers binary):

  default        — full CaDiCaL 1.9.5 (baseline)
  no-pre         — preprocess=0: initial simplification rounds off
  no-inproc      — inprocess=0: insearch simplification off
  no-pre-inproc  — both off: closest CaDiCaL gets to raw CDCL search
  no-elim        — elim=0: bounded variable elimination off
  no-gf2         — gauss=0, xor=0: no Gaussian elimination / XOR layer

Each config runs as a subprocess (300 s cap). One line per cell:
config,sec,d_match[,stats]. Single-seed chaos caveat applies (CaDiCaL
b16 cells ranged 8.9-868 s across f in the ladder).

  python synthetictest/cdcl_decompose.py            # driver: all configs
  python synthetictest/cdcl_decompose.py CELL <cfg>  # one cell (internal)
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

CONFIGS = {
    "default": {},
    "no-pre": {"preprocess": 0},
    "no-inproc": {"inprocess": 0},
    "no-pre-inproc": {"preprocess": 0, "inprocess": 0},
    "no-elim": {"elim": 0},
    "no-gf2": {"gauss": 0, "xor": 0},
}


def cell(cfg):
  import ecdsa_ladder as L
  from pysat.solvers import Cadical195
  b = 16
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  d_true = inst[3]
  clauses = [[(v + 1) if s else -(v + 1) for v, s in c] for c in cnf.cls]
  s = Cadical195(bootstrap_with=clauses)
  if cfg:
    s.configure(cfg)
  t0 = time.perf_counter()
  sat = s.solve()
  el = time.perf_counter() - t0
  got = None
  if sat:
    model = s.get_model()
    got = sum((1 << j) for j in range(b) if model[j] > 0)
  stats = ""
  try:
    acc = s.accum_stats()
    if isinstance(acc, dict):
      stats = "," + ",".join("%s=%s" % kv for kv in acc.items())
  except Exception:
    pass
  s.delete()
  print("cfg=%s,sec=%.1f,d_match=%s%s"
      % (cfg or "default", el, got == d_true if got is not None else "-",
         stats), flush=True)


def driver():
  for name, cfg in CONFIGS.items():
    arg = ";".join("%s=%s" % kv for kv in cfg.items())
    try:
      r = subprocess.run(
          [sys.executable, os.path.abspath(__file__), "CELL", arg],
          capture_output=True, text=True, timeout=300)
      lines = r.stdout.strip().splitlines()
      print(lines[-1] if lines else "cfg=%s,ERROR: %s"
          % (name, r.stderr.strip()[-160:]), flush=True)
    except subprocess.TimeoutExpired:
      print("cfg=%s,TIMEOUT(300s)" % name, flush=True)


if __name__ == "__main__":
  if len(sys.argv) >= 3 and sys.argv[1] == "CELL":
    arg = sys.argv[2]
    cell({k: int(v) for k, _, v in (p.partition("=")
          for p in arg.split(";"))} if arg else {})
  else:
    driver()
