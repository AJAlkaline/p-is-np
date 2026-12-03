import time
from typing import Optional

from sat_benchmarks import (
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)

# Clause packed as (pos_var_bitmask, neg_var_bitmask)
BitClause = tuple[int, int]


def pack_clauses_to_bitmasks(
    clauses: list[list[tuple[int, bool]]],
) -> list[BitClause]:
  """Packs CNF clauses into pairs of Python integer bitmasks (pos_mask, neg_mask)."""
  packed: list[BitClause] = []
  for c in clauses:
    pos_m = 0
    neg_m = 0
    for v, is_pos in c:
      if is_pos:
        pos_m |= 1 << v
      else:
        neg_m |= 1 << v
    # Skip tautologies where a variable appears both positively and negatively
    if (pos_m & neg_m) == 0:
      packed.append((pos_m, neg_m))
  return packed


def eval_unsat_residual(clauses: list[BitClause], x: int) -> int:
  """
    Evaluates all clauses at integer state `x` using strictly bitwise operations.
    Returns an m-bit integer where bit `i` is 1 iff clause `i` is UNSAT.
    """
  unsat_mask = 0
  for i, (pos_m, neg_m) in enumerate(clauses):
    # Clause is SAT iff (x & pos_m) != 0 OR (~x & neg_m) != 0
    # Equivalently, clause is UNSAT iff ((x & pos_m) | (~x & neg_m)) == 0
    if ((x & pos_m) | (~x & neg_m)) == 0:
      unsat_mask |= 1 << i
  return unsat_mask


def gf2_rref_solve_step(
    col_masks: list[int], rhs_mask: int, n_vars: int, n_eqs: int
) -> tuple[int, int]:
  """
    Pure Python-integer Gauss-Jordan RREF over GF(2).
    - `col_masks`: list of n_vars integers, each an n_eqs-bit column of J.
    - `rhs_mask`: n_eqs-bit integer representing target residual y.
    Returns (dx_step_mask, rank).
    """
  # Transpose column bitmasks into equation row bitmasks augmented with rhs_mask at bit n_vars
  rows: list[int] = []
  for r in range(n_eqs):
    row = 0
    for v in range(n_vars):
      if (col_masks[v] >> r) & 1:
        row |= 1 << v
    if (rhs_mask >> r) & 1:
      row |= 1 << n_vars
    if row:
      rows.append(row)

  num_rows = len(rows)
  p_row = 0
  pivot_cols = 0
  pivot_row_for_col: dict[int, int] = {}

  for v in range(n_vars):
    bit_v = 1 << v
    sel = -1
    for r in range(p_row, num_rows):
      if rows[r] & bit_v:
        sel = r
        break
    if sel == -1:
      continue

    rows[p_row], rows[sel] = rows[sel], rows[p_row]
    pivot_cols |= bit_v
    pivot_row_for_col[v] = p_row

    piv = rows[p_row]
    for r in range(num_rows):
      if r != p_row and (rows[r] & bit_v):
        rows[r] ^= piv

    p_row += 1
    if p_row == num_rows:
      break

  # Extract minimum-weight particular step dx (free variables = 0)
  dx = 0
  rhs_bit = 1 << n_vars
  for v, r in pivot_row_for_col.items():
    if rows[r] & rhs_bit:
      dx |= 1 << v

  return dx, pivot_cols.bit_count()


def gf2_jacobian_newton_probe(
    clauses: list[BitClause],
    n_vars: int,
    known_mask: int,
    val_mask: int,
    max_steps: int = 12,
) -> Optional[int]:
  """
    Runs GF(2) Jacobian Newton iterations on the non-linear clause residual
    using strictly bitwise integer operations, respecting forced `known_mask` bits.
    Returns a full satisfying integer `x` if found, else None.
    """
  free_mask = ((1 << n_vars) - 1) & ~known_mask
  # Initialize x with forced bits locked in and remaining bits 0
  x = (val_mask & known_mask)
  n_eqs = len(clauses)

  best_x = x
  best_err = eval_unsat_residual(clauses, x).bit_count()
  if best_err == 0:
    return best_x

  for step in range(max_steps):
    y = eval_unsat_residual(clauses, x)
    if y == 0:
      return x

    # Build GF(2) Jacobian columns only across unfixed (free) variables
    col_masks = [0] * n_vars
    for v in range(n_vars):
      bit_v = 1 << v
      if free_mask & bit_v:
        col_masks[v] = eval_unsat_residual(clauses, x ^ bit_v) ^ y

    dx, _ = gf2_rref_solve_step(col_masks, y, n_vars, n_eqs)
    dx &= free_mask  # Never disturb forced variables

    if dx == 0:
      # Local Jacobian stalled; apply single-bit shift perturbation on a free variable
      if free_mask == 0:
        return None
      # Pick step-th set bit in free_mask via bit-isolation
      tmp = free_mask
      for _ in range(step % free_mask.bit_count()):
        tmp &= tmp - 1
      dx = tmp & -tmp

    x ^= dx
    err = eval_unsat_residual(clauses, x).bit_count()
    if err == 0:
      return x
    if err < best_err:
      best_err = err
      best_x = x

  return None


def propagate_pure_bitwise(
    clauses: list[BitClause], n_vars: int, known_mask: int, val_mask: int
) -> Optional[tuple[list[BitClause], int, int]]:
  """
    Pure integer-bitwise Boolean Constraint Propagation (BCP) + GF(2) 2-clause XOR RREF.
    Returns (active_clauses, updated_known_mask, updated_val_mask) or None on conflict.
    """
  while True:
    next_clauses: list[BitClause] = []
    new_known = 0
    new_vals = 0
    conflict = False

    # Track binary clauses for GF(2) linear equivalence extraction: (v1, s1, v2, s2)
    bin_pairs: set[tuple[int, int, int, int]] = set()

    for pos_m, neg_m in clauses:
      # Check if already satisfied by known assignments
      if ((val_mask & known_mask & pos_m) | (~val_mask & known_mask & neg_m)) != 0:
        continue

      rem_pos = pos_m & ~known_mask
      rem_neg = neg_m & ~known_mask
      rem_all = rem_pos | rem_neg

      if rem_all == 0:
        return None  # Conflict: all literals falsified

      if rem_all.bit_count() == 1:
        # Forced unit literal
        bit_v = rem_all
        is_pos = 1 if (rem_pos & bit_v) else 0
        if new_known & bit_v:
          prev_val = 1 if (new_vals & bit_v) else 0
          if prev_val != is_pos:
            return None  # Contradictory unit literals
        new_known |= bit_v
        if is_pos:
          new_vals |= bit_v
      else:
        next_clauses.append((rem_pos, rem_neg))
        if rem_all.bit_count() == 2:
          b1 = rem_all & -rem_all
          b2 = rem_all ^ b1
          v1 = b1.bit_length() - 1
          v2 = b2.bit_length() - 1
          s1 = 1 if (rem_pos & b1) else 0
          s2 = 1 if (rem_pos & b2) else 0
          bin_pairs.add((v1, s1, v2, s2))

    # Extract exact GF(2) linear equations from complementary 2-clauses and solve via RREF
    lin_cols = [0] * n_vars
    lin_rhs = 0
    eq_idx = 0
    checked: set[tuple[int, int]] = set()

    for v1, s1, v2, s2 in bin_pairs:
      if (v1, v2) in checked:
        continue
      checked.add((v1, v2))
      if (v1, 1 ^ s1, v2, 1 ^ s2) in bin_pairs:
        lin_cols[v1] |= 1 << eq_idx
        lin_cols[v2] |= 1 << eq_idx
        if s1 == s2:
          lin_rhs |= 1 << eq_idx
        eq_idx += 1

    if eq_idx > 0:
      # Run pure integer RREF on extracted 2-variable parity equations
      rows: list[int] = []
      for r in range(eq_idx):
        row = 0
        for v in range(n_vars):
          if (lin_cols[v] >> r) & 1:
            row |= 1 << v
        if (lin_rhs >> r) & 1:
          row |= 1 << n_vars
        rows.append(row)

      p_row = 0
      for v in range(n_vars):
        bv = 1 << v
        sel = next((r for r in range(p_row, len(rows)) if rows[r] & bv), -1)
        if sel == -1:
          continue
        rows[p_row], rows[sel] = rows[sel], rows[p_row]
        for r in range(len(rows)):
          if r != p_row and (rows[r] & bv):
            rows[r] ^= rows[p_row]
        p_row += 1

      var_all = (1 << n_vars) - 1
      for r_mask in rows:
        lhs = r_mask & var_all
        rhs = (r_mask >> n_vars) & 1
        if lhs == 0 and rhs == 1:
          return None  # Linear parity contradiction -> immediate UNSAT!
        if lhs.bit_count() == 1:
          if new_known & lhs:
            if (1 if (new_vals & lhs) else 0) != rhs:
              return None
          new_known |= lhs
          if rhs:
            new_vals |= lhs

    if new_known == 0:
      return next_clauses, known_mask, val_mask

    known_mask |= new_known
    val_mask = (val_mask & ~new_known) | (new_vals & new_known)
    clauses = next_clauses


def leaf_solve_pure_int_bitwise(
    clauses: list[BitClause],
    n_vars: int,
    known_mask: int,
    val_mask: int,
) -> Optional[int]:
  """
    Exact bit-parallel truth-table AND/OR/shift solver over all remaining free variables
    using strictly Python arbitrary-precision integers.
    """
  free_mask = ((1 << n_vars) - 1) & ~known_mask
  k = free_mask.bit_count()
  total_states = 1 << k
  all_states = (1 << total_states) - 1

  # Map each free variable bit to its repeated-doubling truth-table integer mask
  var_tt_masks: dict[int, int] = {}
  tmp = free_mask
  free_idx = 0
  while tmp:
    low_bit = tmp & -tmp
    v = low_bit.bit_length() - 1
    stride = 1 << free_idx
    m = ((1 << stride) - 1) << stride
    span = stride << 1
    while span < total_states:
      m |= m << span
      span <<= 1
    var_tt_masks[v] = m
    free_idx += 1
    tmp &= tmp - 1

  # Monotonic AND filtering across all active clauses
  surviving = all_states
  for pos_m, neg_m in clauses:
    if ((val_mask & known_mask & pos_m) | (~val_mask & known_mask & neg_m)) != 0:
      continue
    c_mask = 0
    rem_p = pos_m & free_mask
    while rem_p:
      lb = rem_p & -rem_p
      c_mask |= var_tt_masks[lb.bit_length() - 1]
      rem_p &= rem_p - 1

    rem_n = neg_m & free_mask
    while rem_n:
      lb = rem_n & -rem_n
      c_mask |= all_states & ~var_tt_masks[lb.bit_length() - 1]
      rem_n &= rem_n - 1

    surviving &= c_mask
    if surviving == 0:
      return None

  # Extract lowest surviving witness index `u` via bit-isolation (surviving & -surviving)
  u = (surviving & -surviving).bit_length() - 1

  # Reconstruct full n_vars integer assignment using pure bitwise shifts/ORs
  result_x = val_mask & known_mask
  tmp = free_mask
  free_idx = 0
  while tmp:
    lb = tmp & -tmp
    if (u >> free_idx) & 1:
      result_x |= lb
    free_idx += 1
    tmp &= tmp - 1

  return result_x

def solve_pure_bitwise_newton(
    raw_clauses: list[list[tuple[int, bool]]],
    n_vars: int,
    max_leaf_vars: int = 16,
    newton_steps: int = 8,
) -> tuple[Optional[int], dict]:
  """
  Complete pure-Python-integer bitwise SAT solver combining:
  1. Pure bitwise BCP + GF(2) linear RREF
  2. GF(2) Jacobian Newton solver on non-linear clauses
  3. Exact Shannon bitshift branching + arbitrary-precision integer truth-table leaf solver
  """
  clauses = pack_clauses_to_bitmasks(raw_clauses)
  stats = {"newton_hits": 0, "branches": 0, "leaves": 0}

  def _search(
      cls: list[BitClause], known_m: int, val_m: int
  ) -> Optional[int]:
    prop = propagate_pure_bitwise(cls, n_vars, known_m, val_m)
    if prop is None:
      return None
    rem_cls, known_m, val_m = prop

    if not rem_cls:
      return val_m & known_m

    # Run GF(2) Jacobian Newton probe on non-linear residual before branching
    if newton_steps > 0:
      wit = gf2_jacobian_newton_probe(
          rem_cls, n_vars, known_m, val_m, max_steps=newton_steps
      )
      if wit is not None:
        stats["newton_hits"] += 1
        return wit

    free_m = ((1 << n_vars) - 1) & ~known_m
    if free_m.bit_count() <= max_leaf_vars:
      stats["leaves"] += 1
      return leaf_solve_pure_int_bitwise(rem_cls, n_vars, known_m, val_m)

    # Pick most frequent free variable using pure bitmask scanning
    best_bit = free_m & -free_m
    best_score = -1
    tmp = free_m
    while tmp:
      lb = tmp & -tmp
      score = sum(1 for pm, nm in rem_cls if (pm | nm) & lb)
      if score > best_score:
        best_score = score
        best_bit = lb
      tmp &= tmp - 1

    stats["branches"] += 1
    # Branch 1: set best_bit = 1
    res = _search(rem_cls, known_m | best_bit, val_m | best_bit)
    if res is not None:
      return res
    # Branch 0: set best_bit = 0
    return _search(rem_cls, known_m | best_bit, val_m & ~best_bit)

  sol_int = _search(clauses, 0, 0)
  return sol_int, stats


# =====================================================================
# Benchmark Verification Harness
# =====================================================================
if __name__ == "__main__":
  benchmarks = [
      (
          "1. Tseitin Parity Expander",
          lambda: gen_tseitin_unsat(n_vertices=32),
          False,
      ),
      (
          "2. Phase-Transition 3-SAT",
          lambda: gen_phase_transition_3sat(n_vars=42),
          True,
      ),
      (
          "3. Pigeonhole Principle",
          lambda: gen_pigeonhole_unsat(pigeons=7),
          False,
      ),
      (
          "4. Semiprime Factoring",
          lambda: gen_factoring_circuit_sat(p=251, q=257, bits=9),
          True,
      ),
  ]

  for title, gen_fn, expected_sat in benchmarks:
    cls, nv, _ = gen_fn()
    packed = pack_clauses_to_bitmasks(cls)
    t0 = time.perf_counter()
    sol_int, stats = solve_pure_bitwise_newton(
        cls, nv, max_leaf_vars=16, newton_steps=6
    )
    dt = time.perf_counter() - t0

    is_sat = sol_int is not None
    assert is_sat == expected_sat, f"Mismatch on {title}"
    if is_sat:
      assert (
          eval_unsat_residual(packed, sol_int) == 0
      ), f"Invalid witness on {title}"

    status = "SAT  " if is_sat else "UNSAT"
    print(
        f"{title:28s} | {nv:3d}v / {len(cls):4d}c | {status} | {dt:7.3f}s | "
        f"newton_hits={stats['newton_hits']}, branches={stats['branches']:4d}, "
        f"leaves={stats['leaves']:4d}"
    )

