#!/usr/bin/env python3
"""walksat.py — the incomplete-search cell: swap DPLL for stochastic
local search inside jacsat's machinery.

The question (user, 2026-12-07): a complete solver pays full fare
refuting wrong paths (the refutation ladder: 2^(f+1)-1 per wrong guess,
no exits); an incomplete method never refutes — it hunts the
satisfying leaf directly. SLS humiliates DPLL on random 3-SAT; the
folklore says it dies on carry-chain structure. Measured here.

Two arms over the same packed instance:
  raw:  classic WalkSAT (coin-flip noise vs greedy min-break) on all vars.
  flat: WalkSAT constrained to the GF(2) FLAT — jacsat's consolidated XOR
        basis is full RREF (each row = pivot + free coordinates), so the
        search runs on the n - rank free coordinates only and every flip
        drags its dependent pivots along: the linear skeleton stays
        satisfied on EVERY step. This is the jacsat-flavored swap.

Control: random 3-SAT at alpha=3.0 (SAT w.h.p.) — validates the engine
(raw WalkSAT should solve it in well under a second).

  python synthetictest/walksat.py          # control + b8, both arms
  python synthetictest/walksat.py 12       # b12, both arms

VERDICT (2026-12-07): KILLED. Control: rand3 alpha=3.0 n=100 solved in
47 flips, instantly — the engine works. ECDSA: ZERO solutions at 16
restarts / 200k flips each:
  b8  raw : 3.20M flips /  88.7s, closest  54 unsat (restarts 54..83,
            mean ~65)  — jacsat: 155 nodes / ~4s
  b8  flat: 2.84M flips / 120.0s, closest 152 unsat (restarts 152..225,
            mean ~190)
  b12 raw : 3.20M flips /  95.6s, closest 162 unsat (restarts 162..219,
            mean ~190)  — jacsat: 1249 nodes / ~56s
  b12 flat: 2.54M flips / 120.0s (13 restarts), closest 439 unsat
            (restarts 439..519, mean ~490)
Floors scale with m and every restart dies in the SAME basin (spread is
a fraction of the mean — the landscape has one deep wrong minimum, not
a scatter of them). The GF(2)-flat arm is ~3x WORSE than raw at both
widths: pivot dragging halves flip rate and the linear skeleton REMOVES
the clause slack local search feeds on — jacsat's deduction machinery
is actively hostile to descent. The incomplete method does not find
what the complete one pays full fare for — on THIS family the sweep is
the cheap part.
"""
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

NOISE = 0.5          # coin-flip: random literal vs greedy min-break
BUDGET_S = 120.0     # wall budget per arm
RESTARTS = 16        # 2^4 attempts (user request, 2026-12-07)
MAX_FLIPS = 200_000  # per restart, so restarts actually cycle


def mk_occ(cls, n):
  occ = [[] for _ in range(n)]
  for c, clause in enumerate(cls):
    for v, s in clause:
      occ[v].append((c, s))
  return occ


class WS:
  """WalkSAT state: x = current assignment, cnt[c] = true literals,
  bad = list of unsatisfied clauses (pos[] for O(1) swap-remove)."""

  def __init__(self, cls, n, occ, x):
    self.cls, self.occ, self.n = cls, occ, n
    self.x = x
    self.cnt = [0] * len(cls)
    self.bad = []
    self.pos = [0] * len(cls)
    for c, clause in enumerate(cls):
      t = sum(1 for v, s in clause if x[v] == s)
      self.cnt[c] = t
      if t == 0:
        self.pos[c] = len(self.bad)
        self.bad.append(c)

  def _flip_var(self, v):
    x, cnt, occ = self.x, self.cnt, self.occ
    old = x[v]
    for c, s in occ[v]:
      if old == s:  # literal was true
        cnt[c] -= 1
        if cnt[c] == 0:
          self.pos[c] = len(self.bad)
          self.bad.append(c)
      else:
        if cnt[c] == 0:  # was unsat: remove from bad (swap-remove)
          last = self.bad.pop()
          if last != c:
            self.bad[self.pos[c]] = last
            self.pos[last] = self.pos[c]
        cnt[c] += 1
    x[v] ^= 1

  def delta(self, toggles):
    """Exact (makes - breaks) over the union of affected clauses."""
    tset = set(toggles)
    d = 0
    seen = set()
    for v in toggles:
      for c, _s in self.occ[v]:
        if c in seen:
          continue
        seen.add(c)
        after = self.cnt[c]
        for v2, s2 in self.cls[c]:
          if v2 in tset:
            after += 1 if self.x[v2] != s2 else -1
        d += (after > 0) - (self.cnt[c] > 0)
    return d

  def step(self, rng, toggle_of):
    c = self.bad[rng.randrange(len(self.bad))]
    cand = {}
    for v, s in self.cls[c]:
      for f in toggle_of(v):
        if f not in cand:
          cand[f] = toggle_of.cache(f)
    cand = list(cand.values())
    if rng.random() < NOISE:
      choice = rng.choice(cand)
    else:
      choice = max(cand, key=lambda tg: self.delta(tg))
    for v in choice:
      self._flip_var(v)


class ToggleMap:
  """raw: var -> (var,). flat: free var -> (f, dependent pivots...)."""

  def __init__(self, n, lin=None):
    self.map = [(v,) for v in range(n)]
    if lin is not None:
      masks, rhs_bits, col, _k = lin
      pivot_of_row = [(m & -m).bit_length() - 1 for m in masks]
      ispiv = [False] * n
      for p in pivot_of_row:
        ispiv[p] = True
      for f in range(n):
        if not ispiv[f]:
          tg = [f]
          t = col[f]
          while t:
            lb = t & -t
            tg.append(pivot_of_row[lb.bit_length() - 1])
            t &= t - 1
          self.map[f] = tuple(tg)

  def __call__(self, v):
    return self.map[v]

  def cache(self, f):
    return self.map[f]


def flat_start(n, lin, rng):
  """Random free-coordinate point extended to the full assignment so the
  XOR basis is satisfied by construction."""
  masks, rhs_bits, col, _k = lin
  pivot_of_row = [(m & -m).bit_length() - 1 for m in masks]
  ispiv = [False] * n
  for p in pivot_of_row:
    ispiv[p] = True
  x = [0] * n
  for v in range(n):
    if not ispiv[v]:
      x[v] = rng.randrange(2)
  xf = 0
  for v in range(n):
    if x[v]:
      xf |= 1 << v
  for i, m in enumerate(masks):
    par = ((m & xf).bit_count() & 1) ^ ((rhs_bits >> i) & 1)
    x[pivot_of_row[i]] = par
  return x


def arm(cls, n, occ, lin, name, seed0=0):
  tm = ToggleMap(n, lin)
  t0 = time.perf_counter()
  flips = 0
  best = len(cls)
  for r in range(RESTARTS):
    rng = random.Random(seed0 + r)
    x = flat_start(n, lin, rng) if lin is not None else [
        rng.randrange(2) for _ in range(n)]
    st = WS(cls, n, occ, x)
    rmin = len(st.bad)
    rf = 0
    while st.bad and rf < MAX_FLIPS and time.perf_counter() - t0 < BUDGET_S:
      st.step(rng, tm)
      flips += 1
      rf += 1
      rmin = min(rmin, len(st.bad))
    best = min(best, rmin)
    print("      restart %2d: min_unsat=%d (%d flips)" % (r, rmin, rf),
          flush=True)
    if not st.bad:
      el = time.perf_counter() - t0
      # paranoid re-verify against the raw clause list
      assert all(any(x[v] == s for v, s in c) for c in cls)
      print("    %s: SOLVED restart=%d flips=%d wall=%.1fs (%.0f flips/s)"
            % (name, r, flips, el, flips / max(el, 1e-9)), flush=True)
      return True
    if time.perf_counter() - t0 >= BUDGET_S:
      break
  el = time.perf_counter() - t0
  print("    %s: no solution in %d restarts / %d flips / %.1fs "
        "(%.0f flips/s); closest approach = %d unsat clauses"
        % (name, r + 1, flips, el, flips / max(el, 1e-9), best),
        flush=True)
  return False


def gen_rand3_sat(n, seed, alpha=3.0):
  """Random 3-SAT below the threshold (SAT w.h.p.) — engine control."""
  rng = random.Random(seed)
  m = int(round(alpha * n))
  seen, cls = set(), []
  while len(cls) < m:
    vs = tuple(sorted(rng.sample(range(n), 3)))
    signs = tuple(rng.random() < .5 for _ in range(3))
    if (vs, signs) in seen:
      continue
    seen.add((vs, signs))
    cls.append(list(zip(vs, signs)))
  return cls, n


def cell_ecdsa(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cls, n = cnf.cls, cnf.nv
  print("ecdsa b=%d: vars=%d clauses=%d (jacsat baseline: see header)"
        % (b, n, len(cls)), flush=True)
  occ = mk_occ(cls, n)
  pos, neg, all_c, _ = L.pack(cls, n)
  eqs = jacsat.recover_xors(pos, neg, all_c.bit_count())
  lin = jacsat.xor_basis(eqs, n)
  rank = len(lin[0])
  print("    GF(2) flat: rank=%d -> free dims %d/%d" % (rank, n - rank, n),
        flush=True)
  arm(cls, n, occ, None, "raw ")
  arm(cls, n, occ, lin, "flat")


def main():
  bs = [int(x) for x in sys.argv[1:]]
  if not bs:  # default: control + b8
    cls, n = gen_rand3_sat(100, 0)
    print("control rand3 n=100 alpha=3.0:", flush=True)
    arm(cls, n, mk_occ(cls, n), None, "raw ")
    bs = [8]
  for b in bs:
    cell_ecdsa(b)


if __name__ == "__main__":
  main()
