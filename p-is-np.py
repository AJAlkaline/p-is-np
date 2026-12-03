from typing import Callable


def compile_cnf_to_bitwise_fn(
    clauses: list[list[tuple[int, bool]]], n_vars: int
) -> Callable[[], int]:
  """
    Compiles a CNF formula into a standalone Python function containing ONLY
    bitwise AND (&), OR (|), NOT (~), and shifts (<<, >>)—with zero lookup lists.
    """
  total_bits = 1 << n_vars
  all_ones_literal = f"((1 << {total_bits}) - 1)"

  # Build inline repeated-doubling shift expressions only for variables used in clauses
  used_vars = sorted({v for c in clauses for v, _ in c})
  lines = [
      "def _compiled_circuit():",
      f"    ALL = {all_ones_literal}",
  ]

  for v in used_vars:
    stride = 1 << v
    # Synthesize variable mask purely via shift + OR
    expr = f"(((1 << {stride}) - 1) << {stride})"
    span = stride << 1
    while span < total_bits:
      expr = f"({expr} | ({expr} << {span}))"
      span <<= 1
    lines.append(f"    v{v} = {expr}")

  lines.append("    surviving = ALL")
  for clause in clauses:
    if not clause:
      lines.append("    return 0")
      break
    lit_exprs = [
        f"v{v}" if is_pos else f"(ALL & ~v{v})" for v, is_pos in clause
    ]
    clause_expr = " | ".join(lit_exprs)
    lines.append(f"    surviving &= ({clause_expr})")
    lines.append("    if not surviving: return 0")

  lines.append("    return surviving")

  source_code = "\n".join(lines)
  namespace = {}
  exec(source_code, {}, namespace)
  return namespace["_compiled_circuit"]


import numpy as np

def solve_sat_simd_64bit(
    clauses: list[list[tuple[int, bool]]], n_vars: int
) -> int | None:
  """
    Vectorized 64-bit word-chunked SAT solver using NumPy uint64 SIMD arrays.
    Preserves exact monotonic AND/OR/shift semantics across fixed 64-bit words.
    """
  # Ensure at least 1 full 64-bit word (n_vars >= 6)
  eff_vars = max(n_vars, 6)
  num_words = 1 << (eff_vars - 6)
  ALL_64 = np.uint64(0xFFFFFFFFFFFFFFFF)

  # 1. Precompute 64-bit intra-word masks for variables 0..5
  low_masks = []
  for v in range(6):
    stride = 1 << v
    m = np.uint64(((1 << stride) - 1) << stride)
    span = stride << 1
    while span < 64:
      m |= m << np.uint64(span)
      span <<= 1
    low_masks.append(m)

  # Helper to materialize a variable's chunked mask across `num_words` uint64 lanes
  def get_var_chunks(v: int) -> np.ndarray:
    if v < 6:
      return np.full(num_words, low_masks[v], dtype=np.uint64)
    # High variable v >= 6 alternates blocks of `word_stride` 0-words and 1-words
    word_stride = 1 << (v - 6)
    idx = np.arange(num_words, dtype=np.uint64)
    # Bit test via shift & AND: ((idx >> (v - 6)) & 1) * ALL_64
    active = ((idx >> np.uint64(v - 6)) & np.uint64(1)) * ALL_64
    return active

  var_chunks = [get_var_chunks(v) for v in range(n_vars)]

  # 2. Monotonic SIMD AND filtering across all 64-bit words
  surviving = np.full(num_words, ALL_64, dtype=np.uint64)
  for clause in clauses:
    c_chunks = np.zeros(num_words, dtype=np.uint64)
    for v, is_pos in clause:
      vm = var_chunks[v]
      c_chunks |= vm if is_pos else (ALL_64 ^ vm)
    surviving &= c_chunks
    if not np.any(surviving):
      return None  # All 64-bit lanes collapsed to 0 => Terminal UNSAT

  # 3. Extract witness via Shannon shift/split across words, then inside winning word
  # Find first non-zero 64-bit word (high variables v >= 6)
  nonzero_words = np.flatnonzero(surviving)
  word_idx = int(nonzero_words[0])
  word_val = int(surviving[word_idx])

  # Shannon shift inside the winning 64-bit word (low variables v = 5..0)
  low_assign = 0
  for v in range(min(n_vars, 6) - 1, -1, -1):
    stride = 1 << v
    m = int(low_masks[v])
    branch_1 = (word_val & m) >> stride
    if branch_1:
      low_assign |= 1 << v
      word_val = branch_1
    else:
      word_val &= int(ALL_64) & ~m

  # Combine high word index (bits >= 6) with intra-word bits (0..5)
  full_assign = (word_idx << 6) | low_assign
  return full_assign & ((1 << n_vars) - 1)


# =====================================================================
# Verification on 16-Variable Instance (65,536 states = 1,024 uint64 words)
# =====================================================================
if __name__ == "__main__":
  # Test 1: Zero-table compiled circuit on 6-variable SAT
  sat_6 = [
      [(0, True), (1, True), (2, False)],
      [(1, False), (2, True), (3, True)],
      [(2, False), (3, False), (4, True)],
      [(3, True), (4, False), (5, True)],
      [(0, False), (4, True), (5, False)],
  ]
  circuit_fn = compile_cnf_to_bitwise_fn(sat_6, n_vars=6)
  mask_out = circuit_fn()
  print(f"Compiled Circuit Surviving States: {mask_out.bit_count()}/64")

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

  witness = solve_sat_simd_64bit(clauses_16, n_vars=16)
  assert witness is not None
  assert all(
      any(((witness >> v) & 1) == int(s) for v, s in c) for c in clauses_16
  )
  print(f"SIMD 64-bit Witness (16 vars): {witness:016b} (Verified SAT)")
