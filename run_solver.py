import math
import time
from typing import Optional
import numpy as np

# Optional CUDA support via Numba; falls back cleanly to 64-bit NumPy SIMD if unavailable
try:
  from numba import cuda, uint64

  HAS_CUDA = cuda.is_available()
except Exception:
  HAS_CUDA = False

# Import the benchmark generators from sat_benchmarks.py
from sat_benchmarks import (
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)

Clause = list[tuple[int, bool]]
XorConstraint = tuple[list[int], int]  # (sorted_var_indices, rhs_parity_0_or_1)


# =====================================================================
# 1. Extended DIMACS Importer (Supports Standard Clauses + 'x' XOR Lines)
# =====================================================================
def import_extended_dimacs(
    filepath: str,
) -> tuple[list[Clause], list[XorConstraint], int]:
  """
    Parses standard DIMACS CNF files AND CryptoMiniSat-style extended XOR lines
    (e.g., 'x 1 -2 3 0' meaning x1 ^ ~x2 ^ x3 = True).
    Returns (cnf_clauses, xor_constraints, n_vars).
    """
  with open(filepath, "r", encoding="utf-8") as f:
    lines = f.readlines()

  clauses: list[Clause] = []
  xors: list[XorConstraint] = []
  n_vars = 0

  for raw_line in lines:
    line = raw_line.strip()
    if not line or line.startswith(("c", "%", "0")):
      continue
    if line.startswith("p cnf"):
      parts = line.split()
      n_vars = int(parts[2])
      continue

    is_xor = line.startswith("x")
    tokens = line[1:].split() if is_xor else line.split()

    lits: list[tuple[int, bool]] = []
    for tok in tokens:
      lit = int(tok)
      if lit == 0:
        if lits:
          if is_xor:
            # Normalize ~x_i as (x_i ^ 1): flip RHS parity for each negated literal
            rhs = 1
            vars_in_xor = set()
            for v, sign in lits:
              if not sign:
                rhs ^= 1
              if v in vars_in_xor:
                vars_in_xor.remove(v)  # x ^ x = 0 in GF(2)
              else:
                vars_in_xor.add(v)
            xors.append((sorted(vars_in_xor), rhs))
          else:
            clauses.append(lits)
          lits = []
      else:
        v = abs(lit) - 1
        n_vars = max(n_vars, v + 1)
        lits.append((v, lit > 0))

  return clauses, xors, n_vars


# =====================================================================
# 2. GF(2) Linear + Parity Subspace Extractor (RREF)
# =====================================================================
def extract_and_solve_gf2_linear(
    clauses: list[Clause], xors: list[XorConstraint], n_vars: int
) -> Optional[tuple[dict[int, bool], list[XorConstraint]]]:
  """
    Extracts all exact GF(2) linear equations from:
    - Explicit 'x' XOR constraints
    - Unit clauses (x_i = val)
    - Complementary 2-clause pairs ((x_i | ~x_j) & (~x_i | x_j) => x_i ^ x_j = 0)
    Reduces via RREF to derive forced single-variable assignments and simplified XORs.
    Returns None if inconsistent (UNSAT), else (forced_assignments, reduced_xors).
    """
  rows: list[int] = []

  def add_eq(var_list: list[int], rhs: int):
    mask = 0
    for v in var_list:
      mask ^= 1 << v
    if rhs & 1:
      mask |= 1 << n_vars
    rows.append(mask)

  for v_list, rhs in xors:
    add_eq(v_list, rhs)

  binary_set = set()
  for c in clauses:
    lits = {}
    taut = False
    for v, s in c:
      if v in lits and lits[v] != s:
        taut = True
        break
      lits[v] = s
    if taut:
      continue
    items = sorted(lits.items())
    if len(items) == 0:
      return None
    elif len(items) == 1:
      v, s = items[0]
      add_eq([v], 1 if s else 0)
    elif len(items) == 2:
      binary_set.add(tuple(items))

  checked = set()
  for (v1, s1), (v2, s2) in binary_set:
    if (v1, v2) in checked:
      continue
    checked.add((v1, v2))
    if ((v1, not s1), (v2, not s2)) in binary_set:
      add_eq([v1, v2], 1 if s1 == s2 else 0)

  if not rows:
    return {}, []

  # Gauss-Jordan Elimination to RREF
  pivots: dict[int, int] = {}
  p_row = 0
  for col in range(n_vars):
    sel = next(
        (r for r in range(p_row, len(rows)) if (rows[r] >> col) & 1), None
    )
    if sel is None:
      continue
    rows[p_row], rows[sel] = rows[sel], rows[p_row]
    pivots[col] = p_row
    for r in range(len(rows)):
      if r != p_row and ((rows[r] >> col) & 1):
        rows[r] ^= rows[p_row]
    p_row += 1

  # Check for 0 = 1 contradiction
  for r in range(p_row, len(rows)):
    if (rows[r] >> n_vars) & 1:
      return None

  forced: dict[int, bool] = {}
  reduced_xors: list[XorConstraint] = []
  var_mask_all = (1 << n_vars) - 1

  for r_mask in rows[:p_row]:
    lhs = r_mask & var_mask_all
    rhs = (r_mask >> n_vars) & 1
    if lhs == 0:
      if rhs == 1:
        return None
      continue
    if lhs.bit_count() == 1:
      v = lhs.bit_length() - 1
      forced[v] = bool(rhs)
    else:
      vs = [v for v in range(n_vars) if (lhs >> v) & 1]
      reduced_xors.append((vs, rhs))

  return forced, reduced_xors


# =====================================================================
# 3. Leaf Bit-Parallel Solvers (64-Bit NumPy SIMD & CUDA GPU)
# =====================================================================
_LOW_MASKS_64 = []
for _v in range(6):
  _stride = 1 << _v
  _m = ((1 << _stride) - 1) << _stride
  _span = _stride << 1
  while _span < 64:
    _m |= _m << _span
    _span <<= 1
  _LOW_MASKS_64.append(_m)


def leaf_solve_simd_64bit(clauses: list[Clause], n_vars: int) -> Optional[int]:
  """Evaluates all 2^n_vars states in 64-bit NumPy SIMD words."""
  eff_vars = max(n_vars, 6)
  num_words = 1 << (eff_vars - 6)
  ALL_64 = np.uint64(0xFFFFFFFFFFFFFFFF)

  idx = np.arange(num_words, dtype=np.uint64)
  var_chunks = []
  for v in range(n_vars):
    if v < 6:
      var_chunks.append(
          np.full(num_words, np.uint64(_LOW_MASKS_64[v]), dtype=np.uint64)
      )
    else:
      var_chunks.append(((idx >> np.uint64(v - 6)) & np.uint64(1)) * ALL_64)

  surviving = np.full(num_words, ALL_64, dtype=np.uint64)
  for clause in clauses:
    c_mask = np.zeros(num_words, dtype=np.uint64)
    for v, sign in clause:
      vm = var_chunks[v]
      c_mask |= vm if sign else (ALL_64 ^ vm)
    surviving &= c_mask
    if not np.any(surviving):
      return None

  word_idx = int(np.flatnonzero(surviving)[0])
  word_val = int(surviving[word_idx])

  low_assign = 0
  for v in range(min(n_vars, 6) - 1, -1, -1):
    stride = 1 << v
    m = _LOW_MASKS_64[v]
    b1 = (word_val & m) >> stride
    if b1:
      low_assign |= 1 << v
      word_val = b1
    else:
      word_val &= 0xFFFFFFFFFFFFFFFF & ~m

  return ((word_idx << 6) | low_assign) & ((1 << n_vars) - 1)


def leaf_solve_cuda(clauses: list[Clause], n_vars: int) -> Optional[int]:
  """Compiles and executes a fused CUDA kernel for <= 28 variables."""
  if not HAS_CUDA:
    return leaf_solve_simd_64bit(clauses, n_vars)

  eff_vars = max(n_vars, 6)
  num_words = 1 << (eff_vars - 6)

  clause_lines = []
  for clause in clauses:
    if not clause:
      return None
    lits = []
    for v, sign in clause:
      if v < 6:
        mh = f"uint64(0x{_LOW_MASKS_64[v]:016x})"
        lits.append(mh if sign else f"(~{mh})")
      else:
        be = f"((tid >> uint64({v - 6})) & uint64(1))"
        me = f"(uint64(0) - {be})"
        lits.append(me if sign else f"(~{me})")
    clause_lines.append(f"    surviving &= ({' | '.join(lits)})")
    clause_lines.append("    if surviving == uint64(0): return")

  src = f"""
from numba import cuda, uint64
@cuda.jit
def _k(num_words, found, w_idx, w_val):
    tid = uint64(cuda.grid(1))
    if tid >= num_words: return
    surviving = uint64(0xFFFFFFFFFFFFFFFF)
{chr(10).join(clause_lines)}
    if cuda.atomic.cas(found, 0, 1) == 0:
        w_idx[0] = tid
        w_val[0] = surviving
"""
  ns = {}
  exec(src, ns)
  kernel = ns["_k"]

  d_found = cuda.to_device(np.zeros(1, dtype=np.int32))
  d_widx = cuda.to_device(np.zeros(1, dtype=np.uint64))
  d_wval = cuda.to_device(np.zeros(1, dtype=np.uint64))

  tpb = 256
  blocks = math.ceil(num_words / tpb)
  kernel[blocks, tpb](np.uint64(num_words), d_found, d_widx, d_wval)
  cuda.synchronize()

  if int(d_found.copy_to_host()[0]) == 0:
    return None

  word_idx = int(d_widx.copy_to_host()[0])
  word_val = int(d_wval.copy_to_host()[0])

  low_assign = 0
  for v in range(min(n_vars, 6) - 1, -1, -1):
    stride = 1 << v
    m = _LOW_MASKS_64[v]
    b1 = (word_val & m) >> stride
    if b1:
      low_assign |= 1 << v
      word_val = b1
    else:
      word_val &= 0xFFFFFFFFFFFFFFFF & ~m

  return ((word_idx << 6) | low_assign) & ((1 << n_vars) - 1)


# =====================================================================
# 4. Unified Solver: GF(2) RREF + BCP + Cube-and-Conquer + Leaf Backend
# =====================================================================
def propagate_all(
    clauses: list[Clause], xors: list[XorConstraint], assign: dict[int, bool]
) -> Optional[tuple[list[Clause], list[XorConstraint], dict[int, bool]]]:
  """Alternates Boolean Constraint Propagation (BCP) and GF(2) Gaussian elimination."""
  cur_assign = dict(assign)
  cur_clauses = clauses
  cur_xors = xors

  while True:
    # 1. Simplify CNF clauses under current assignment
    next_clauses: list[Clause] = []
    new_units: dict[int, bool] = {}

    for c in cur_clauses:
      sat = False
      rem = []
      for v, s in c:
        if v in cur_assign:
          if cur_assign[v] == s:
            sat = True
            break
        else:
          rem.append((v, s))
      if sat:
        continue
      if not rem:
        return None
      if len(rem) == 1:
        uv, us = rem[0]
        if uv in new_units and new_units[uv] != us:
          return None
        new_units[uv] = us
      else:
        next_clauses.append(rem)

    # 2. Simplify XOR constraints under current assignment
    next_xors: list[XorConstraint] = []
    for vs, rhs in cur_xors:
      rem_vs = []
      cur_rhs = rhs
      for v in vs:
        if v in cur_assign:
          cur_rhs ^= int(cur_assign[v])
        else:
          rem_vs.append(v)

      if not rem_vs:
        if cur_rhs != 0:
          return None
      elif len(rem_vs) == 1:
        uv = rem_vs[0]
        us = bool(cur_rhs)
        if uv in new_units and new_units[uv] != us:
          return None
        new_units[uv] = us
      else:
        next_xors.append((rem_vs, cur_rhs))

    if new_units:
      cur_assign.update(new_units)
      cur_clauses = next_clauses
      cur_xors = next_xors
      continue

    # 3. Run GF(2) RREF to uncover hidden linear deductions
    max_v = max(
        [0]
        + [v for c in next_clauses for v, _ in c]
        + [v for vs, _ in next_xors for v in vs]
    )
    gf2_res = extract_and_solve_gf2_linear(next_clauses, next_xors, max_v + 1)
    if gf2_res is None:
      return None

    forced, reduced_xors = gf2_res
    if forced:
      for uv, us in forced.items():
        if uv in cur_assign and cur_assign[uv] != us:
          return None
      cur_assign.update(forced)
      cur_clauses = next_clauses
      cur_xors = reduced_xors
      continue

    return next_clauses, reduced_xors, cur_assign


def solve_unified(
    clauses: list[Clause],
    n_vars: int,
    xors: Optional[list[XorConstraint]] = None,
    use_cuda: bool = True,
    max_leaf_vars: int = 20,
) -> tuple[Optional[list[int]], dict]:
  """
  Unified end-to-end solver returning (assignment_list_or_None, stats_dict).
  """
  xors = xors or []
  leaf_fn = (
      leaf_solve_cuda if (use_cuda and HAS_CUDA) else leaf_solve_simd_64bit
  )
  stats = {
      "backend": "CUDA" if (use_cuda and HAS_CUDA) else "NumPy-SIMD-64",
      "branches": 0,
      "leaf_calls": 0,
  }

  def _search(
      cls: list[Clause], xrs: list[XorConstraint], assign: dict[int, bool]
  ) -> Optional[dict[int, bool]]:
    prop = propagate_all(cls, xrs, assign)
    if prop is None:
      return None
    rem_cls, rem_xrs, full_assign = prop

    # Expand any remaining multi-variable XORs into CNF clauses for leaf evaluation
    leaf_cls = list(rem_cls)
    for vs, rhs in rem_xrs:
      k_xor = len(vs)
      for mask in range(1 << k_xor):
        if mask.bit_count() % 2 != rhs:
          leaf_cls.append(
              [(vs[i], ((mask >> i) & 1) == 0) for i in range(k_xor)]
          )

    if not leaf_cls:
      for v in range(n_vars):
        full_assign.setdefault(v, False)
      return full_assign

    active_vars = sorted({v for c in leaf_cls for v, _ in c})
    k = len(active_vars)

    if k <= max_leaf_vars:
      stats["leaf_calls"] += 1
      remap = {old_v: i for i, old_v in enumerate(active_vars)}
      sub_cls = [[(remap[v], s) for v, s in c] for c in leaf_cls]
      wit = leaf_fn(sub_cls, k)
      if wit is None:
        return None
      for old_v, i in remap.items():
        full_assign[old_v] = bool((wit >> i) & 1)
      for v in range(n_vars):
        full_assign.setdefault(v, False)
      return full_assign

    # Score variables using MOMs (Maximum Occurrences in Minimum-size clauses)
    scores: dict[int, float] = {}
    for c in leaf_cls:
      w = 1.0 / (1 << min(len(c), 10))
      for v, _ in c:
        scores[v] = scores.get(v, 0.0) + w
    branch_v = max(active_vars, key=lambda v: scores[v])

    stats["branches"] += 1
    for val in (True, False):
      nxt = dict(full_assign)
      nxt[branch_v] = val
      res = _search(rem_cls, rem_xrs, nxt)
      if res is not None:
        return res

    return None

  sol_map = _search(clauses, xors, {})
  if sol_map is None:
    return None, stats
  return [1 if sol_map[v] else 0 for v in range(n_vars)], stats


# =====================================================================
# 5. Benchmark Timing Harness
# =====================================================================
def verify_solution(
    clauses: list[Clause], xors: list[XorConstraint], sol: list[int]
) -> bool:
  cnf_ok = all(any((sol[v] == 1) == s for v, s in c) for c in clauses)
  xor_ok = all((sum(sol[v] for v in vs) % 2) == rhs for vs, rhs in xors)
  return cnf_ok and xor_ok


if __name__ == "__main__":
  print(
      f"Initialized Unified Solver | CUDA Available: {HAS_CUDA} | Backend:"
      f" {'CUDA' if HAS_CUDA else 'NumPy-SIMD-64'}\n"
  )

  # Note: Tuned sizes below run in a few seconds for quick validation;
  # increase sizes (e.g., 3-SAT n=58, PHP p=8, Factoring bits=12) for ~60s runs.
  benchmarks = [
      (
          "1. Tseitin Parity Expander",
          lambda: gen_tseitin_unsat(n_vertices=128),
          False,
      ),
      (
          "2. Phase-Transition 3-SAT",
          lambda: gen_phase_transition_3sat(n_vars=46),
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
    cls, nv, desc = gen_fn()
    t0 = time.perf_counter()
    sol, stats = solve_unified(cls, nv, use_cuda=HAS_CUDA, max_leaf_vars=20)
    dt = time.perf_counter() - t0

    is_sat = sol is not None
    assert (
        is_sat == expected_sat
    ), f"Mismatch on {title}: got {is_sat}, expected {expected_sat}"
    if is_sat:
      assert verify_solution(
          cls, [], sol
      ), f"Invalid witness returned for {title}!"

    status = "SAT  " if is_sat else "UNSAT"
    print(
        f"{title:28s} | {nv:3d}v / {len(cls):4d}c | {status} | {dt:7.3f}s |"
        f" branches={stats['branches']:5d}, leaves={stats['leaf_calls']:5d}"
    )
