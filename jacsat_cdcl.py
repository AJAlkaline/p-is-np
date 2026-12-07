#!/usr/bin/env python3
"""
jacsat_cdcl.py — CDCL prototype in jacsat's bitmask world. Experiment,
not a replacement: what does clause learning do to jacsat's rand3 wall?

Dual representation: column masks (pos/neg, widened one bit per learned
clause) drive bit-parallel BCP; row lists serve conflict analysis.
1UIP learning, non-chronological backjumping, VSIDS-lite activity
branching, phase saving, geometric restarts.

By design the structure-recovery passes (XOR / counting / Newton) do NOT
run here — pure BCP + learning drives the search — so Tseitin/PHP-family
instances expose exactly what CDCL alone gives up. Production shape
would be structure recovery at the root + CDCL below.

  python jacsat_cdcl.py    # self-test vs jacsat as oracle
"""
import jacsat


def solve_cdcl(cls, n, max_conflicts=2_000_000, debug=0):
  """cls = [[(var, sign), ...], ...]. Returns assignment int or None."""
  rows = []
  pos = [0] * n
  neg = [0] * n

  def add_clause(lits):
    c = len(rows)
    dedup = {}
    for l in lits:
      dedup.setdefault(l[0], l)
    rows.append(list(dedup.values()))
    for v, s in dedup.values():
      (pos if s else neg)[v] |= 1 << c
    return c

  for c in cls:
    add_clause(c)

  all_v = (1 << n) - 1
  known = vals = 0
  trail = []                    # (var, value, level, reason_clause)
  lvl_of = [-1] * n
  reason = [-1] * n
  activity = [0.0] * n
  saved = 0                     # phase saving: last assigned polarity
  level = 0
  conflicts = 0
  restart_at = 100

  def bcp():
    """Bit-parallel BCP. Returns ("sat"|"ok"|"conflict", payload);
    implications applied with their reason clauses recorded."""
    nonlocal known, vals
    all_c = (1 << len(rows)) - 1
    while True:
      sat = 0
      t = known
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        sat |= pos[v] if vals & lb else neg[v]
        t &= t - 1
      unsat = all_c ^ sat
      if unsat == 0:
        return "sat", None
      c0 = c1 = ovf = 0
      t = all_v & ~known
      while t:
        lb = t & -t
        lit = (pos[lb.bit_length() - 1] | neg[lb.bit_length() - 1]) & unsat
        carry = c0 & lit
        c0 ^= lit
        carry2 = c1 & carry
        c1 ^= carry
        ovf |= carry2
        t &= t - 1
      empty = unsat & ~(c0 | c1 | ovf)
      if empty:
        return "conflict", rows[(empty & -empty).bit_length() - 1]
      units = unsat & c0 & ~c1 & ~ovf
      if not units:
        return "ok", None
      t = all_v & ~known
      batch = []
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        fp, fn = pos[v] & units, neg[v] & units
        if fp and fn:
          # opposing unit clauses on v: the resolvent is falsified
          cp = rows[(fp & -fp).bit_length() - 1]
          cn = rows[(fn & -fn).bit_length() - 1]
          res = {}
          for l in cp + cn:
            if l[0] != v:
              res.setdefault(l[0], l)
          return "conflict", list(res.values())
        if fp:
          batch.append((v, 1, (fp & -fp).bit_length() - 1))
        elif fn:
          batch.append((v, 0, (fn & -fn).bit_length() - 1))
        t &= t - 1
      for v, val, rsn in batch:
        known |= 1 << v
        vals = (vals | (1 << v)) if val else (vals & ~(1 << v))
        lvl_of[v] = level
        reason[v] = rsn
        trail.append((v, val, level, rsn))

  def analyze(conf):
    """1UIP: resolve the conflict with reasons of current-level literals,
    most-recently-assigned first, until one current-level literal remains."""
    if debug > 99:
      print("   analyze: conf=%s levels=%s" %
            (conf, [lvl_of[v] for v, _ in conf]))
    learnt = list(conf)
    seen = set(v for v, _ in learnt)
    cnt = sum(1 for v, _ in learnt if lvl_of[v] == level)
    i = len(trail) - 1
    while cnt > 1 and i >= 0:
      v, _, lvl, rsn = trail[i]
      i -= 1
      if lvl != level or v not in seen:
        continue
      if rsn < 0:
        continue  # decision variable: never resolved (defensive guard)
      if debug > 99:
        print("     resolve var %d lvl %d reason %s" % (v, lvl, rsn))
      seen.discard(v)
      learnt = [l for l in learnt if l[0] != v]
      for w, s2 in rows[rsn]:
        if w != v and w not in seen:
          seen.add(w)
          learnt.append((w, s2))
      cnt = sum(1 for v2, _ in learnt if lvl_of[v2] == level)
    back = 0
    for v2, _ in learnt:
      if lvl_of[v2] != level and lvl_of[v2] > back:
        back = lvl_of[v2]
    return learnt, back

  def backjump(back):
    nonlocal known, vals, level, saved
    while trail and trail[-1][2] > back:
      v, val, _, _ = trail.pop()
      known &= ~(1 << v)
      vals &= ~(1 << v)
      saved = (saved | (1 << v)) if val else (saved & ~(1 << v))
      lvl_of[v] = -1
      reason[v] = -1
    level = back

  while True:
    status, payload = bcp()
    if status == "sat":
      return vals
    if status == "ok":
      if known == all_v:
        return vals
      if conflicts >= restart_at and level > 0:
        backjump(0)
        restart_at = int(restart_at * 1.5)
        continue
      best, bestact = -1, -1.0
      t = all_v & ~known
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        if activity[v] > bestact:
          bestact, best = activity[v], v
        t &= t - 1
      level += 1
      val = (saved >> best) & 1
      known |= 1 << best
      vals = (vals | (1 << best)) if val else (vals & ~(1 << best))
      lvl_of[best] = level
      reason[best] = -1
      trail.append((best, val, level, -1))
      continue
    # conflict
    if level == 0:
      return None
    learnt, back = analyze(payload)
    if debug and conflicts < debug:
      print("conflict #%d level=%d learnt=%s back=%d" %
            (conflicts, level, learnt, back))
    add_clause(learnt)
    for v, _ in learnt:
      activity[v] += 1.0
    if conflicts % 256 == 255:
      activity = [a * 0.5 for a in activity]
    backjump(back)
    conflicts += 1
    if conflicts >= max_conflicts:
      return None  # safety valve


if __name__ == "__main__":
  import random

  def gen_rand3(n, seed):
    rng = random.Random(seed)
    m = int(round(4.26 * n))
    seen, cls = set(), []
    while len(cls) < m:
      vs = tuple(sorted(rng.sample(range(n), 3)))
      sg = tuple(rng.random() < .5 for _ in range(3))
      if (vs, sg) in seen:
        continue
      seen.add((vs, sg))
      cls.append(list(zip(vs, sg)))
    return cls, n

  def pack(cls, n):
    pos = [0] * n
    neg = [0] * n
    for c, clause in enumerate(cls):
      for v, s in clause:
        (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << len(cls)) - 1, n

  bad = 0
  for seed in range(30):
    cls, n = gen_rand3(18, 1000 + seed)
    w = solve_cdcl(cls, n)
    ref = jacsat.solve(*pack(cls, n))
    if (w is None) != (ref is None):
      bad += 1
      print("MISMATCH seed", seed)
    elif w is not None and not all(any((w >> v) & 1 == int(s) for v, s in c) for c in cls):
      bad += 1
      print("BAD WITNESS seed", seed)
  print("self-test (jacsat oracle, 30 instances):", "PASS" if bad == 0 else "FAIL %d" % bad)
