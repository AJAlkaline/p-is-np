"""jacsat — a GF(2) Jacobian SAT solver in pure Python (no dependencies).

    python jacsat.py instance.cnf      # or run with no args for a demo

Clauses live in column-major bitmasks: pos[v] / neg[v] are m-bit ints whose
bit c says variable v appears positively / negatively in clause c, so every
clause is tested at once per bitwise operation. On top of that:

  1. XOR recovery  — clause groups whose falsifying patterns form a parity
     coset are literally one GF(2) equation (Tseitin collapses to pure
     linear algebra; XOR gates in circuits are recovered exactly).
  1b. Counting     — disjoint all-positive clauses are lower bounds and
     all-negative binary-clause cliques are upper bounds; when the sums
     telescope to a contradiction the instance is UNSAT by pure integer
     counting (a cutting-planes fragment — this cracks pigeonhole).
  2. Propagation   — bit-parallel unit propagation plus Gaussian elimination
     over the recovered linear subsystem (full elimination at the root,
     cheap equation scans below it), interleaved to a fixpoint.
  3. Newton probe  — the clause-satisfaction map is linearized over GF(2)
     (prefix/suffix ORs give the exact Boolean differences); steps solve
     J·dx = y, with sparse nullspace-equivalent steps scored by the exact
     residual when the linearization stalls.
  4. Search        — DPLL on the most-constraining free variable, closed
     out by a bit-parallel truth-table leaf solver.
"""


def recover_xors(pos, neg, m):
  """Group clauses by variable support; a group of 2^(k-1) clauses over k
  vars whose falsifying patterns share one parity class is exactly the
  GF(2) equation XOR(support) = 1 ^ parity. Sound by construction."""
  sup = {}
  for v in range(len(pos)):
    t = pos[v] | neg[v]
    while t:
      lb = t & -t
      sup[lb.bit_length() - 1] = sup.get(lb.bit_length() - 1, 0) | (1 << v)
      t &= t - 1
  groups = {}
  for c, s in sup.items():
    groups.setdefault(s, []).append(c)
  eqs = []
  for s, cs in groups.items():
    k = s.bit_count()
    if not k or len(cs) != 1 << (k - 1):
      continue
    pats = set()
    for c in cs:
      cb = 1 << c
      i = p = 0
      t = s
      while t:  # falsifying pattern: bit i set iff var i appears negated
        lb = t & -t
        if neg[lb.bit_length() - 1] & cb:
          p |= 1 << i
        i += 1
        t &= t - 1
      pats.add(p)
    pars = {p.bit_count() & 1 for p in pats}
    if len(pats) == len(cs) and len(pars) == 1:
      eqs.append((s, 1 ^ pars.pop()))
  return eqs


def counting_contradiction(pos, neg, all_c, n):
  """Integer (not GF(2)) linear structure, recovered from the clauses:
  disjoint all-positive clauses give lower bounds Sigma >= 1, cliques of
  all-negative binary clauses give upper bounds Sigma <= 1. If a disjoint
  lower bounds and b disjoint upper bounds cover exactly the same variables
  and a > b, summing yields a <= Sigma x <= b < a: UNSAT by pure counting
  (a small fragment of cutting planes — this is what cracks pigeonhole).
  Sound by construction: every check is verified exactly."""
  m = all_c.bit_count()
  sup = [0] * m
  cnt_pos = [0] * m
  cnt_neg = [0] * m
  for v in range(n):
    bv = 1 << v
    for col, cnt in ((pos[v], cnt_pos), (neg[v], cnt_neg)):
      t = col
      while t:
        lb = t & -t
        c = lb.bit_length() - 1
        sup[c] |= bv
        cnt[c] += 1
        t &= t - 1

  # At-least-one constraints, greedily filtered to a disjoint family
  alo = []
  covered = 0
  for c in range(m):
    if cnt_neg[c] == 0 and cnt_pos[c] >= 1 and not sup[c] & covered:
      alo.append(sup[c])
      covered |= sup[c]

  # At-most-one constraints: exclusion cliques from all-negative 2-clauses
  adj = [0] * n
  for c in range(m):
    if cnt_pos[c] == 0 and cnt_neg[c] == 2:
      s = sup[c]
      lb = s & -s
      u, v = lb.bit_length() - 1, (s ^ lb).bit_length() - 1
      adj[u] |= 1 << v
      adj[v] |= 1 << u
  cliques = set()
  for v in range(n):
    if not adj[v]:
      continue
    cand = (1 << v) | adj[v]
    t = cand
    ok = True
    while t:  # verify every member excludes every other member
      lb = t & -t
      if (adj[lb.bit_length() - 1] | lb) & cand != cand:
        ok = False
        break
      t &= t - 1
    if ok:
      cliques.add(cand)

  amo = []
  covered = 0
  for cand in sorted(cliques):
    if not cand & covered:
      amo.append(cand)
      covered |= cand

  cov_l = cov_u = 0
  for s in alo:
    cov_l |= s
  for s in amo:
    cov_u |= s
  return bool(alo) and bool(amo) and cov_l == cov_u and len(alo) > len(amo)


def rref(rows, n):
  """In-place Gauss-Jordan over GF(2); a row holds variable bits plus the
  rhs at bit n. Returns {pivot_var: row_index}."""
  pivots = {}
  pr = 0
  for v in range(n):
    b = 1 << v
    sel = next((r for r in range(pr, len(rows)) if rows[r] & b), -1)
    if sel < 0:
      continue
    rows[pr], rows[sel] = rows[sel], rows[pr]
    for r in range(len(rows)):
      if r != pr and rows[r] & b:
        rows[r] ^= rows[pr]
    pivots[v] = pr
    pr += 1
    if pr == len(rows):
      break
  return pivots


def linear_step(eqs, known, vals, n):
  """Reduce the linear subsystem by the current assignment and eliminate.
  Returns (forced_known, forced_vals), or None on a 0 = 1 contradiction."""
  rows = []
  for em, rhs in eqs:
    un = em & ~known
    if un == 0:
      if ((em & vals).bit_count() & 1) != rhs:
        return None
    else:
      r = rhs ^ ((em & known & vals).bit_count() & 1)
      rows.append(un | (r << n))
  rref(rows, n)
  fk = fv = 0
  for row in rows:
    lhs = row & ((1 << n) - 1)
    if lhs == 0:
      if (row >> n) & 1:
        return None
    elif lhs & (lhs - 1) == 0:
      fk |= lhs
      if (row >> n) & 1:
        fv |= lhs
  return fk, fv


def xor_scan(eqs, known, vals):
  """Cheap unit propagation over the linear equations (used below the root,
  where full elimination is too expensive — the CryptoMiniSat split).
  Returns (forced_known, forced_vals) or None on a parity conflict."""
  fk = fv = 0
  for em, rhs in eqs:
    un = em & ~known
    if un == 0:
      if ((em & vals).bit_count() & 1) != rhs:
        return None
    elif un & (un - 1) == 0:
      need = rhs ^ ((em & known & vals).bit_count() & 1)
      if fk & un and (1 if fv & un else 0) != need:
        return None
      fk |= un
      if need:
        fv |= un
  return fk, fv


def sat_mask(pos, neg, x, n):
  """m-bit mask of clauses satisfied by assignment x."""
  s = 0
  for v in range(n):
    s |= pos[v] if (x >> v) & 1 else neg[v]
  return s


def residual(pos, neg, all_c, n, x):
  """Number of clauses falsified by assignment x."""
  return (all_c ^ sat_mask(pos, neg, x, n)).bit_count()


def propagate(pos, neg, all_c, n, eqs, known, vals, root=False):
  """Fixpoint of bit-parallel BCP and GF(2) linear forcing.
  Returns (known, vals, unsat) or None on conflict."""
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
      return known, vals, unsat

    # 3-bit-plane ripple counter: literal count of every unsat clause at once
    free = ((1 << n) - 1) & ~known
    c0 = c1 = ovf = 0
    t = free
    while t:
      lb = t & -t
      lit = (pos[lb.bit_length() - 1] | neg[lb.bit_length() - 1]) & unsat
      carry = c0 & lit
      c0 ^= lit
      carry2 = c1 & carry
      c1 ^= carry
      ovf |= carry2
      t &= t - 1
    if unsat & ~(c0 | c1 | ovf):
      return None  # empty clause

    new_k = new_v = 0
    units = unsat & c0 & ~c1 & ~ovf
    t = free
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      fp, fn = pos[v] & units, neg[v] & units
      if fp and fn:
        return None
      if fp:
        if new_k & lb and not new_v & lb:
          return None
        new_k |= lb
        new_v |= lb
      elif fn:
        if new_k & lb and new_v & lb:
          return None
        new_k |= lb
      t &= t - 1

    if new_k == 0:  # BCP stalled -> linear reasoning
      out = (
          linear_step(eqs, known, vals, n)
          if root
          else xor_scan(eqs, known, vals)
      )
      if out is None:
        return None
      new_k, new_v = out
      if new_k == 0:
        return known, vals, unsat

    known |= new_k
    vals = (vals & ~new_k) | (new_v & new_k)


def solve_null(J, y, n):
  """Solve J·dx = y over GF(2) from column masks; returns the particular
  solution (free variables = 0) plus a nullspace basis."""
  act = y
  for v in range(n):
    act |= J[v]
  rows = []
  t = act
  while t:
    lb = t & -t
    r_idx = lb.bit_length() - 1
    row = 0
    for v in range(n):
      if (J[v] >> r_idx) & 1:
        row |= 1 << v
    if (y >> r_idx) & 1:
      row |= 1 << n
    rows.append(row)
    t &= t - 1
  pivots = rref(rows, n)
  dx = 0
  for v, r in pivots.items():
    if (rows[r] >> n) & 1:
      dx |= 1 << v
  nulls = []
  for f in range(n):
    if f not in pivots:
      w = 1 << f
      for v, r in pivots.items():
        if (rows[r] >> f) & 1:
          w |= 1 << v
      nulls.append(w)
  return dx, nulls


def newton(pos, neg, all_c, n, known, vals, steps=6):
  """GF(2) Newton descent. The Jacobian is the exact Boolean difference of
  the clause-satisfaction map (prefix/suffix ORs in O(n)); each candidate
  step — the particular solution and its sparsest nullspace-equivalent
  alternatives — is scored by the exact residual, and a step is taken only
  if it strictly improves. First stall aborts the probe."""
  free = ((1 << n) - 1) & ~known
  x = vals & known
  for _ in range(steps):
    act = [pos[v] if (x >> v) & 1 else neg[v] for v in range(n)]
    pre = [0] * (n + 1)
    for v in range(n):
      pre[v + 1] = pre[v] | act[v]
    y = all_c ^ pre[n]
    if y == 0:
      return x
    suf = 0
    J = [0] * n
    for v in range(n - 1, -1, -1):
      other = pre[v] | suf
      J[v] = (other | pos[v]) ^ (other | neg[v])
      suf |= act[v]
    dx, nulls = solve_null(J, y, n)
    dx &= free
    nulls.sort(key=int.bit_count)
    err = y.bit_count()
    best_d = None
    for d in [dx] + [(dx ^ w) & free for w in nulls[:12]]:
      e = residual(pos, neg, all_c, n, x ^ d)
      if e < err:
        best_d, err = d, e
    if best_d is None:
      return None  # non-linear barrier: no strictly improving step
    x ^= best_d
    if err == 0:
      return x
  return None


def leaf(pos, neg, unsat, free, n):
  """Exact bit-parallel truth-table sweep over <= ~16 free variables:
  every candidate assignment is one bit in a giant integer."""
  total = 1 << free.bit_count()
  alive = (1 << total) - 1
  tt = {}
  i = 0
  t = free
  while t:
    lb = t & -t
    stride = 1 << i
    m = ((1 << stride) - 1) << stride
    span = stride * 2
    while span < total:
      m |= m << span
      span *= 2
    tt[lb.bit_length() - 1] = m
    i += 1
    t &= t - 1
  t = unsat
  while t and alive:
    cb = t & -t
    cm = 0
    u = free
    while u:
      lb = u & -u
      v = lb.bit_length() - 1
      if pos[v] & cb:
        cm |= tt[v]
      elif neg[v] & cb:
        cm |= alive & ~tt[v]
      u &= u - 1
    alive &= cm
    t &= t - 1
  if not alive:
    return None
  u = (alive & -alive).bit_length() - 1
  x = 0
  i = 0
  t = free
  while t:
    lb = t & -t
    if (u >> i) & 1:
      x |= lb
    i += 1
    t &= t - 1
  return x


def solve(pos, neg, all_c, n, newton_steps=6, leaf_vars=16):
  """Full pipeline: XOR recovery -> BCP + GF(2) forcing -> Newton probe ->
  DPLL on the most-constraining free variable -> truth-table leaves."""
  eqs = recover_xors(pos, neg, all_c.bit_count())
  if counting_contradiction(pos, neg, all_c, n):
    return None  # UNSAT by pure integer counting (e.g. pigeonhole)
  all_v = (1 << n) - 1

  def search(known, vals, depth=0):
    out = propagate(pos, neg, all_c, n, eqs, known, vals, root=(depth == 0))
    if out is None:
      return None
    known, vals, unsat = out
    if unsat == 0:
      return vals & known
    free = all_v & ~known
    if newton_steps and (depth == 0 or unsat.bit_count() <= 24):
      w = newton(pos, neg, all_c, n, known, vals, newton_steps)
      if w is not None:
        return w
    if free.bit_count() <= leaf_vars:
      r = leaf(pos, neg, unsat, free, n)
      return None if r is None else (vals & known) | r
    best, score = 0, -1
    t = free
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      s = ((pos[v] | neg[v]) & unsat).bit_count()
      if s > score:
        best, score = lb, s
      t &= t - 1
    r = search(known | best, vals | best, depth + 1)
    return r if r is not None else search(known | best, vals & ~best, depth + 1)

  return search(0, 0)


def load_dimacs(path):
  """Parse a DIMACS .cnf file into (pos, neg, all_c, n)."""
  pos, neg, m = [], [], 0
  cur = []

  def flush():
    nonlocal m, cur
    for v, s in cur:
      while v >= len(pos):
        pos.append(0)
        neg.append(0)
      (pos if s else neg)[v] |= 1 << m
    m += 1
    cur = []

  for line in open(path):
    if line.startswith(("c", "p", "%")):
      continue
    for tok in line.split():
      lit = int(tok)
      if lit == 0:
        if cur:
          flush()
      else:
        cur.append((abs(lit) - 1, lit > 0))
  if cur:
    flush()
  return pos, neg, (1 << m) - 1, len(pos)

def solve_no_branch(pos, neg, all_c, n, newton_steps=16, leaf_vars=16):
  """Algebraic + Newton probe without DPLL branching.
  Returns a satisfying assignment, False if proven UNSAT by linear/counting
  structure, or None if propagation + Newton stalls before completion."""
  eqs = recover_xors(pos, neg, all_c.bit_count())
  if counting_contradiction(pos, neg, all_c, n):
    return False

  all_v = (1 << n) - 1
  out = propagate(pos, neg, all_c, n, eqs, 0, 0, root=True)
  if out is None:
    return False

  known, vals, unsat = out
  if unsat == 0:
    return vals & known

  free = all_v & ~known
  if free.bit_count() <= leaf_vars:
    r = leaf(pos, neg, unsat, free, n)
    if r is not None:
      return (vals & known) | r

  if newton_steps:
    w = newton(pos, neg, all_c, n, known, vals, steps=newton_steps)
    if w is not None and sat_mask(pos, neg, w, n) == all_c:
      return w

  return None  # stalled before solving

import random


def gen_random_3sat(n, m, rng):
  pos, neg = [0] * n, [0] * n
  for c in range(m):
    vs = rng.sample(range(n), 3)
    for v in vs:
      (pos if rng.getrandbits(1) else neg)[v] |= 1 << c
  return pos, neg, (1 << m) - 1, n


def demo_tseitin_k4():
  """Tseitin parity formula on K4 with one odd charge: UNSAT by linear
  algebra alone (6 vars, 16 clauses, zero search)."""
  edges = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
  pos, neg, m = [0] * 6, [0] * 6, 0
  for u in range(4):
    es = [e for e, (a, b) in enumerate(edges) if u in (a, b)]
    q = u == 0
    for pat in range(8):
      if pat.bit_count() & 1 == q:
        continue  # satisfying assignment of the vertex constraint
      for i, e in enumerate(es):
        (neg if (pat >> i) & 1 else pos)[e] |= 1 << m
      m += 1
  return pos, neg, (1 << m) - 1, 6


if __name__ == "__main__":
  import sys
  import time

  # pos, neg, all_c, n = (
  #     load_dimacs(sys.argv[1]) if len(sys.argv) > 1 else demo_tseitin_k4()
  # )
  # t0 = time.perf_counter()
  # w = solve(pos, neg, all_c, n)
  # dt = time.perf_counter() - t0
  # out = f"SAT x={w:0{n}b}" if w is not None else "UNSAT"
  # print(f"{out}  [{dt:.3f}s, {n} vars, {all_c.bit_count()} clauses]")
  # if w is not None:
  #   assert sat_mask(pos, neg, w, n) == all_c

  # pos, neg, all_c, n = (
  #       load_dimacs(sys.argv[1]) if len(sys.argv) > 1 else demo_tseitin_k4()
  #   )
  # t0 = time.perf_counter()
  # w = solve_no_branch(pos, neg, all_c, n)
  # dt = time.perf_counter() - t0
  # out = f"SAT x={w:0{n}b}" if w is not None else "UNSAT"
  # print(f"{out}  [{dt:.3f}s, {n} vars, {all_c.bit_count()} clauses]")
  # if w is not None:
  #   assert sat_mask(pos, neg, w, n) == all_c

  rng = random.Random(42)
  for n in (24, 32):
    for ratio in (2.5, 4.27, 5.0):
      m = int(n * ratio)
      pos, neg, all_c, n = gen_random_3sat(n, m, rng)
      nb = solve_no_branch(pos, neg, all_c, n)
      full = solve(pos, neg, all_c, n)
      print(
          f"n={n} m={m} (r={ratio}): no_branch={type(nb).__name__}"
          f" ({nb is not None and nb is not False}),"
          f" full={'SAT' if full is not None else 'UNSAT'}"
      )
