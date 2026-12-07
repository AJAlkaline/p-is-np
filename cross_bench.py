#!/usr/bin/env python3
"""cross_bench.py — head-to-head: jacsat vs the zizorobotics/pvsnp
degree-4 GF(3) closure engine, each on the other's own instances.

Cells:
  A. jacsat on their 100-variable 3-SAT challenge CNF (their engine:
     1622.6 s / 56.2 GB on a 16-thread Ryzen, per their run_log.txt).
  B. Their public reference engine (run_challenge.py, unchanged) on
     jacsat's UNSAT gate instances (Tseitin, pigeonhole) and on a small
     random phase-transition 3-SAT — the families with known polynomial-
     calculus degree lower bounds (Grigoriev '98; Razborov '98;
     Alekhnovich-Razborov '01).
  C. Their published challenge witness, re-verified independently.

Their engine runs as a subprocess with a hard timeout (its monomial
space is O(n^4); memory blowups are contained to the child process).
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jacsat
from calibrate import gen, gen_rand3, pack, dimacs_cls

HERE = os.path.dirname(os.path.abspath(__file__))
CHAL = os.path.join(HERE, "pvsnp-github", "experiments",
                    "100-Variable-3SAT-Challenge")
CELL_TIMEOUT = 240  # seconds per engine cell


def read_cnf(path):
  n, cls = None, []
  for line in open(path):
    t = line.split()
    if not t or t[0] in ("c", "%"):
      continue
    if t[0] == "p":
      n = int(t[2])
    else:
      lits = [int(x) for x in t if x != "0"]
      if lits:
        cls.append([(abs(l) - 1, l > 0) for l in lits])
  return cls, n


def write_dimacs(cls, n, path):
  with open(path, "w") as f:
    f.write("p cnf %d %d\n" % (n, len(cls)))
    for clause in dimacs_cls(cls):
      f.write(" ".join(str(l) for l in clause) + " 0\n")


def run_jacsat(cls, n, label):
  pos, neg, all_c, n = pack(cls, n)
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, n)
  dt = time.perf_counter() - t0
  ok = (w is None) or (jacsat.sat_mask(pos, neg, w, n) == all_c)
  print("jacsat,%s,vars=%d,clauses=%d,verdict=%s,sec=%.4f,witness_ok=%s"
        % (label, n, len(cls), "SAT" if w is not None else "UNSAT", dt, ok),
        flush=True)
  return w


def run_theirs(path, label, n):
  t0 = time.perf_counter()
  try:
    out = subprocess.run(
        [sys.executable, os.path.join(CHAL, "run_challenge.py"), path],
        capture_output=True, text=True, timeout=CELL_TIMEOUT,
        cwd=CHAL)
    res = json.loads(out.stdout)
    print("pvsnp_engine,%s,vars=%d,verdict=%s,probes=%s,mult=%s,sec=%.2f"
          % (label, n, res["verdict"], res.get("probes"),
             res.get("multiplications"), time.perf_counter() - t0),
          flush=True)
  except subprocess.TimeoutExpired:
    print("pvsnp_engine,%s,vars=%d,verdict=TIMEOUT(%ds),sec=%.1f"
          % (label, n, CELL_TIMEOUT, time.perf_counter() - t0), flush=True)
  except Exception as e:
    print("pvsnp_engine,%s,vars=%d,verdict=ERROR(%s),sec=%.1f"
          % (label, n, type(e).__name__, time.perf_counter() - t0),
          flush=True)


# --- A. jacsat on their 100-variable challenge -----------------------------
cls, n = read_cnf(os.path.join(CHAL, "challenge_100v_400c.cnf"))
run_jacsat(cls, n, "their_challenge_100v400c")

# --- C. their published witness, re-verified -------------------------------
sol = []
for line in open(os.path.join(CHAL, "solution.txt")):
  t = line.split()
  if t and t[0] == "v":
    sol += [int(x) for x in t[1:] if x != "0"]
ok = all(any((sol[abs(l) - 1] > 0) == (l > 0)
             for l in [(v + 1) if s else -(v + 1) for v, s in clause])
         for clause in cls)
print("their_witness_recheck,challenge_100v400c,valid=%s" % ok, flush=True)

# --- B. their engine on jacsat-side instances ------------------------------
tmp = os.path.join(HERE, "_cross_bench_tmp.cnf")

# small random 3-SAT, first SAT-by-jacsat seed so both engines can answer
cls, n = None, 20
for seed in range(20):
  c0, n0 = gen_rand3(20, seed)
  if jacsat.solve(*pack(c0, n0)) is not None:
    cls, n, sd = c0, n0, seed
    break
write_dimacs(cls, n, tmp)
print("cell,rand3_20v_seed%d,vars=%d,clauses=%d (jacsat: SAT)" % (sd, n, len(cls)),
      flush=True)
run_theirs(tmp, "rand3_20v", n)

for fam, param, seed in (("tseitin", 8, 0), ("tseitin", 12, 0),
                         ("tseitin", 16, 0), ("tseitin", 24, 0),
                         ("php", 4, 0), ("php", 5, 0)):
  cls, n = gen(fam, param, seed)
  run_jacsat(cls, n, "%s_%s" % (fam, param))
  write_dimacs(cls, n, tmp)
  run_theirs(tmp, "%s_%s" % (fam, param), n)

os.remove(tmp)
