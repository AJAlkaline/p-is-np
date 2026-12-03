import random

Clause = list[tuple[int, bool]]


# =====================================================================
# 1. Phase-Transition 3-SAT (Critical Ratio m/n ≈ 4.26, Planted SAT)
# =====================================================================
def gen_phase_transition_3sat(
    n_vars: int = 58, seed: int = 2026
) -> tuple[list[Clause], int, str]:
  """
    Generates a hard random 3-SAT instance right at the phase transition (m ≈ 4.26 * n)
    with a planted satisfying assignment so the ground truth is guaranteed SAT.
    """
  rng = random.Random(seed)
  m_clauses = int(round(4.26 * n_vars))
  secret = rng.getrandbits(n_vars)
  clauses: list[Clause] = []

  while len(clauses) < m_clauses:
    vs = rng.sample(range(n_vars), 3)
    # Draw signs uniformly, rejecting clauses that falsify the planted secret
    c = [(v, bool(rng.randint(0, 1))) for v in vs]
    if any(((secret >> v) & 1) == int(sign) for v, sign in c):
      clauses.append(c)

  return clauses, n_vars, f"SAT (Planted secret = {secret:#x})"


# =====================================================================
# 2. Tseitin Parity Graph on a 3-Regular Graph (Global UNSAT)
# =====================================================================
def gen_tseitin_unsat(
    n_vertices: int = 32, seed: int = 77
) -> tuple[list[Clause], int, str]:
  """
    Builds a random 3-regular graph where every edge is a Boolean variable
    and every vertex enforces XOR(incident edges) = charge[v].
    Setting sum(charge) % 2 == 1 makes the system globally UNSAT with no local conflicts.
    """
  assert n_vertices % 2 == 0, "3-regular graph requires an even vertex count."
  rng = random.Random(seed)

  # Generate a random 3-regular multigraph-free edge list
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
  n_vars = len(edge_list)  # 1.5 * n_vertices variables
  adj: list[list[int]] = [[] for _ in range(n_vertices)]
  for e_idx, (u, v) in enumerate(edge_list):
    adj[u].append(e_idx)
    adj[v].append(e_idx)

  # Assign charges summing to 1 (mod 2) -> guarantees global UNSAT
  charges = [0] * n_vertices
  charges[0] = 1

  clauses: list[Clause] = []
  for v in range(n_vertices):
    e0, e1, e2 = adj[v]
    target = charges[v]
    # Expand (x_e0 ^ x_e1 ^ x_e2 == target) into four 3-SAT clauses
    for b0 in (0, 1):
      for b1 in (0, 1):
        for b2 in (0, 1):
          if (b0 ^ b1 ^ b2) != target:
            # Clause forbids (b0, b1, b2) by negating each bit
            clauses.append(
                [(e0, b0 == 0), (e1, b1 == 0), (e2, b2 == 0)]
            )

  return clauses, n_vars, "UNSAT (Odd parity charge sum over 3-regular graph)"


# =====================================================================
# 3. Pigeonhole Principle PHP(p pigeons -> p-1 holes) (Global UNSAT)
# =====================================================================
def gen_pigeonhole_unsat(pigeons: int = 8) -> tuple[list[Clause], int, str]:
  """
    Encodes placing `pigeons` into `pigeons - 1` holes.
    8 pigeons -> 7 holes produces 56 variables and 204 clauses.
    """
  holes = pigeons - 1
  n_vars = pigeons * holes
  clauses: list[Clause] = []

  # Every pigeon must occupy at least one hole
  for p in range(pigeons):
    clauses.append([(p * holes + h, True) for h in range(holes)])

  # No hole can hold two pigeons
  for h in range(holes):
    for p1 in range(pigeons):
      for p2 in range(p1 + 1, pigeons):
        clauses.append([(p1 * holes + h, False), (p2 * holes + h, False)])

  return clauses, n_vars, f"UNSAT (PHP {pigeons} pigeons -> {holes} holes)"


# =====================================================================
# 4. Binary Multiplier Circuit Factoring (A * B = N, Structured SAT)
# =====================================================================
def gen_factoring_circuit_sat(
    p: int = 3989, q: int = 4001, bits: int = 12
) -> tuple[list[Clause], int, str]:
  """
    Encodes a `bits`-bit * `bits`-bit ripple-carry multiplier circuit in CNF
    and constrains the output bits to equal N = p * q (with non-trivial factors > 1).
    """
  N = p * q
  clauses: list[Clause] = []
  next_var = 0

  def new_var() -> int:
    nonlocal next_var
    v = next_var
    next_var += 1
    return v

  def add_and(a: int, b: int, out: int):
    # out <=> (a & b)
    clauses.extend([
        [(a, False), (b, False), (out, True)],
        [(a, True), (out, False)],
        [(b, True), (out, False)],
    ])

  def add_xor(a: int, b: int, out: int):
    # out <=> (a ^ b)
    clauses.extend([
        [(a, False), (b, False), (out, False)],
        [(a, True), (b, True), (out, False)],
        [(a, True), (b, False), (out, True)],
        [(a, False), (b, True), (out, True)],
    ])

  def add_full_adder(a: int, b: int, cin: int) -> tuple[int, int]:
    t1 = new_var()
    s = new_var()
    t2 = new_var()
    t3 = new_var()
    cout = new_var()
    add_xor(a, b, t1)
    add_xor(t1, cin, s)
    add_and(a, b, t2)
    add_and(t1, cin, t3)
    # cout <=> (t2 | t3)
    clauses.extend([
        [(t2, True), (t3, True), (cout, False)],
        [(t2, False), (cout, True)],
        [(t3, False), (cout, True)],
    ])
    return s, cout

  A = [new_var() for _ in range(bits)]
  B = [new_var() for _ in range(bits)]

  # Prevent trivial 1 * N factorization by requiring at least one upper bit in A and B
  clauses.append([(A[i], True) for i in range(1, bits)])
  clauses.append([(B[i], True) for i in range(1, bits)])

  # Partial products pp[i][j] = A[i] & B[j]
  pp = [[new_var() for _ in range(bits)] for _ in range(bits)]
  for i in range(bits):
    for j in range(bits):
      add_and(A[i], B[j], pp[i][j])

  # Accumulate rows via ripple-carry adders
  acc = pp[0]
  prod_bits = [acc[0]]
  for i in range(1, bits):
    carry = new_var()
    clauses.append([(carry, False)])  # Initial carry-in = 0
    next_acc = []
    for j in range(bits):
      a_bit = acc[j + 1] if (j + 1) < len(acc) else carry
      if (j + 1) >= len(acc):
        zero_bit = new_var()
        clauses.append([(zero_bit, False)])
        a_bit = zero_bit
      s, carry = add_full_adder(a_bit, pp[i][j], carry)
      next_acc.append(s)
    next_acc.append(carry)
    acc = next_acc
    prod_bits.append(acc[0])

  prod_bits.extend(acc[1:])

  # Constrain output bits to equal N = p * q
  for k, out_v in enumerate(prod_bits):
    bit_val = bool((N >> k) & 1)
    clauses.append([(out_v, bit_val)])

  return clauses, next_var, f"SAT (Factors: A={p}, B={q} for N={N})"


if __name__ == "__main__":
  for name, fn in [
      ("1. Phase-Transition 3-SAT", lambda: gen_phase_transition_3sat(58)),
      ("2. Tseitin Parity Graph", lambda: gen_tseitin_unsat(32)),
      ("3. Pigeonhole Principle", lambda: gen_pigeonhole_unsat(8)),
      ("4. Semiprime Factoring", lambda: gen_factoring_circuit_sat(3989, 4001, 12)),
  ]:
    cls, nv, expected = fn()
    print(f"{name}: {nv} vars, {len(cls)} clauses -> Expected: {expected}")
