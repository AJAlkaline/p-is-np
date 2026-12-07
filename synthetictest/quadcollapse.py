#!/usr/bin/env python3
"""quadcollapse.py — degree-2 algebraic closure over GF(2), encoder-driven.

The circuit encoder hands over exactly which aux variable is which gate
(no recovery pass, no driver search — cf. the BVA negative result in
BENCHMARKS.md): a linear system (XOR cones, clamps, equalities) plus a
quadratic gate table  w^cw = (u^cu)*(v^cv).  A triangular GF(2) basis
is saturated; each round, every gate's input forms are reduced to
canonical remainders and the collapse rules fire:

  u = 0        ->  w = cw
  u = 1        ->  w = v                 (gate becomes linear)
  u = v        ->  w = u                 (idempotence: u*u = u)
  u = v ^ 1    ->  w = cw                (u*(u^1) = 0)
  {u1,v1} = {u2,v2} ->  w1 = w2 ^ cw1 ^ cw2   (structural merge)

Each rule emits an affine row back into the basis; loop to a fixed
point. Poly-time and incomplete BY DESIGN (a bounded-degree system —
random 3-SAT and PHP lower bounds still apply): it shrinks the CNF
(constants, parity equivalences, gate merges) and reports the size of
the irreducible nonlinear core. It moves walls; it does not remove
them — see BENCHMARKS.md.
"""


class Basis:
  """Triangular GF(2) basis keyed by leading (highest) bit. Leading-bit
  reduction is confluent (each row's pivot is unique and every row's
  non-pivot bits are smaller), so remainders are canonical mod the span
  at any fixed basis state."""

  def __init__(self):
    self.rows = {}  # pivot bit -> (mask, c); row means XOR(mask) == c

  def reduce(self, mask, c=0):
    hi = 0
    m = mask
    rows = self.rows
    while m:
      p = m.bit_length() - 1
      r = rows.get(p)
      if r is None:
        hi |= 1 << p
        m ^= 1 << p
      else:
        m ^= r[0]
        c ^= r[1]
    return hi, c

  def add(self, mask, c):
    """True if a new independent row was added; raises on 0 == 1."""
    m, c = self.reduce(mask, c)
    if not m:
      if c:
        raise ArithmeticError("0 = 1 derived: UNSAT at root")
      return False
    self.rows[m.bit_length() - 1] = (m, c)
    return True


def collapse(nv, lin_rows, quads, max_rounds=64):
  """Fixed-point loop. Returns (basis, surviving_quads, stats)."""
  basis = Basis()
  stats = dict(lin=0, collapses=0, merges=0, rounds=0)
  for mask, c in lin_rows:
    if basis.add(mask, c):
      stats["lin"] += 1
  quads = list(quads)
  for _ in range(max_rounds):
    stats["rounds"] += 1
    changed = False
    seen = {}
    keep = []
    for (w, cw, u, cu, v, cv) in quads:
      Um, Uc = basis.reduce(1 << u, cu)
      Vm, Vc = basis.reduce(1 << v, cv)
      fired = None
      if not Um:                                    # u constant
        fired = (1 << w, cw) if Uc == 0 else ((1 << w) | Vm, cw ^ Vc)
      elif not Vm:                                  # v constant
        fired = (1 << w, cw) if Vc == 0 else ((1 << w) | Um, cw ^ Uc)
      elif Um == Vm:
        # u == v -> w = u ;  u == v^1 -> w = cw
        fired = ((1 << w) | Um, cw ^ Uc) if Uc == Vc else (1 << w, cw)
      if fired is not None:
        stats["collapses"] += 1
        changed |= basis.add(*fired)
        continue                                    # gate is now linear
      key = (min((Um, Uc), (Vm, Vc)), max((Um, Uc), (Vm, Vc)))
      if key in seen:                               # same inputs -> same output
        w2, cw2 = seen[key]
        changed |= basis.add((1 << w) | (1 << w2), cw ^ cw2)
        stats["merges"] += 1
      else:
        seen[key] = (w, cw)
        keep.append((w, cw, u, cu, v, cv))
    quads = keep
    if not changed:
      break
  return basis, quads, stats


class UF:
  """Union-find with parity: find(v) = (root, p) meaning v = root ^ p."""

  def __init__(self, n):
    self.p = list(range(n))
    self.par = [0] * n

  def find(self, x):
    path = []
    r = x
    while self.p[r] != r:
      path.append(r)
      r = self.p[r]
    c = 0
    for y in reversed(path):
      c ^= self.par[y]
      self.par[y] = c
      self.p[y] = r
    return r, c if path else 0

  def union(self, x, y, c):
    rx, cx = self.find(x)
    ry, cy = self.find(y)
    if rx == ry:
      if (cx ^ cy) != c:
        raise ArithmeticError("parity conflict: UNSAT at root")
      return
    self.p[rx] = ry
    self.par[rx] = cx ^ cy ^ c


def extract(basis, nv):
  """Constants (weight-1 rows) and parity classes (weight-2 rows)."""
  uf = UF(nv)
  consts = {}
  for m, c in basis.rows.values():
    bc = m.bit_count()
    if bc == 1:
      consts[m.bit_length() - 1] = c
    elif bc == 2:
      a = (m & -m).bit_length() - 1
      uf.union(a, m.bit_length() - 1, c)
  return uf, consts


def _class_consts(uf, consts):
  cc = {}
  for v, c in consts.items():
    r, par = uf.find(v)
    val = c ^ par
    if r in cc and cc[r] != val:
      raise ArithmeticError("constant conflict: UNSAT at root")
    cc[r] = val
  return cc


def simplify(cls, n, uf, consts):
  """Rewrite CNF modulo constants/equivalences; relabel to 0..n2-1.
  Returns (cls2, n2, lift_info) or None if a clause goes empty."""
  cc = _class_consts(uf, consts)
  idx = {}
  for v in range(n):          # assign residual indices in ORIGINAL
    r, _ = uf.find(v)         # variable order: a no-op collapse must
    if r in cc or r in idx:   # relabel to the identity, so node-count
      continue                # deltas measure the collapse, not the
    idx[r] = len(idx)         # branching-order noise

  def remap(v):
    r, par = uf.find(v)
    if r in cc:
      return None, cc[r] ^ par          # variable is a constant
    if r not in idx:
      idx[r] = len(idx)
    return idx[r], par

  out = []
  for clause in cls:
    lits = {}
    sat = False
    for (v, s) in clause:
      nv_, par = remap(v)
      if nv_ is None:
        if par == bool(s):              # literal is constant-true
          sat = True
          break
        continue                        # constant-false: drop literal
      s2 = bool(s) ^ bool(par)
      if nv_ in lits:
        if lits[nv_] != s2:
          sat = True                    # tautology
          break
      else:
        lits[nv_] = s2
    if sat:
      continue
    if not lits:
      return None
    out.append([(v_, s_) for v_, s_ in lits.items()])
  return out, len(idx), (uf, consts, idx, cc)


def lift(w2, n, lift_info):
  """Expand a residual-instance witness to the original variables."""
  uf, consts, idx, cc = lift_info
  w = 0
  for v in range(n):
    r, par = uf.find(v)
    val = (cc[r] ^ par) if r in cc else (((w2 >> idx[r]) & 1) ^ par)
    w |= val << v
  return w


def augment(cls, n, basis, max_w=3):
  """Redundant-ADDITION mode: emit the closure's narrow derived facts as
  EXTRA clauses over the ORIGINAL variable set — no substitution, no
  relabeling, so the branch-order landscape is preserved (the measured
  failure mode of substitution mode). Weight-1 rows become unit clauses,
  weight-2 rows become two (anti-)equivalence binaries, weight-3 rows
  become the 4-clause parity coset recover_xors can lift straight back
  into jacsat's GF(2) basis. Every emitted clause is a logical
  consequence of the instance (the basis is sound), so verdicts cannot
  change — only propagation strength can. Exact signed-set dedup against
  the existing clauses is NOT optional: a duplicated clause breaks the
  2^(k-1) group count recover_xors relies on. Returns (cls2, stats)."""
  have = set()
  for clause in cls:
    have.add(frozenset(clause))
  stats = dict(units=0, equivs=0, xors=0, dup=0)
  out = list(cls)

  def emit(lits):
    key = frozenset(lits)
    if key in have:
      stats["dup"] += 1
      return
    have.add(key)
    out.append(list(lits))

  for m, c in basis.rows.values():
    w = m.bit_count()
    if w == 0 or w > max_w:
      continue
    vs = []
    t = m
    while t:
      lb = t & -t
      vs.append(lb.bit_length() - 1)
      t &= t - 1
    if w == 1:
      emit([(vs[0], bool(c))])
      stats["units"] += 1
    elif w == 2:
      a, b_ = vs
      for pat in range(4):
        xa, xb = pat & 1, (pat >> 1) & 1
        if xa ^ xb == (1 ^ c):  # falsifying pattern of a^b == c
          emit([(a, not xa), (b_, not xb)])
      stats["equivs"] += 1
    else:  # w == 3: the 4-clause parity coset of a^b^c == rhs
      a, b_, c2 = vs
      for pat in range(8):
        xa, xb, xc = pat & 1, (pat >> 1) & 1, (pat >> 2) & 1
        if xa ^ xb ^ xc == (1 ^ c):
          emit([(a, not xa), (b_, not xb), (c2, not xc)])
      stats["xors"] += 1
  return out, stats
