"""anf_lift.py — exact ANF (algebraic normal form) linearization over GF(2),
as a *sound propagator* for jacsat. No dependencies.

Each clause is turned into one exact GF(2) equation over MONOMIALS of its
own variables:

    clause falsified  <=>  prod_{v in P}(1 ^ x_v) * prod_{v in N} x_v = 1
    clause satisfied   =>  that polynomial = 0

Expanding the product gives a XOR of monomials y_S (S a subset of the
clause's support); "satisfied" is the single linear equation
XOR_S y_S = rhs over the linearized monomials. A 3-clause has <= 7
monomials (degree up to 3). recover_xors() is exactly the special case
where clauses happen to form a parity coset; this generalizes it to
*every* clause.

Soundness contract (this is the whole point):
  * The monomials y_S are treated as INDEPENDENT variables (linearization).
    The linear system is therefore a RELAXATION of the formula.
  * UNSAT of the linear system  =>  UNSAT of the formula            (sound)
  * a row forcing a single degree-1 monomial y_{v} = c
        =>  x_v = c in every satisfying assignment                 (sound)
  * a satisfying assignment of the linear system is NOT a witness
    (the y_S need not be consistent products) -- so we NEVER read a
    SAT answer out of here. Only forced units and contradiction.

That makes it safe to drop into the existing pipeline exactly where
linear_step() already forces units: it can only ever add sound
deductions, and it degrades to "forces nothing" rather than to a wrong
answer. On unplanted random 3-SAT near threshold the root system is
generically consistent and forces little (no low-degree refutation
exists); the payoff, if any, is on structured sub-formulas deeper in
the search, which is why lift_forced() takes a partial assignment.
"""


def clause_anf(pos_mask, neg_mask):
  """ANF of the clause's satisfaction constraint. Returns a list of
  monomials (each an int bitmask of the variables in the product) and
  rhs in {0,1}, meaning  XOR_{mono in monos} y_mono = rhs.

  Clause falsified iff every var in pos_mask is 0 and every var in
  neg_mask is 1; the constraint 'satisfied' is that falsification
  polynomial set to 0, rearranged so the constant is the rhs."""
  monos = []
  rhs = 0
  sub = pos_mask
  while True:
    mon = neg_mask | sub  # N always present; sub ranges over subsets of P
    if mon == 0:
      rhs ^= 1  # the empty monomial is the constant term
    else:
      monos.append(mon)
    if sub == 0:
      break
    sub = (sub - 1) & pos_mask  # enumerate subsets of pos_mask, descending
  return monos, rhs


def _rref_dense(rows, ncols):
  """In-place Gauss-Jordan over GF(2). Each row is a Python int holding
  monomial columns 0..ncols-1 plus the rhs at bit ncols. Returns
  {pivot_col: row_index}. Pivots taken in increasing column order; the
  monomial->column map orders degree-1 columns first so single-variable
  pivots surface cheaply."""
  pivots = {}
  pr = 0
  for col in range(ncols):
    bit = 1 << col
    sel = -1
    for r in range(pr, len(rows)):
      if rows[r] & bit:
        sel = r
        break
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


def build_system(pos, neg, all_c, n, known=0, vals=0, xl_rounds=0, max_cols=1 << 16, xl_mask=None):
  """Build the linearized GF(2) monomial system for the clauses that are
  still active under the partial assignment (known, vals).

  Assigned variables are substituted out: a clause satisfied by the
  assignment is dropped; false-under-assignment literals are removed
  from its support, so monomials range only over FREE variables. This
  keeps the monomial count tied to the residual formula, which is what
  makes the deeper-in-search calls affordable.

  Returns (rows, col_mono, ncols) where rows are dense-column ints with
  rhs at bit ncols, col_mono[c] is the variable-bitmask of column c, or
  the string "SATED_EMPTY" if a clause is already falsified (immediate
  contradiction), or "TOOBIG" if the monomial count exceeds max_cols."""
  col_of = {}          # monomial bitmask (over original vars) -> dense column
  col_mono = []        # inverse: column -> monomial bitmask
  raw = []             # (list_of_monomials, rhs) per active clause

  def column(mono):
    c = col_of.get(mono)
    if c is None:
      c = len(col_mono)
      col_of[mono] = c
      col_mono.append(mono)
    return c

  c = 0
  t = all_c
  m = all_c.bit_count()
  # Reconstruct per-clause supports from the column masks once.
  cpos = [0] * m
  cneg = [0] * m
  for v in range(n):
    tp = pos[v]
    while tp:
      lb = tp & -tp
      cpos[lb.bit_length() - 1] |= 1 << v
      tp &= tp - 1
    tn = neg[v]
    while tn:
      lb = tn & -tn
      cneg[lb.bit_length() - 1] |= 1 << v
      tn &= tn - 1

  for ci in range(m):
    P, N = cpos[ci], cneg[ci]
    # Substitute the assignment: positive literal true (x=1) or negative
    # literal true (x=0) satisfies the clause.
    if (P & known & vals) or (N & known & ~vals):
      continue  # clause already satisfied
    P &= ~known  # drop assigned positive literals (they are false here)
    N &= ~known  # drop assigned negative literals (they are false here)
    if P == 0 and N == 0:
      return "SATED_EMPTY", None, 0  # every literal false: contradiction
    monos, rhs = clause_anf(P, N)
    raw.append((monos, rhs))

  # XL multiplication rounds: multiply each equation by a single free
  # variable, generating higher-degree consequences (Boolean x_i^2 = x_i,
  # so the var folds into the monomial's support). Truncation is implicit:
  # nothing is dropped, but max_cols caps the blow-up. xl_mask optionally
  # restricts the multipliers to a candidate subset (default: every free
  # variable, the original behavior).
  for _ in range(xl_rounds):
    free = ((1 << n) - 1) & ~known
    if xl_mask is not None:
      free &= xl_mask
    extra = []
    fv = free
    while fv:
      lb = fv & -fv
      for monos, rhs in raw:
        nm = [mon | lb for mon in monos]  # x_i * y_S = y_{S u {i}}
        if rhs:
          nm.append(lb)                   # x_i * 1 = y_{i}
        # a clause with rhs term times x_i contributes x_i on the rhs side;
        # fold consistently: constant*x_i is the degree-1 monomial lb.
        extra.append((nm, 0))
      fv &= fv - 1
    raw.extend(extra)

  rows = []
  for monos, rhs in raw:
    acc = 0
    for mon in monos:
      acc ^= 1 << column(mon)
      if len(col_mono) > max_cols:
        return "TOOBIG", None, 0
    row = acc
    if rhs:
      pass  # rhs handled below after we know ncols
    rows.append((row, rhs))

  ncols = len(col_mono)
  packed = [row | (rhs << ncols) for row, rhs in rows]
  return packed, col_mono, ncols


def _mono_bits(mono):
  """Variable mask of a sparse monomial (tuple) or of an old bitmask one."""
  if isinstance(mono, int):
    return mono
  bits = 0
  for v in mono:
    bits |= 1 << v
  return bits


def _mono_linear(mono):
  if isinstance(mono, int):
    return mono and not (mono & (mono - 1))
  return len(mono) == 1


def _mono_singleton(mono):
  if isinstance(mono, int):
    return mono if mono and not (mono & (mono - 1)) else 0
  return (1 << mono[0]) if len(mono) == 1 else 0


def clause_anf_sparse(pos_vars, neg_vars):
  """clause_anf with monomials as sorted variable tuples (no n-bit ints)."""
  neg = tuple(sorted(neg_vars))
  pos = tuple(sorted(pos_vars))
  monos = []
  rhs = 0
  for mask in range(1 << len(pos)):
    if mask:
      mon = tuple(sorted(neg + tuple(pos[i] for i in range(len(pos))
                                      if (mask >> i) & 1)))
    else:
      mon = neg
    if mon:
      monos.append(mon)
    else:
      rhs ^= 1
  return monos, rhs


def _gate_rows_sparse(z, u, v, pz, pu, pv, multiples):
  """gate_lift.gate_rows with tuple monomials (see gate_lift.gate_row)."""
  base = [tuple(sorted((u, v))), (z,)]
  if pv:
    base.append((u,))
  if pu:
    base.append((v,))
  rhs = pz ^ (pu & pv)

  def multiply(monos, rhs, x):
    add = (x,) if isinstance(x, int) else tuple(sorted(x))
    out = set()
    for m in monos:
      nm = tuple(sorted(set(m) | set(add)))
      if nm in out:
        out.remove(nm)
      else:
        out.add(nm)
    if rhs:
      if add in out:
        out.remove(add)
      else:
        out.add(add)
    return sorted(out), 0

  rows = [(base, rhs)]
  if multiples:
    rows.append(multiply(base, rhs, u))
    rows.append(multiply(base, rhs, v))
    # uv*G closes the span of {three gate clauses, G}: the clause polynomials
    # are G, G^uG, G^vG and G^uG^vG^uvG, so all four are linear consequences of
    # this set.  (u and v alone miss the last one.)
    rows.append(multiply(base, rhs, (u, v)))
  return rows


def _bits_tuple(mask):
  """Sorted tuple of the set-bit indices of a variable mask."""
  out = []
  while mask:
    lb = mask & -mask
    out.append(lb.bit_length() - 1)
    mask ^= lb
  return tuple(out)


def build_sparse_system(residual, equations, n, known=0, vals=0,
                        max_cols=1 << 16, max_rows=1 << 16,
                        gate_multiples=False,
                        replace_xor=True, replace_gates=False):
  """Algebraic lift of a *residual* CNF, aware of the structure it encodes.

  residual  : clauses already substituted under (known, vals), each a list of
              (variable, positive_sign) pairs over free variables.
  equations : recovered (support_mask, rhs) XOR rows; a support bit is
              variable v and the row is XOR_v x_v = rhs.

  An exact XOR group (2^(k-1) clauses with one support and one falsifying
  parity) is equivalent to a single linear row.  With replace_xor=True that
  row replaces the group's clauses, which is the main row-count win on
  circuit CNFs: 4 clauses per XOR gate become 1 row.

  A Tseitin AND gate is equivalent as a Boolean function to its quadratic
  gate equation G, but the *linearization* of the three gate clauses is
  strictly stronger than G alone (the clauses span G, uG, vG and uvG).
  replace_gates=True therefore replaces them by exactly those four rows;
  the default keeps the clauses and adds G as an extra sound consequence,
  matching the historical behaviour.

  Unlike build_system this never gives up on the whole system when the budget
  is tight: structural rows come first, any row that would overflow is
  skipped (a *subset* of exact equations is still sound), and the budget is
  reported in stats.  Monomials are tuples, so their footprint is independent
  of the largest variable index.

  Returns (rows, col_mono, ncols, stats), with rows packed (rhs at bit ncols),
  or "UNSAT" if a constant contradiction was found.
  """
  import gate_lift

  col_of, col_mono, packed = {}, [], []
  stats = {"rows": 0, "skipped": 0, "covered_clauses": 0,
           "xor_groups": 0, "gates": 0, "clause_rows": 0,
           "nonlinear_cols": 0, "clause_skipped": 0, "gate_skipped": 0,
           "equation_skipped": 0, "xor_skipped": 0}

  def skip(kind, count=1):
    stats["skipped"] += count
    stats[kind + "_skipped"] += count

  def add_row(monos, rhs, kind="clause"):
    # Parity-normalise; duplicate monomials cancel and () is the constant.
    terms = {}
    for mon in monos:
      if not isinstance(mon, tuple):
        mon = tuple(mon)
      if not mon:
        rhs ^= 1
      else:
        terms[mon] = terms.get(mon, 0) ^ 1
    terms = [m for m, c in terms.items() if c]
    if not terms:
      return "UNSAT" if rhs else False        # 0 = 1  /  tautology
    if len(col_mono) + sum(1 for m in terms if m not in col_of) > max_cols:
      skip(kind)
      return False
    mask = 0
    for m in terms:
      c = col_of.get(m)
      if c is None:
        c = len(col_mono)
        col_of[m] = c
        col_mono.append(m)
        if len(m) > 1:
          stats["nonlinear_cols"] += 1
      mask |= 1 << c
    packed.append((mask, rhs))
    return True

  # ---- structural inventory of the residual CNF ---------------------------
  # Clauses are keyed by their canonical literal set.  Falsifying patterns are
  # the bit patterns (one bit per support variable) that make a clause false.
  key_of, groups, keymap = [], {}, {}
  for ci, clause in enumerate(residual):
    vals_by_var, taut = {}, False
    for v, sign in clause:
      s = bool(sign)
      if v in vals_by_var and vals_by_var[v] != s:
        taut = True
        break
      vals_by_var[v] = s
    if taut:
      key_of.append(None)
      continue
    key = tuple(sorted(vals_by_var.items()))
    key_of.append(key)
    keymap.setdefault(key, []).append(ci)
    support = tuple(v for v, _ in key)
    pattern = 0
    for j, (_v, s) in enumerate(key):
      if not s:                     # literal false at x=0 -> pattern bit 1
        pattern |= 1 << j
    groups.setdefault(support, {}).setdefault(pattern, set()).add(ci)

  xor_groups = {}
  for support, pats in groups.items():
    k = len(support)
    if not (1 <= k <= 12) or len(pats) != 1 << (k - 1):
      continue
    parities = {p.bit_count() & 1 for p in pats}
    if len(parities) != 1:
      continue                      # not a parity coset
    xor_groups[support] = (set().union(*pats.values()),
                           1 ^ parities.pop())

  gate_candidates = []
  try:
    gates = gate_lift.recover_and_gates(residual)
  except Exception:
    gates = []
  for gate in gates:
    keys = [tuple(sorted((v, bool(s)) for v, s in clause))
            for clause in gate_lift.gate_clauses(gate)]
    ids = []
    for key in keys:
      found = keymap.get(key)
      if not found:
        ids = None
        break
      ids.extend(found)
    if ids:
      gate_candidates.append((gate, set(ids)))

  covered = set()
  covered_groups = set()

  def cover(sup, idxs):
    if sup in covered_groups:
      return False
    covered_groups.add(sup)
    new = idxs - covered
    covered.update(idxs)
    stats["covered_clauses"] += len(new)
    stats["xor_groups"] += 1
    return True

  # ---- (1) recovered linear rows: cheapest and strongest -------------------
  eq_rows, seen = [], set()
  for support, rhs in equations:
    sub = support & ~known
    eff = rhs ^ ((support & known & vals).bit_count() & 1)
    if not sub:
      if eff:
        return "UNSAT", None, 0, stats
      continue
    if (sub, eff) not in seen:
      seen.add((sub, eff))
      eq_rows.append((sub, eff))
  eq_rows.sort(key=lambda item: (item[0].bit_count(), item[0]))

  for j, (support, rhs) in enumerate(eq_rows):
    if len(packed) >= max_rows:
      skip("equation", len(eq_rows) - j)
      break
    k = support.bit_count()
    if k > max_cols:
      skip("equation")
      continue
    sup = _bits_tuple(support)
    ok = add_row([(v,) for v in sup], rhs, "equation")
    if ok == "UNSAT":
      return "UNSAT", None, 0, stats
    if ok and replace_xor and k <= 12:
      g = xor_groups.get(sup)
      if g is not None and g[1] == rhs:
        cover(sup, g[0])

  # ---- (2) exact XOR groups not already replaced by an equation -----------
  if replace_xor:
    for sup, (idxs, rhs) in sorted(xor_groups.items(), key=lambda kv: len(kv[0])):
      if sup in covered_groups or idxs <= covered:
        continue
      if len(packed) >= max_rows:
        skip("xor")
        continue
      ok = add_row([(v,) for v in sup], rhs, "xor")
      if ok == "UNSAT":
        return "UNSAT", None, 0, stats
      if ok:
        cover(sup, idxs)

  # ---- (3) Tseitin AND gates ----------------------------------------------
  for gate, ids in gate_candidates:
    if replace_gates and ids <= covered:
      continue
    if len(packed) >= max_rows:
      skip("gate")
      continue
    z, u, v, pz, pu, pv = gate
    # Which rows does the gate equation generate?  Without replacement we
    # only inject G (plus optional XL multiples) as extra consequences; with
    # replacement we inject the exact 4-row span {G,uG,vG,uvG} so the
    # clauses' linearization strength is preserved while their 3 rows go.
    multiples = True if replace_gates else gate_multiples
    rows = _gate_rows_sparse(z, u, v, pz, pu, pv, multiples)
    ok = add_row(rows[0][0], rows[0][1], "gate")
    if ok == "UNSAT":
      return "UNSAT", None, 0, stats
    if not ok:
      continue
    complete = True
    for monos, rhs in rows[1:]:
      if len(packed) >= max_rows:
        skip("gate")
        complete = False
        break
      extra = add_row(monos, rhs, "gate")
      if extra == "UNSAT":
        return "UNSAT", None, 0, stats
      if not extra:
        complete = False
        break
    stats["gates"] += 1
    if replace_gates and complete:
      new = ids - covered
      covered.update(ids)
      stats["covered_clauses"] += len(new)

  # ---- (4) everything else, narrowest clauses first ------------------------
  order = sorted((ci for ci in range(len(residual)) if ci not in covered),
                 key=lambda ci: (len(residual[ci]), ci))
  for j, ci in enumerate(order):
    if len(packed) >= max_rows:
      skip("clause", len(order) - j)
      break
    key = key_of[ci]
    if key is None:                # tautological residual clause
      continue
    P = tuple(v for v, s in key if s)
    N = tuple(v for v, s in key if not s)
    monos, rhs = clause_anf_sparse(P, N)
    ok = add_row(monos, rhs, "clause")
    if ok == "UNSAT":
      return "UNSAT", None, 0, stats
    if ok:
      stats["clause_rows"] += 1

  stats["rows"] = len(packed)
  ncols = len(col_mono)
  return [mask | (rhs << ncols) for mask, rhs in packed], col_mono, ncols, stats


# ---------------------------------------------------------------------------
# Linear-elimination normal form
# ---------------------------------------------------------------------------
# The *_reduced builder below splits the algebra pass in two:
#
#   (a) solve the current linear subsystem  L  (recovered XORs, learned pure
#       rows, unit-like consequences) by GF(2) RREF and keep the pivot
#       expressions  x_p = c_p xor sum_{u free} x_u ;
#   (b) substitute them through every nonlinear polynomial (clause ANF, gate
#       equation) and *drop L from the working representation*.  Variables
#       solved by L are definitions, not degrees of freedom: every free
#       assignment extends uniquely to them, so the reduced nonlinear core is
#       equivalent for SAT/UNSAT purposes.  A row whose reduction becomes
#       linear is fed back into L and the reduction repeats until the linear
#       closure stops growing.
#
# The resulting monomial columns never mention a solved variable.  The next
# solver round sees fewer free variables and usually fewer/lower-degree terms;
# when the reduced core is empty the formula is fully linear and no further
# monomial variables exist to add.

import bisect


def _add_var(term, v):
  i = bisect.bisect_left(term, v)
  if i < len(term) and term[i] == v:
    return term
  return term[:i] + (v,) + term[i:]


def _linear_basis(rows, n):
  """Gauss-Jordan over (support_mask, rhs) rows on variables 0..n-1.

  Returns (expr, basis_rows, pivots) where expr[p] = (const, free_mask) means
  x_p = const XOR parity(free_mask), every basis row is (lhs, rhs) with lhs
  containing its pivot, and pivots is the pivot->row-index map.  None means
  the rows imply 0 = 1.
  """
  import jacsat

  dedup = {}
  for support, rhs in rows:
    rhs &= 1
    if not support:
      if rhs:
        return None
      continue
    prev = dedup.get(support)
    if prev is None:
      dedup[support] = rhs
    elif prev != rhs:
      return None                     # same lhs, different rhs: 0 = 1
    # identical duplicate: no new information
  packed = [s | (r << n) for s, r in dedup.items()]
  lhs_mask = (1 << n) - 1
  pivots = jacsat.rref(packed, n)
  for row in packed:
    if (row & lhs_mask) == 0 and ((row >> n) & 1):
      return None
  expr = {}
  for p, ri in pivots.items():
    row = packed[ri]
    others = (row & lhs_mask) ^ (1 << p)
    # Full Gauss-Jordan: other pivots must have been cleared out of this row.
    for q in pivots:
      if q != p and (others >> q) & 1:
        return None
    expr[p] = (((row >> n) & 1), others)
  basis = [(row & lhs_mask, (row >> n) & 1) for row in packed]
  return expr, basis, pivots


def _expand_mono(mono, expr, bits_cache, cap):
  """Substitute solved variables through one monomial.

  Returns {term: coefficient} (empty if it cancels) or None when the product
  of the affine expressions exceeds ``cap`` monomials.  ``term`` is a sorted
  tuple of free variables; () is the constant.
  """
  terms = {tuple(mono): 1}
  for v in mono:
    e = expr.get(v)
    if e is None:
      continue
    const, mask = e
    if mask not in bits_cache:
      bits_cache[mask] = _bits_tuple(mask)
    fs = bits_cache[mask]
    if len(terms) * (len(fs) + (1 if const else 0)) > cap:
      return None
    out = {}
    for t, c in terms.items():
      base = tuple(x for x in t if x != v)
      if const:
        out[base] = out.get(base, 0) ^ c
      for u in fs:
        nt = _add_var(base, u)
        out[nt] = out.get(nt, 0) ^ c
    terms = {t: c for t, c in out.items() if c}
    if len(terms) > cap:
      return None
  return terms


def _reduce_row(monos, rhs, expr, bits_cache, cap):
  """Rewrite one polynomial modulo the solved-variable expressions.

  Returns (terms, rhs, linear) or None if expansion exceeded cap.  ``linear``
  is true iff every surviving term has degree <= 1.
  """
  coeffs = {}
  for mono in monos:
    expanded = _expand_mono(tuple(mono), expr, bits_cache, cap)
    if expanded is None:
      return None
    for t, c in expanded.items():
      coeffs[t] = coeffs.get(t, 0) ^ c
  rhs = (rhs ^ coeffs.pop((), 0)) & 1
  terms = [t for t, c in coeffs.items() if c]
  terms.sort(key=lambda t: (len(t), t))
  return terms, rhs, all(len(t) <= 1 for t in terms)


def _row_support(terms):
  support = 0
  for t in terms:
    if len(t) == 1:
      support |= 1 << t[0]
  return support


def _mul_poly(terms, rhs, var):
  """Multiply a reduced polynomial by one variable, x^2 = x, in GF(2)."""
  par = {}
  for t in terms:
    nt = _add_var(t, var)
    par[nt] = par.get(nt, 0) ^ 1
  if rhs:
    par[(var,)] = par.get((var,), 0) ^ 1
  out = [t for t, c in par.items() if c]
  out.sort(key=lambda t: (len(t), t))
  return out, 0


def _mono_key(t):
  return (len(t), t)


def _leading_mono(terms):
  return max(terms, key=_mono_key) if terms else ()


def _f4_extend(polys, budget, degree_cap, stats):
  """F4-style critical-pair selection for the degree extension.

  Builds the next Macaulay slice from *leading monomials* instead of multiplying
  every polynomial by every nearby variable:

    * pair (f, g) with shared leading variables is reduced to its lcm;
    * the product rows f * (lcm/LM(f)) and g * (lcm/LM(g)) are added, so the
      Gaussian pass can cancel the lcm and produce the S-polynomial;
    * pairs whose leading monomials are coprime are skipped (product criterion:
      their S-polynomial is a trivial syzygy, f*g + g*f);
    * lcm degree > degree_cap is skipped;
    * one basis polynomial is retained per leading monomial (tail-duplicate
      pairs are not useful until interreduction, which we leave to RREF).

  This is the same degree-extended Macaulay space XL uses, but the rows actually
  admitted are the ones a Buchberger critical pair can reduce against.  It is
  a partial F4: pair/chain criteria are applied to leading monomials, while
  symbolic preprocessing is implicit in the global RREF that follows.
  """
  if budget <= 0 or not polys or degree_cap < 2:
    return [], 0

  basis = {}
  for terms, rhs in polys:
    if not terms:
      continue
    key = tuple(terms)
    lm = _leading_mono(key)
    if lm and lm not in basis:
      basis[lm] = (key, rhs)

  lms = set(basis)
  deg2 = [lm for lm in lms if len(lm) == 2]
  buckets = {}
  for lm in deg2:
    for v in lm:
      buckets.setdefault(v, []).append(lm)

  pairs = set()
  max_pairs = max(4096, budget * 16)
  for _v, lst in buckets.items():
    for i in range(len(lst)):
      for j in range(i + 1, len(lst)):
        a, b = lst[i], lst[j]
        if a == b:
          continue
        union = set(a) | set(b)
        if len(union) > degree_cap:
          continue                      # incl. product criterion when deg>cap
        if not (set(a) & set(b)):
          continue                      # coprime -> S reduces to zero
        pairs.add((a, b) if a < b else (b, a))
        if len(pairs) >= max_pairs:
          break
    if len(pairs) >= max_pairs:
      break

  # quadratic leading monomials that divide a cubic one
  deg2_set = set(deg2)
  for lm in lms:
    if len(lm) != 3:
      continue
    for x in range(3):
      sub = tuple(lm[i] for i in range(3) if i != x)
      if sub in deg2_set:
        pairs.add((sub, lm))

  pair_list = []
  for a, b in pairs:
    union = tuple(sorted(set(a) | set(b)))
    if len(union) > degree_cap:
      continue
    ma = tuple(v for v in union if v not in a)
    mb = tuple(v for v in union if v not in b)
    pair_list.append((len(union), a, b, ma, mb))
  pair_list.sort()

  seen = set()
  added = []
  for _deg, a, b, ma, mb in pair_list:
    if len(added) >= budget:
      break
    for lm, mult in ((a, ma), (b, mb)):
      if not mult or len(added) >= budget:
        continue
      terms, rhs = basis[lm]
      prod, prhs = terms, rhs
      for v in mult:
        prod, prhs = _mul_poly(prod, prhs, v)
      key = (tuple(prod), prhs)
      if key in seen:
        continue
      seen.add(key)
      added.append((prod, prhs))

  stats["xl_rows"] = stats.get("xl_rows", 0) + len(added)
  stats["xl_rounds"] = stats.get("xl_rounds", 0) + 1
  stats["xl_pairs"] = stats.get("xl_pairs", 0) + len(pair_list)
  return added, 1


def _xl_extend(polys, budget, rounds, degree_cap, width, stats):
  """Macaulay degree extension of the nonlinear core (partial XL).

  An equation of degree d is multiplied by every monomial of degree up to
  ``degree_cap - d`` (the canonical XL multiplier set).  The multiplier reads
  variables from the equation's support plus global hub variables, and row /
  column budgets bound the expansion.  ``x^2 = x`` is folded by _mul_poly.

  Soundness: f = 0 implies m*f = 0 for any monomial m over GF(2).  The RREF
  consuming these rows is a Gaussian elimination on the degree-extended
  Macaulay matrix; if its columns are ordered high-degree first, pivoting
  removes the top monomials and exposes lower-degree (ultimately univariate)
  rows, which is the XL back-substitution order.
  """
  if budget <= 0 or not polys or rounds <= 0 or degree_cap < 2:
    return [], 0

  hub = {}
  for terms, _rhs in polys:
    for t in terms:
      for v in t:
        hub[v] = hub.get(v, 0) + 1
  hubs = [v for v, _c in sorted(hub.items(), key=lambda kv: (-kv[1], kv[0]))
          [:max(1, width // 2)]]

  seen = set()
  frontier = []                 # (terms, rhs, remaining multiplier degree)
  for terms, rhs in polys:
    key = (tuple(terms), rhs)
    if key in seen:
      continue
    seen.add(key)
    d = max((len(t) for t in terms), default=0)
    rem = degree_cap - d
    if rem > 0:
      frontier.append((terms, rhs, rem))

  added = []
  used_rounds = 0
  for _ in range(rounds):
    if not frontier or len(added) >= budget:
      break
    used_rounds += 1
    nxt = []
    for terms, rhs, rem in frontier:
      if len(added) >= budget or rem <= 0:
        break
      support, seen_v = [], set()
      for t in terms:
        for v in t:
          if v not in seen_v:
            seen_v.add(v)
            support.append(v)
      support.sort()
      cand = support + [v for v in hubs if v not in seen_v]
      cand = cand[:width]
      for v in cand:
        prod, prhs = _mul_poly(terms, rhs, v)
        if not prod and not prhs:
          continue
        key = (tuple(prod), prhs)
        if key in seen:
          continue
        seen.add(key)
        added.append((prod, prhs))
        if rem > 1:
          nxt.append((prod, prhs, rem - 1))
        if len(added) >= budget:
          break
      if len(added) >= budget:
        break
    frontier = nxt

  stats["xl_rows"] = stats.get("xl_rows", 0) + len(added)
  stats["xl_rounds"] = stats.get("xl_rounds", 0) + used_rounds
  return added, used_rounds


def build_reduced_system(residual, equations, n, known=0, vals=0,
                         max_cols=1 << 16, max_rows=1 << 16,
                         gate_multiples=False,
                         replace_xor=True, replace_gates=False,
                         max_expand=4096, max_linear_rounds=1,
                         xl_rounds=2, xl_degree=3, xl_width=8,
                         max_xl_rows=8192, xl_select="f4"):
  """Lift only the nonlinear core, after eliminating all linear rows.

  Returns (rows, col_mono, ncols, stats, linear_rows) where linear_rows is the
  RREF basis (support_mask, rhs) of the complete linear subsystem; the caller
  keeps those in its propagation layer.  \"UNSAT\" is returned early.

  Each round:
    1. RREF the linear pool L (recovered XORs + all linear consequences found
       so far) and keep each pivot as x_p = const xor (sum of free vars);
    2. substitute those definitions through every gate/clause polynomial;
    3. rows that become linear are absorbed into L and step 1 repeats.

  Only polynomials that still contain a product of free variables (degree >=2)
  are returned as ``rows``.  L itself is *not* encoded as monomial rows: a
  pivot variable is a definition, and every free assignment extends uniquely
  to it, so carrying it costs rank and monomial variables without constraining
  the reduced problem.  This is the structural version of the stop rule "once
  every equation is linear there is nothing left to add variables for".

  ``xl_rounds`` > 0 adds one bounded degree extension of the residual
  nonlinear core (default target total degree 3).  This is the XL/F4
  "linearizing technique" step: multiply an equation by a monomial, treat the
  products as new Macaulay columns, and let the RREF cancel them.  It is not
  new nonlinear structure -- every added row is linear in the extended
  monomial basis.  With ``xl_select='f4'`` the multipliers come from leading
  monomials of critical pairs (coprime pairs skipped by the product
  criterion); with ``'xl'`` they come from support/hub variables.  Setting
  ``xl_rounds=0`` disables the extension.  Substitution/reduction itself never
  raises degree (x^2 = x).
  """
  import gate_lift

  stats = {"rows": 0, "skipped": 0, "covered_clauses": 0,
           "xor_groups": 0, "gates": 0, "clause_rows": 0,
           "nonlinear_cols": 0, "clause_skipped": 0, "gate_skipped": 0,
           "equation_skipped": 0, "xor_skipped": 0, "linear_rows": 0,
           "linear_rounds": 0, "nonlinear_rows": 0, "expand_skipped": 0,
           "all_linear": 0, "xl_rows": 0, "xl_rounds": 0, "xl_linear": 0,
           "xl_skipped": 0}

  def skip(kind, count=1):
    stats["skipped"] += count
    stats[kind + "_skipped"] += count

  # ---- structural inventory ------------------------------------------------
  key_of, groups, keymap = [], {}, {}
  for ci, clause in enumerate(residual):
    vals_by_var, taut = {}, False
    for v, sign in clause:
      s = bool(sign)
      if v in vals_by_var and vals_by_var[v] != s:
        taut = True
        break
      vals_by_var[v] = s
    if taut:
      key_of.append(None)
      continue
    key = tuple(sorted(vals_by_var.items()))
    key_of.append(key)
    keymap.setdefault(key, []).append(ci)
    support = tuple(v for v, _ in key)
    pattern = 0
    for j, (_v, s) in enumerate(key):
      if not s:
        pattern |= 1 << j
    groups.setdefault(support, {}).setdefault(pattern, set()).add(ci)

  xor_groups = {}
  for support, pats in groups.items():
    k = len(support)
    if not (1 <= k <= 12) or len(pats) != 1 << (k - 1):
      continue
    parities = {p.bit_count() & 1 for p in pats}
    if len(parities) != 1:
      continue
    xor_groups[support] = (set().union(*pats.values()), 1 ^ parities.pop())

  gate_candidates = []
  try:
    gates = gate_lift.recover_and_gates(residual)
  except Exception:
    gates = []
  for gate in gates:
    ids = []
    for clause in gate_lift.gate_clauses(gate):
      found = keymap.get(tuple(sorted((v, bool(s)) for v, s in clause)))
      if not found:
        ids = None
        break
      ids.extend(found)
    if ids:
      gate_candidates.append((gate, set(ids)))

  covered = set()
  covered_groups = set()

  def cover_group(sup, idxs):
    if sup in covered_groups:
      return
    covered_groups.add(sup)
    new = idxs - covered
    covered.update(idxs)
    stats["covered_clauses"] += len(new)
    stats["xor_groups"] += 1

  # ---- linear pool ----------------------------------------------------------
  lin, lin_seen = [], {}

  def add_linear(support, rhs):
    rhs ^= (support & known & vals).bit_count() & 1
    support &= ~known
    if not support:
      return rhs == 0
    cur = lin_seen.get(support)
    if cur is None:
      lin_seen[support] = rhs
      lin.append((support, rhs))
    elif cur != rhs:
      lin.append((support, rhs))          # RREF will expose 0 = 1
    return True

  for support, rhs in equations:
    if not add_linear(support, rhs):
      return "UNSAT", None, 0, stats, None
  for sup, (idxs, rhs) in xor_groups.items():
    mask = 0
    for v in sup:
      mask |= 1 << v
    if not add_linear(mask, rhs):
      return "UNSAT", None, 0, stats, None
    if replace_xor:
      cover_group(sup, idxs)

  # ---- fixpoint: solve L -> reduce polynomials -> absorb new linear rows ----
  expr = basis = pivots = None
  gate_out, clause_out = [], []
  for rnd in range(max(1, max_linear_rounds)):
    stats["linear_rounds"] = rnd + 1
    solved = _linear_basis(lin, n)
    if solved is None:
      return "UNSAT", None, 0, stats, None
    expr, basis, pivots = solved
    old_rank = len(pivots)
    bits_cache = {}

    gate_out, gate_lin = [], []
    for gate, ids in gate_candidates:
      z, u, v, pz, pu, pv = gate
      rows = _gate_rows_sparse(
          z, u, v, pz, pu, pv,
          True if replace_gates else gate_multiples)
      reduced, ok = [], True
      for monos, rhs in rows:
        r = _reduce_row(monos, rhs, expr, bits_cache, max_expand)
        if r is None:
          ok = False
          break
        reduced.append(r)
      if not ok:
        stats["expand_skipped"] += 1
      for terms, rhs, linear in reduced:
        if linear:
          gate_lin.append((terms, rhs))
      gate_out.append((gate, [(terms, rhs) for terms, rhs, lin in reduced
                              if not lin]))

    clause_out, clause_lin = [], []
    for ci in range(len(residual)):
      if ci in covered:
        continue
      key = key_of[ci]
      if key is None:
        continue
      P = tuple(v for v, s in key if s)
      N = tuple(v for v, s in key if not s)
      monos, rhs = clause_anf_sparse(P, N)
      r = _reduce_row(monos, rhs, expr, bits_cache, max_expand)
      if r is None:
        stats["expand_skipped"] += 1
        skip("clause")
        continue
      terms, rhs, linear = r
      if linear:
        clause_lin.append((terms, rhs))
      else:
        clause_out.append((ci, terms, rhs))

    new = 0
    for terms, rhs in gate_lin + clause_lin:
      support = _row_support(terms)
      if not support:
        if rhs:
          return "UNSAT", None, 0, stats, None
        continue
      cur = lin_seen.get(support)
      if cur is None:
        lin_seen[support] = rhs
        lin.append((support, rhs))
        new += 1
      elif cur != rhs:
        lin.append((support, rhs))       # contradiction, let RREF prove it
        new += 1
    if not new:
      break
    test = _linear_basis(lin, n)
    if test is None:
      return "UNSAT", None, 0, stats, None
    if len(test[2]) <= old_rank:
      expr, basis, pivots = test         # dependent growth: final reduction
      break
  else:
    # Hit the inner-round cap while rank was still growing: export the newest
    # basis so the caller's next algebra pass can continue.  The rows already
    # materialised above used an older (smaller) basis and remain sound.
    solved = _linear_basis(lin, n)
    if solved is None:
      return "UNSAT", None, 0, stats, None
    expr, basis, pivots = solved

  # ---- materialise the strictly nonlinear core ---------------------------
  col_of, col_mono, packed = {}, [], []
  rows_seen = set()
  accepted = []
  extra_linear = []

  def add_terms(terms, rhs, kind):
    if not terms:
      if rhs:
        return "UNSAT"
      return False
    key = tuple(terms)
    if key in rows_seen:
      return False
    if len(col_mono) + sum(1 for t in terms if t not in col_of) > max_cols:
      skip(kind)
      return False
    rows_seen.add(key)
    mask = 0
    for t in terms:
      c = col_of.get(t)
      if c is None:
        c = len(col_mono)
        col_of[t] = c
        col_mono.append(t)
        if len(t) > 1:
          stats["nonlinear_cols"] += 1
      mask |= 1 << c
    packed.append((mask, rhs))
    accepted.append((terms, rhs))
    return True

  for _gate, nonlin in gate_out:
    if len(packed) >= max_rows:
      skip("gate", len(nonlin))
      continue
    stats["gates"] += 1
    for terms, rhs in nonlin:
      if len(packed) >= max_rows:
        skip("gate")
        continue
      ok = add_terms(terms, rhs, "gate")
      if ok == "UNSAT":
        return "UNSAT", None, 0, stats, None

  for idx, (ci, terms, rhs) in enumerate(clause_out):
    if len(packed) >= max_rows:
      skip("clause", len(clause_out) - idx)
      break
    ok = add_terms(terms, rhs, "clause")
    if ok == "UNSAT":
      return "UNSAT", None, 0, stats, None
    if ok:
      stats["clause_rows"] += 1
    else:
      skip("clause")

  # Degree extension: multiply the surviving nonlinear equations by variables
  # to expose consequences that only appear at the next monomial degree.
  if xl_rounds and accepted:
    budget = min(max_xl_rows, max(0, max_rows - len(packed)))
    if xl_select == "f4":
      extended, used = _f4_extend(accepted, budget, xl_degree, stats)
    else:
      extended, used = _xl_extend(accepted, budget, xl_rounds, xl_degree,
                                  xl_width, stats)
    stats["xl_rounds"] = used
    for terms, rhs in extended:
      if all(len(t) <= 1 for t in terms):
        if not terms:
          if rhs:
            return "UNSAT", None, 0, stats, None
          continue
        support = _row_support(terms)
        extra_linear.append((support, rhs))
        stats["xl_linear"] += 1
        continue
      ok = add_terms(terms, rhs, "xl")
      if ok == "UNSAT":
        return "UNSAT", None, 0, stats, None

  # XL / Macaulay column order: highest degree first.  jacsat.rref pivots in
  # increasing column index, so this makes it eliminate the top monomials and
  # expose lower-degree (ideally univariate) rows, which is the XL back-
  # substitution order.  Row space is unchanged; only the reduced basis shape
  # and the resulting unit/nogood read-back differ.
  if col_mono:
    order = sorted(range(len(col_mono)),
                   key=lambda c: (-len(col_mono[c]), col_mono[c]))
    if any(order[i] != i for i in range(len(order))):
      pos = [0] * len(order)
      for new, old in enumerate(order):
        pos[old] = new
      def remap(mask):
        out = 0
        t = mask
        while t:
          lb = t & -t
          out |= 1 << pos[lb.bit_length() - 1]
          t ^= lb
        return out
      packed = [(remap(mask), rhs) for mask, rhs in packed]
      col_mono = [col_mono[i] for i in order]

  stats["rows"] = len(packed)
  stats["nonlinear_rows"] = len(packed)
  stats["linear_rows"] = sum(1 for lhs, _rhs in basis if lhs)
  stats["all_linear"] = int(
      not packed and not stats["clause_skipped"]
      and not stats["expand_skipped"] and not stats["xor_skipped"])
  linear_rows = [(lhs, rhs) for lhs, rhs in basis if lhs]
  linear_rows.extend(extra_linear)
  ncols = len(col_mono)
  return ([mask | (rhs << ncols) for mask, rhs in packed], col_mono, ncols,
          stats, linear_rows)

def lift_forced(pos, neg, all_c, n, known=0, vals=0, xl_rounds=0, max_cols=1 << 16, xl_mask=None):
  """Run the exact ANF lift and extract SOUND deductions under the partial
  assignment (known, vals). Returns one of:
      None                    -> UNSAT proven (linear-system contradiction)
      (fk, fv)                -> forced-known / forced-vals bitmasks of
                                 NEW forced literals (fk & ~known); may be 0
      "TOOBIG"                -> monomial count exceeded max_cols; no verdict
  """
  built = build_system(pos, neg, all_c, n, known, vals, xl_rounds,
                       max_cols, xl_mask)
  rows, col_mono, ncols = built
  if rows == "SATED_EMPTY":
    return None
  if rows == "TOOBIG":
    return "TOOBIG"
  if not rows:
    return (0, 0)
  _rref_dense(rows, ncols)
  fk = fv = 0
  rhsbit = 1 << ncols
  mask = rhsbit - 1
  for row in rows:
    lhs = row & mask
    if lhs == 0:
      if row & rhsbit:
        return None  # 0 = 1: UNSAT, sound
      continue
    if lhs & (lhs - 1):
      continue  # more than one monomial: not a forced unit
    col = lhs.bit_length() - 1
    mono = col_mono[col]
    if mono & (mono - 1):
      continue  # a lone degree>=2 monomial; forces a product, not a var
    v = mono.bit_length() - 1
    bitv = 1 << v
    if known & bitv:
      continue
    fk |= bitv
    if row & rhsbit:
      fv |= bitv
  return (fk, fv)


if __name__ == "__main__":
  import itertools
  import random

  def clauses_to_masks(n, clauses):
    pos = [0] * n
    neg = [0] * n
    for ci, cl in enumerate(clauses):
      for lit in cl:
        v = abs(lit) - 1
        if lit > 0:
          pos[v] |= 1 << ci
        else:
          neg[v] |= 1 << ci
    return pos, neg, (1 << len(clauses)) - 1, n

  def brute_forced_and_sat(n, clauses):
    """Ground truth: the set of all satisfying assignments, from which the
    truly-forced literals (constant across all models) follow."""
    models = []
    for x in range(1 << n):
      ok = True
      for cl in clauses:
        if not any(((x >> (abs(l) - 1)) & 1) == (1 if l > 0 else 0) for l in cl):
          ok = False
          break
      if ok:
        models.append(x)
    return models

  random.seed(7)
  bad = 0
  trials = 0
  for n in range(2, 8):
    for _ in range(400):
      m = random.randint(1, 4 * n)
      clauses = []
      for _ in range(m):
        k = random.choice((1, 2, 3))
        vs = random.sample(range(1, n + 1), min(k, n))
        clauses.append([v if random.random() < .5 else -v for v in vs])
      pos, neg, all_c, nn = clauses_to_masks(n, clauses)
      models = brute_forced_and_sat(n, clauses)
      out = lift_forced(pos, neg, all_c, n)
      trials += 1
      if not models:
        # Lift may or may not prove UNSAT, but it must NEVER claim forced
        # units on an unsat instance, and must never return a wrong verdict.
        if out is not None and out != "TOOBIG" and out[0]:
          # forcing a unit on an UNSAT instance is vacuously sound; skip
          pass
        continue
      if out is None:
        bad += 1
        print("UNSOUND: lift said UNSAT but models exist", clauses)
        continue
      if out == "TOOBIG":
        continue
      fk, fv = out
      # every claimed forced literal must hold in EVERY model
      t = fk
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        want = 1 if (fv >> v) & 1 else 0
        if any(((mod >> v) & 1) != want for mod in models):
          bad += 1
          print("UNSOUND forced unit", v, "=", want, clauses)
          break
        t &= t - 1
  print("anf_lift soundness self-test: %d trials, %s"
        % (trials, "PASS" if bad == 0 else "FAIL %d" % bad))
