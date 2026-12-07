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


def build_system(pos, neg, all_c, n, known=0, vals=0, xl_rounds=0, max_cols=1 << 16):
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
  # nothing is dropped, but max_cols caps the blow-up.
  for _ in range(xl_rounds):
    free = ((1 << n) - 1) & ~known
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


def lift_forced(pos, neg, all_c, n, known=0, vals=0, xl_rounds=0, max_cols=1 << 16):
  """Run the exact ANF lift and extract SOUND deductions under the partial
  assignment (known, vals). Returns one of:
      None                    -> UNSAT proven (linear-system contradiction)
      (fk, fv)                -> forced-known / forced-vals bitmasks of
                                 NEW forced literals (fk & ~known); may be 0
      "TOOBIG"                -> monomial count exceeded max_cols; no verdict
  """
  built = build_system(pos, neg, all_c, n, known, vals, xl_rounds, max_cols)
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
