#!/usr/bin/env python3
"""carryfirst.py — the top-down branching probe: does branching on the
HIGH structure first (top-of-chain carries / wrap-quotient bits / high
key bits) beat jacsat's native volume heuristic on the ECDSA family?

Motivation: coremap measured that the solver NEVER branches on carry
wires on its own (6% of decisions at b8, 0% at b12 — it guesses low
key bits and nonce bits), and plant_probe measured the high/low
asymmetry (known HIGH key bits prune 2x/bit, LOW only 1.7x/bit). The
open question: is that asymmetry exploitable by branch ORDER, or is it
intrinsic to the propagation structure (i.e. planting works because
planted bits are TRUE, not because of position)?

Cells (BRANCH_HOOK restricts the candidate set; winner still by
volume; hook fallback = full free set, so soundness is untouched):
  ctrl      no hook (must reproduce 155 / 1249 exactly)
  carry     carry-out wires first (quads with cw==1: cout = t2 OR t3)
  thigh     wrap-quotient high bits first (tv[i][j], j >= tb//2), then
            all slack bits, then free
  dhigh     d bits j >= b/2 first
  dlow      d bits j < b/2 first (coremap says this is ~the de facto
            native behavior — the control for restriction effects)

Razor: the tree law nodes ~= 0.305 x 2^(free d-bits) fits every
measured cell of this family. Anything substantially below
0.305 x 2^b (155-><78 at b8, 1249-><625 at b12) is new structure;
anything at/above confirms position is not the lever.

RESULT (2026-12-07, all cells d_match=True):
  cell    b8                 b12
  ctrl    155  (3.8 s)       1249  (47 s)
  dhigh   334  (7.5 s) 2.2x  6897  (510 s) 5.5x
  dlow    166  (3.5 s) 1.1x  2708  (121 s) 2.2x
  carry   TIMEOUT(150 s)     not run
  thigh   TIMEOUT(150 s)     not run
VERDICT: KILLED. No positional restriction beats native volume
ordering and the dhigh penalty GROWS with width. The plant asymmetry
is about TRUE information, not position: propagation refutes wrong low
guesses quickly (LSB->MSB carry flow), so the high bits that prune
most when KNOWN are the worst to GUESS.

  python carryfirst.py [b]     # default 8, then optionally 12
  python carryfirst.py 12 dhigh   # single cell, worker mode
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT


def masks_for(cnf, dv, b):
  carry = 0
  for (w, cw, u, cu, v, cv) in cnf.quads:
    if cw == 1:  # cout = t2 OR t3: the full-adder carry-outs
      carry |= 1 << w
  tb = len(cnf.tv[0])
  tall = thigh = 0
  for row in cnf.tv:
    for j, v in enumerate(row):
      tall |= 1 << v
      if j >= tb // 2:
        thigh |= 1 << v
  dh = sum(1 << dv[j] for j in range(b // 2, b))
  dl = sum(1 << dv[j] for j in range(b // 2))
  return carry, thigh, tall, dh, dl


def run_cell(b, f, inst, name, hook):
  cnf, dv = L.build(b, f, inst)
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  jacsat.BRANCH_HOOK = hook
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, nv, stats=st)
  dt = time.perf_counter() - t0
  jacsat.BRANCH_HOOK = None
  got = None if w is None else L.extract_d_jacsat(w, b)
  ok = got == inst[3]
  print("b=%d,f=%.1f,cell=%-5s nodes=%d sec=%.2f d_match=%s"
        % (b, f, name, st.get("nodes", -1), dt, ok), flush=True)
  assert ok, "every cell must recover the planted key"
  return st.get("nodes", -1)


def main():
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 8
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  carry, thigh, tall, dh, dl = masks_for(cnf, dv, b)
  print("carry wires: %d, slack hi/all: %d/%d bits, d hi/lo: %d/%d"
        % (carry.bit_count(), thigh.bit_count(), tall.bit_count(),
           dh.bit_count(), dl.bit_count()), flush=True)
  cells = ["ctrl", "carry", "thigh", "dhigh", "dlow"]
  budget = 150 if b <= 8 else 600
  for name in cells:
    try:
      r = subprocess.run(
          [sys.executable, os.path.abspath(__file__), str(b), name],
          capture_output=True, text=True, timeout=budget)
      lines = r.stdout.strip().splitlines()
      print(lines[-1] if lines else "cell=%s ERROR: %s"
            % (name, r.stderr.strip()[-200:]), flush=True)
    except subprocess.TimeoutExpired:
      print("b=%d,f=1.0,cell=%-5s TIMEOUT(%ds) — tree explosion"
            % (b, name, budget), flush=True)


HOOKS = {}


def _register():
  def hook_carry(free, known, vals, unsat, depth, ctx):
    return free & _M[0]

  def hook_thigh(free, known, vals, unsat, depth, ctx):
    return (free & _M[1]) or (free & _M[2])

  def hook_dhigh(free, known, vals, unsat, depth, ctx):
    return free & _M[3]

  def hook_dlow(free, known, vals, unsat, depth, ctx):
    return free & _M[4]
  HOOKS.update(carry=hook_carry, thigh=hook_thigh,
               dhigh=hook_dhigh, dlow=hook_dlow)


_M = None


def worker(b, name):
  global _M
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  _M = masks_for(cnf, dv, b)
  _register()
  run_cell(b, 1.0, inst, name, HOOKS.get(name))


if __name__ == "__main__":
  if len(sys.argv) > 2:
    worker(int(sys.argv[1]), sys.argv[2])
  else:
    main()
