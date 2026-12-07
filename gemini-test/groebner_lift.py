"""groebner_lift.py — Exact Boolean Gröbner / Macaulay monomial-lift SAT solver."""

def clause_anf(pos_mask, neg_mask):
  """Return (mono_mask, rhs) representing XOR_{S != 0} c_S * y_S = rhs over GF(2)
  for the clause falsified iff all vars in pos_mask are 0 and all in neg_mask are 1.
  """
  lhs = 0
  rhs = 0
  sub = pos_mask
  while True:
    mon = neg_mask | sub
    if mon == 0:
      rhs ^= 1
    else:
      lhs ^= 1 << (mon - 1)
    if sub == 0:
      break
    sub = (sub - 1) & pos_mask
  return lhs, rhs


def rref_rows(rows, num_cols):
  """In-place Gauss-Jordan elimination over GF(2).
  Bit num_cols is the RHS. Returns {pivot_col: row_index}."""
  pivots = {}
  pr = 0
  for col in range(num_cols):
    bit = 1 << col
    sel = next((r for r in range(pr, len(rows)) if rows[r] & bit), -1)
    if sel < 0:
      continue
    rows[pr], rows[sel] = rows[sel], rows[pr]
    piv = rows[pr]
    for r in range(len(rows)):
      if r != pr and (rows[r] & bit):
        rows[r] ^= piv
    pivots[col] = pr
    pr += 1
    if pr == len(rows):
      break
  return pivots


def sat_3sat(pos, neg, m, x):
  """Check whether assignment x (bit v = value of var v) satisfies all m clauses."""
  sat = 0
  for v in range(len(pos)):
    sat |= pos[v] if (x >> v) & 1 else neg[v]
  return sat == ((1 << m) - 1)

from groebner_lift import clause_anf, sat_3sat

from groebner_lift import clause_anf, sat_3sat


def _simplify_clauses(n, clauses):
  """Propagate unit clauses and eliminate pure literals."""
  active = [list(c) for c in clauses if c]
  fixed = {}

  while True:
    changed = False
    units = [c[0] for c in active if len(c) == 1]
    for lit in units:
      var = abs(lit)
      val = lit > 0
      if var in fixed and fixed[var] != val:
        return None, fixed, active
      fixed[var] = val
      changed = True

    if changed:
      next_clauses = []
      for c in active:
        new_c = []
        satisfied = False
        for lit in c:
          var = abs(lit)
          if var in fixed:
            if fixed[var] == (lit > 0):
              satisfied = True
              break
          else:
            new_c.append(lit)
        if not satisfied:
          if not new_c:
            return None, fixed, active
          next_clauses.append(new_c)
      active = next_clauses
      continue

    counts = {}
    for c in active:
      for lit in c:
        counts[lit] = counts.get(lit, 0) + 1
    for var in range(1, n + 1):
      if var in fixed:
        continue
      has_pos = counts.get(var, 0) > 0
      has_neg = counts.get(-var, 0) > 0
      if has_pos ^ has_neg:
        fixed[var] = has_pos
        changed = True
    if not changed:
      break

  return True, fixed, active


def _find_components(vars_list, clauses):
  """Split remaining variables into connected components based on shared clauses."""
  parent = {v: v for v in vars_list}

  def find(x):
    while parent[x] != x:
      parent[x] = parent[parent[x]]
      x = parent[x]
    return x

  def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
      parent[rb] = ra

  for c in clauses:
    vs = [abs(lit) for lit in c]
    for v in vs[1:]:
      union(vs[0], v)

  groups = {}
  for v in vars_list:
    groups.setdefault(find(v), []).append(v)
  return list(groups.values())


import numpy as np


def _rref_vectorized(rows, k, rhs_bit, mono_mask_all, max_comp_rows=25_000):
  """Vectorized GF(2) Gauss-Jordan elimination over active monomial columns."""
  unique_rows = list(dict.fromkeys(rows))
  if not unique_rows:
    return 0

  active_monos = []
  seen = set()
  for row in unique_rows:
    lhs = row & mono_mask_all
    while lhs:
      lb = lhs & -lhs
      m_id = lb.bit_length()
      if m_id not in seen:
        seen.add(m_id)
        active_monos.append(m_id)
      lhs ^= lb

  active_monos.sort(
      key=lambda s: (0 if s.bit_count() == 1 else 1, s.bit_count(), s)
  )
  col_of = {m_id: idx for idx, m_id in enumerate(active_monos)}
  num_cols = len(active_monos)
  rhs_col = num_cols
  row_len = num_cols + 1

  # Build unique GF(2) rows as uint8 array (0/1 entries)
  raw_list = []
  seen_keys = set()
  for row in unique_rows:
    lhs = row & mono_mask_all
    arr = np.zeros(row_len, dtype=np.uint8)
    has_any = False
    while lhs:
      lb = lhs & -lhs
      arr[col_of[lb.bit_length()]] = 1
      has_any = True
      lhs ^= lb
    if row & rhs_bit:
      arr[rhs_col] = 1
      has_any = True
    if not has_any:
      continue
    key = arr.tobytes()
    if key in seen_keys:
      continue
    if len(seen_keys) >= max_comp_rows:
      return "BUDGET_EXCEEDED"
    seen_keys.add(key)
    # Check 0 = 1 contradiction
    if arr[rhs_col] and not np.any(arr[:num_cols]):
      return None
    raw_list.append(arr)

  if not raw_list:
    return 0

  mat = np.vstack(raw_list)
  m_rows, _ = mat.shape
  pivots = {}
  r = 0

  for col in range(num_cols):
    if r >= m_rows:
      break
    # Find first non-zero entry in `col` at or below row `r`
    col_slice = mat[r:, col]
    nz = np.flatnonzero(col_slice)
    if nz.size == 0:
      continue
    piv = r + int(nz[0])
    if piv != r:
      mat[[r, piv]] = mat[[piv, r]]

    piv_row = mat[r, col:].copy()
    # Find all other rows with a 1 in `col` and XOR in one vectorized operation
    other_mask = mat[:, col] != 0
    other_mask[r] = False
    if np.any(other_mask):
      mat[np.ix_(other_mask, range(col, row_len))] ^= piv_row
      # Check if any modified row became [0, 0, ..., 0 | 1]
      zero_lhs = ~np.any(mat[:, :num_cols], axis=1)
      if np.any(zero_lhs & (mat[:, rhs_col] != 0)):
        return None

    pivots[col] = r
    r += 1

  x = 0
  for v in range(k):
    target = 1 << v
    for col_idx, m_id in enumerate(active_monos):
      if m_id == target and col_idx in pivots:
        if mat[pivots[col_idx], rhs_col]:
          x |= 1 << v
        break

  return x


def _lift_and_solve_one(
    comp_vars, sub_clauses, max_degree=None, max_rows=25_000
):
  """Lift a component's clauses once up to `max_degree` and solve in one pass."""
  k = len(comp_vars)
  if not sub_clauses:
    return 0
  deg = k if max_degree is None else min(max_degree, k)

  remap = {orig_v: idx + 1 for idx, orig_v in enumerate(comp_vars)}
  local_clauses = [
      [(remap[abs(lit)]) * (1 if lit > 0 else -1) for lit in c]
      for c in sub_clauses
  ]

  m = len(local_clauses)
  pos = [0] * k
  neg = [0] * k
  c_pos = [0] * m
  c_neg = [0] * m
  for idx, c in enumerate(local_clauses):
    c_bit = 1 << idx
    for lit in c:
      v = abs(lit) - 1
      if lit > 0:
        pos[v] |= c_bit
        c_pos[idx] |= 1 << v
      else:
        neg[v] |= c_bit
        c_neg[idx] |= 1 << v

  num_monos = (1 << k) - 1
  rhs_bit = 1 << num_monos
  mono_mask_all = rhs_bit - 1
  multipliers = [t for t in range(1 << k) if t.bit_count() <= deg]

  rows = []
  for c in range(m):
    p_anf, rhs = clause_anf(c_pos[c], c_neg[c])
    for t in multipliers:
      lifted = 0
      if rhs:
        lifted ^= rhs_bit if t == 0 else (1 << (t - 1))
      tmp = p_anf
      ok = True
      while tmp:
        lb = tmp & -tmp
        ts = t | lb.bit_length()
        if ts.bit_count() > deg:
          ok = False
          break
        lifted ^= 1 << (ts - 1)
        tmp ^= lb
      if ok and lifted:
        rows.append(lifted)
        if len(rows) > max_rows:
          return "BUDGET_EXCEEDED"

  cand = _rref_vectorized(rows, k, rhs_bit, mono_mask_all, max_comp_rows=max_rows)
  if cand == "BUDGET_EXCEEDED":
    return "BUDGET_EXCEEDED"
  if cand is None or not sat_3sat(pos, neg, m, cand):
    return None
  return cand


def solve_with_groebner_lift(
    n, clauses, max_degree=None, max_rows=25_000
):
  """Solve a 3-SAT instance with one-shot algebraic lifting per component."""
  status, fixed, active_clauses = _simplify_clauses(n, clauses)
  if status is None:
    return None

  remaining_vars = [v for v in range(1, n + 1) if v not in fixed]
  comps = _find_components(remaining_vars, active_clauses)

  assignment = dict(fixed)
  for comp_vars in comps:
    comp_set = set(comp_vars)
    sub_clauses = [
        c for c in active_clauses if all(abs(lit) in comp_set for lit in c)
    ]
    sub_sol = _lift_and_solve_one(
        comp_vars, sub_clauses, max_degree=max_degree, max_rows=max_rows
    )
    if sub_sol == "BUDGET_EXCEEDED":
      return "BUDGET_EXCEEDED"
    if sub_sol is None:
      return None
    for idx, orig_v in enumerate(comp_vars):
      assignment[orig_v] = bool((sub_sol >> idx) & 1)

  mask = 0
  for v in range(1, n + 1):
    if assignment.get(v, False):
      mask |= 1 << (v - 1)
  return mask