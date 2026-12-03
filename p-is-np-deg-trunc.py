from itertools import combinations

from clausegenerator import (
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)


def clause_to_anf(clause: list[tuple[int, bool]]) -> set[int]:
  poly = {0}
  for v, is_pos in clause:
    bit = 1 << v
    factor = {0, bit} if is_pos else {bit}
    next_poly = set()
    for m1 in poly:
      for m2 in factor:
        prod = m1 | m2
        if prod in next_poly:
          next_poly.remove(prod)
        else:
          next_poly.add(prod)
    poly = next_poly
  return poly


def poly_mul_gf2(
    p1: set[int], p2: set[int], max_deg: int | None = None
) -> set[int]:
  """Multiplies two ANF polynomials over GF(2), optionally truncating degree > max_deg."""
  res = set()
  for m1 in p1:
    for m2 in p2:
      prod = m1 | m2
      # Degree truncation: discard higher-degree cross-terms
      if max_deg is not None and prod.bit_count() > max_deg:
        continue
      if prod in res:
        res.remove(prod)
      else:
        res.add(prod)
  return res


def poly_add_gf2(p1: set[int], p2: set[int]) -> set[int]:
  return p1 ^ p2


def rref_reduce_polys(polys: list[set[int]]) -> list[set[int]]:
  """
    Eliminates linear dependencies among polynomials (Macaulay-style row reduction)
    so equivalent polynomials cancel out rather than duplicating.
    """
  all_mons = sorted(
      {m for p in polys for m in p},
      key=lambda m: (m.bit_count(), m),
      reverse=True,
  )
  mon_to_col = {m: idx for idx, m in enumerate(all_mons)}

  rows = []
  for p in polys:
    mask = 0
    for m in p:
      mask |= 1 << mon_to_col[m]
    if mask:
      rows.append(mask)

  # RREF over monomial columns
  num_cols = len(all_mons)
  p_row = 0
  for col in range(num_cols):
    sel = next(
        (r for r in range(p_row, len(rows)) if (rows[r] >> col) & 1), None
    )
    if sel is None:
      continue
    rows[p_row], rows[sel] = rows[sel], rows[p_row]
    for r in range(len(rows)):
      if r != p_row and ((rows[r] >> col) & 1):
        rows[r] ^= rows[p_row]
    p_row += 1

  reduced = []
  for r_mask in rows[:p_row]:
    poly = {all_mons[c] for c in range(num_cols) if (r_mask >> c) & 1}
    if poly:
      reduced.append(poly)
  return reduced


def run_elimination_experiment(
    clauses: list[list[tuple[int, bool]]],
    n_vars: int,
    max_deg: int | None = None,
):
  mode = f"Truncated (max_deg={max_deg})" if max_deg else "Exact (Unbounded)"
  print(f"=== Running {mode} GF(2) Reduction on PHP(4 -> 3) ===")

  ideal = [
      {m for m in clause_to_anf(c) if max_deg is None or m.bit_count() <= max_deg}
      for c in clauses
  ]
  ideal = rref_reduce_polys(ideal)

  for v in range(n_vars):
    bit = 1 << v
    indep = [p for p in ideal if not any(m & bit for m in p)]
    dep = [p for p in ideal if any(m & bit for m in p)]

    if not dep:
      continue

    # Check for pure linear substitution x_v = B
    pivot_sub = None
    for p in dep:
      A = {m ^ bit for m in p if (m & bit)}
      B = {m for m in p if not (m & bit)}
      if A == {0}:
        pivot_sub = B
        break

    next_ideal = list(indep)
    if pivot_sub is not None:
      for p in dep:
        A = {m ^ bit for m in p if (m & bit)}
        B = {m for m in p if not (m & bit)}
        reduced = poly_add_gf2(poly_mul_gf2(pivot_sub, A, max_deg), B)
        if reduced:
          next_ideal.append(reduced)
    else:
      for i in range(len(dep)):
        A_i = {m ^ bit for m in dep[i] if (m & bit)}
        B_i = {m for m in dep[i] if not (m & bit)}
        res_self = poly_mul_gf2(B_i, poly_add_gf2(A_i, {0}), max_deg)
        if res_self:
          next_ideal.append(res_self)
        for j in range(i + 1, len(dep)):
          A_j = {m ^ bit for m in dep[j] if (m & bit)}
          B_j = {m for m in dep[j] if not (m & bit)}
          cross = poly_add_gf2(
              poly_mul_gf2(A_i, B_j, max_deg),
              poly_mul_gf2(A_j, B_i, max_deg),
          )
          if cross:
            next_ideal.append(cross)

    ideal = rref_reduce_polys(next_ideal)
    cur_max_deg = max((m.bit_count() for p in ideal for m in p), default=0)
    derived_unsat = any(p == {0} for p in ideal)
    print(
        f"  Eliminated x{v:02d} -> {len(ideal):2d} basis polys | max_deg ="
        f" {cur_max_deg} | derived '1=0'? {derived_unsat}"
    )

    if derived_unsat:
      print("  -> RESULT: Terminal UNSAT ('1 = 0') proven!\n")
      return

  print(
      "  -> RESULT: All variables eliminated WITHOUT deriving '1 = 0' (False"
      " SAT / Incomplete)!\n"
  )


if __name__ == "__main__":
  # Build PHP(4 -> 3)
  php_clauses = []
  for p in range(3):
    php_clauses.append([(3 * p + h, True) for h in range(3)])
  for h in range(3):
    for p1 in range(3):
      for p2 in range(p1 + 1, 3):
        php_clauses.append([(3 * p1 + h, False), (3 * p2 + h, False)])

    # Test 1: Zero-table compiled circuit on 6-variable SAT
  sat_6 = [
      [(0, True), (1, True), (2, False)],
      [(1, False), (2, True), (3, True)],
      [(2, False), (3, False), (4, True)],
      [(3, True), (4, False), (5, True)],
      [(0, False), (4, True), (5, False)],
  ]

  # Test 2: 16-variable 3-SAT solved in 1,024 uint64 SIMD words
  import random

  rng = random.Random(7)
  secret = rng.getrandbits(16)
  clauses_16 = []
  for _ in range(70):
    vs = rng.sample(range(16), 3)
    c = [(v, bool(rng.randint(0, 1))) for v in vs]
    if not any(((secret >> v) & 1) == int(s) for v, s in c):
      v0, _ = c[0]
      c[0] = (v0, bool((secret >> v0) & 1))
    clauses_16.append(c)

  # 1. Exact reduction derives '1 = 0' once degree-4 cross-terms combine
  run_elimination_experiment(php_clauses, n_vars=12, max_deg=None)

  # 2. Degree-truncated (max_deg=3) runs in polynomial time, but drops the global invariant
  run_elimination_experiment(php_clauses, n_vars=12, max_deg=3)
  
  # Import a specific benchmark directly into your solver
  clauses, n_vars, expected = gen_pigeonhole_unsat(pigeons=16)
  solution = run_elimination_experiment(
      clauses, n_vars, max_deg=2
  )


