import random


class ColumnJacobianBuilder:
  """
  Builds a SAT instance directly in column-major Jacobian integer bitmasks:
  - pos_col[v]: m-bit integer where bit `c` is 1 iff variable `v` is positive in clause `c`.
  - neg_col[v]: m-bit integer where bit `c` is 1 iff variable `v` is negative in clause `c`.
  """

  def __init__(self, n_vars: int = 0):
    self.n_vars = n_vars
    self.pos_col: list[int] = [0] * n_vars
    self.neg_col: list[int] = [0] * n_vars
    self.num_clauses = 0

  def new_var(self) -> int:
    v = self.n_vars
    self.n_vars += 1
    self.pos_col.append(0)
    self.neg_col.append(0)
    return v

  def add_clause(self, *lits: tuple[int, bool]):
    """Emits a clause directly into the column bitmasks."""
    p_m = 0
    n_m = 0
    for v, is_pos in lits:
      if is_pos:
        p_m |= 1 << v
      else:
        n_m |= 1 << v

    # Skip tautologies where (x_v | ~x_v) appears in the same clause
    if (p_m & n_m) != 0:
      return

    bit_c = 1 << self.num_clauses

    tmp = p_m
    while tmp:
      lb = tmp & -tmp
      self.pos_col[lb.bit_length() - 1] |= bit_c
      tmp &= tmp - 1

    tmp = n_m
    while tmp:
      lb = tmp & -tmp
      self.neg_col[lb.bit_length() - 1] |= bit_c
      tmp &= tmp - 1

    self.num_clauses += 1

  def build(self) -> tuple[list[int], list[int], int, int]:
    """Returns (pos_col, neg_col, all_clauses_mask, n_vars)."""
    all_clauses_mask = (1 << self.num_clauses) - 1
    return self.pos_col, self.neg_col, all_clauses_mask, self.n_vars


# =====================================================================
# 1. Phase-Transition 3-SAT (Direct Column Bitmasks)
# =====================================================================
def gen_phase_transition_3sat(
    n_vars: int = 58, seed: int = 2026
) -> tuple[list[int], list[int], int, int, str]:
  """
  Generates a critical-ratio (m ≈ 4.26 * n) random 3-SAT instance directly
  in column-major Jacobian bitmasks with a planted SAT witness.
  """
  rng = random.Random(seed)
  m_target = int(round(4.26 * n_vars))
  secret = rng.getrandbits(n_vars)
  builder = ColumnJacobianBuilder(n_vars)

  while builder.num_clauses < m_target:
    vs = rng.sample(range(n_vars), 3)
    c = [(v, bool(rng.randint(0, 1))) for v in vs]
    if any(((secret >> v) & 1) == int(sign) for v, sign in c):
      builder.add_clause(*c)

  pos_c, neg_c, all_c, nv = builder.build()
  return pos_c, neg_c, all_c, nv, f"SAT (Planted secret = {secret:#x})"


# =====================================================================
# 2. Tseitin Parity Graph on a 3-Regular Graph (Direct Column Bitmasks)
# =====================================================================
def gen_tseitin_unsat(
    n_vertices: int = 32, seed: int = 77
) -> tuple[list[int], list[int], int, int, str]:
  """
  Builds a 3-regular graph parity instance directly into column-major bitmasks
  with odd total vertex charge (globally UNSAT).
  """
  assert n_vertices % 2 == 0, "3-regular graph requires an even vertex count."
  rng = random.Random(seed)

  while True:
    stubs = [v for v in range(n_vertices) for _ in range(3)]
    rng.shuffle(stubs)
    edges = set()
    valid = True
    for i in range(0, len(stubs), 2):
      u, v = stubs[i], stubs[i + 1]
      if u == v or (min(u, v), max(u, v)) in edges:
        valid = False
        break
      edges.add((min(u, v), max(u, v)))
    if valid:
      break

  edge_list = sorted(edges)
  n_vars = len(edge_list)
  adj: list[list[int]] = [[] for _ in range(n_vertices)]
  for e_idx, (u, v) in enumerate(edge_list):
    adj[u].append(e_idx)
    adj[v].append(e_idx)

  charges = [0] * n_vertices
  charges[0] = 1

  builder = ColumnJacobianBuilder(n_vars)
  for v in range(n_vertices):
    e0, e1, e2 = adj[v]
    target = charges[v]
    for b0 in (0, 1):
      for b1 in (0, 1):
        for b2 in (0, 1):
          if (b0 ^ b1 ^ b2) != target:
            builder.add_clause((e0, b0 == 0), (e1, b1 == 0), (e2, b2 == 0))

  pos_c, neg_c, all_c, nv = builder.build()
  return (
      pos_c,
      neg_c,
      all_c,
      nv,
      "UNSAT (Odd parity charge sum over 3-regular graph)",
  )


# =====================================================================
# 3. Pigeonhole Principle PHP(p -> p-1) (Direct Column Bitmasks)
# =====================================================================
def gen_pigeonhole_unsat(
    pigeons: int = 8,
) -> tuple[list[int], list[int], int, int, str]:
  """
  Encodes placing `pigeons` into `pigeons - 1` holes directly into column bitmasks.
  """
  holes = pigeons - 1
  n_vars = pigeons * holes
  builder = ColumnJacobianBuilder(n_vars)

  for p in range(pigeons):
    builder.add_clause(*[(p * holes + h, True) for h in range(holes)])

  for h in range(holes):
    for p1 in range(pigeons):
      for p2 in range(p1 + 1, pigeons):
        builder.add_clause((p1 * holes + h, False), (p2 * holes + h, False))

  pos_c, neg_c, all_c, nv = builder.build()
  return (
      pos_c,
      neg_c,
      all_c,
      nv,
      f"UNSAT (PHP {pigeons} pigeons -> {holes} holes)",
  )


# =====================================================================
# 4. Binary Multiplier Circuit Factoring (Direct Column Bitmasks)
# =====================================================================
def gen_factoring_circuit_sat(
    p: int = 3989, q: int = 4001, bits: int = 12
) -> tuple[list[int], list[int], int, int, str]:
  """
  Encodes a `bits`-bit * `bits`-bit binary multiplier circuit constrained to N = p * q
  directly into column-major Jacobian bitmasks.
  """
  N = p * q
  builder = ColumnJacobianBuilder(0)

  def add_and(a: int, b: int, out: int):
    builder.add_clause((a, False), (b, False), (out, True))
    builder.add_clause((a, True), (out, False))
    builder.add_clause((b, True), (out, False))

  def add_xor(a: int, b: int, out: int):
    builder.add_clause((a, False), (b, False), (out, False))
    builder.add_clause((a, True), (b, True), (out, False))
    builder.add_clause((a, True), (b, False), (out, True))
    builder.add_clause((a, False), (b, True), (out, True))

  def add_full_adder(a: int, b: int, cin: int) -> tuple[int, int]:
    t1 = builder.new_var()
    s = builder.new_var()
    t2 = builder.new_var()
    t3 = builder.new_var()
    cout = builder.new_var()
    add_xor(a, b, t1)
    add_xor(t1, cin, s)
    add_and(a, b, t2)
    add_and(t1, cin, t3)
    builder.add_clause((t2, True), (t3, True), (cout, False))
    builder.add_clause((t2, False), (cout, True))
    builder.add_clause((t3, False), (cout, True))
    return s, cout

  A = [builder.new_var() for _ in range(bits)]
  B = [builder.new_var() for _ in range(bits)]

  # Prevent trivial 1 * N factorization
  builder.add_clause(*[(A[i], True) for i in range(1, bits)])
  builder.add_clause(*[(B[i], True) for i in range(1, bits)])

  pp = [[builder.new_var() for _ in range(bits)] for _ in range(bits)]
  for i in range(bits):
    for j in range(bits):
      add_and(A[i], B[j], pp[i][j])

  acc = pp[0]
  prod_bits = [acc[0]]
  for i in range(1, bits):
    carry = builder.new_var()
    builder.add_clause((carry, False))
    next_acc = []
    for j in range(bits):
      if (j + 1) < len(acc):
        a_bit = acc[j + 1]
      else:
        a_bit = builder.new_var()
        builder.add_clause((a_bit, False))
      s, carry = add_full_adder(a_bit, pp[i][j], carry)
      next_acc.append(s)
    next_acc.append(carry)
    acc = next_acc
    prod_bits.append(acc[0])

  prod_bits.extend(acc[1:])

  for k, out_v in enumerate(prod_bits):
    bit_val = bool((N >> k) & 1)
    builder.add_clause((out_v, bit_val))

  pos_c, neg_c, all_c, nv = builder.build()
  return pos_c, neg_c, all_c, nv, f"SAT (Factors: A={p}, B={q} for N={N})"


if __name__ == "__main__":
  for name, fn in [
      ("1. Phase-Transition 3-SAT", lambda: gen_phase_transition_3sat(58)),
      ("2. Tseitin Parity Graph", lambda: gen_tseitin_unsat(32)),
      ("3. Pigeonhole Principle", lambda: gen_pigeonhole_unsat(8)),
      ("4. Semiprime Factoring", lambda: gen_factoring_circuit_sat(3989, 4001, 12)),
  ]:
    pos_c, neg_c, all_c, nv, expected = fn()
    print(
        f"{name}: {nv} vars, {all_c.bit_count()} clauses (col_bits={all_c.bit_length()}) ->"
        f" Expected: {expected}"
    )
