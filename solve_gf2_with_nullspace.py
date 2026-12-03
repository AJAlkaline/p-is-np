def solve_gf2_with_nullspace(
    Jstack: list[list[int]], dy: list[int], strict: bool = False
) -> tuple[list[int], list[list[int]], int]:
  """
    Solves dx * Jstack = dy (mod 2) for stacked outputs.
    - strict=True raises ValueError if dy is inconsistent; strict=False returns best-effort projection.
    Returns (particular_dx, nullspace_basis, rank).
    """
  num_in = len(Jstack)  # 256
  num_out = len(dy)  # 256 * len(sigs)

  if any(len(row) != num_out for row in Jstack):
    raise ValueError(
        "All rows in Jstack must match len(dy) = 256 * len(sigs)."
    )

  # 1. Transpose and pack equations into integers
  aug_rows = []
  for out_idx in range(num_out):
    row_mask = 0
    for in_idx in range(num_in):
      if Jstack[in_idx][out_idx]:
        row_mask |= 1 << in_idx
    if dy[out_idx]:
      row_mask |= 1 << num_in
    aug_rows.append(row_mask)

  # 2. Gauss-Jordan Elimination to RREF
  pivot_row = 0
  pivots = {}  # col_idx -> row_idx

  for col in range(num_in):
    sel = next(
        (r for r in range(pivot_row, num_out) if (aug_rows[r] >> col) & 1), None
    )
    if sel is None:
      continue

    aug_rows[pivot_row], aug_rows[sel] = aug_rows[sel], aug_rows[pivot_row]
    pivots[col] = pivot_row

    for r in range(num_out):
      if r != pivot_row and ((aug_rows[r] >> col) & 1):
        aug_rows[r] ^= aug_rows[pivot_row]

    pivot_row += 1
    if pivot_row == num_out:
      break

  # 3. Optional strict consistency check
  if strict:
    for r in range(pivot_row, num_out):
      if (aug_rows[r] >> num_in) & 1:
        raise ValueError("Inconsistent system over GF(2).")

  # 4. Particular solution (all free variables = 0)
  dx_particular = [0] * num_in
  for col, r in pivots.items():
    dx_particular[col] = (aug_rows[r] >> num_in) & 1

  # 5. Extract Nullspace Basis (one vector per free variable)
  free_cols = [c for c in range(num_in) if c not in pivots]
  nullspace_basis = []

  for f_col in free_cols:
    vec = [0] * num_in
    vec[f_col] = 1
    # For each pivot variable, set its bit if the pivot row has a 1 in f_col
    for p_col, r in pivots.items():
      if (aug_rows[r] >> f_col) & 1:
        vec[p_col] = 1
    nullspace_basis.append(vec)

  return dx_particular, nullspace_basis, len(pivots)

def build_coupled_stacked_jacobian(
    sigs: list, d: int, b2_entry_state, b2_window_out_full, alpha, beta, N: int
) -> tuple[list[list[int]], list[int]]:
  """
    Builds a 256 x (256 * len(sigs)) GF(2) Jacobian where flipping bit j of d
    updates both d32 and the derived nonce words V2w.
    """
  d32 = d.to_bytes(32, "big")
  Jstack = [[] for _ in range(256)]
  stacked_base_bits = []

  for r, s, z in sigs:
    z32 = z.to_bytes(32, "big")
    a_val = alpha(z, s)
    b_val = beta(r, s)

    # Baseline evaluation at current d
    ki = int(a_val + b_val * d) % N
    ki_bytes = ki.to_bytes(32, "big")
    V2w = [int.from_bytes(ki_bytes[4 * w : 4 * w + 4], "big") for w in range(8)]

    st8 = b2_entry_state(d32, z32)
    base_out = b2_window_out_full(st8, V2w, d32)
    base_bits = [(w >> b) & 1 for w in base_out for b in range(32)]
    stacked_base_bits.extend(base_bits)

    # Perturb each bit j of d (MSB-first index 0..255)
    for j in range(256):
      d_pert_int = d ^ (1 << (255 - j))
      d_pert = d_pert_int.to_bytes(32, "big")

      # Recompute ki and V2w for the perturbed d
      ki_pert = int(a_val + b_val * d_pert_int) % N
      ki_pert_bytes = ki_pert.to_bytes(32, "big")
      V2w_pert = [
          int.from_bytes(ki_pert_bytes[4 * w : 4 * w + 4], "big")
          for w in range(8)
      ]

      st8_pert = b2_entry_state(d_pert, z32)
      out_pert = b2_window_out_full(st8_pert, V2w_pert, d_pert)
      bits = [(w >> b) & 1 for w in out_pert for b in range(32)]

      Jstack[j].extend(x ^ y for x, y in zip(bits, base_bits))

  return Jstack, stacked_base_bits

from itertools import combinations


def bits_to_int(bits: list[int]) -> int:
  val = 0
  for b in bits:
    val = (val << 1) | b
  return val


def eval_stacked_output(
    sigs: list, d_cand: int, b2_entry_state, b2_window_out_full, alpha, beta, N: int
) -> list[int]:
  """Evaluates the true non-linear stacked output bits for a candidate d."""
  d32 = d_cand.to_bytes(32, "big")
  out_bits = []
  for r, s, z in sigs:
    z32 = z.to_bytes(32, "big")
    ki = int(alpha(z, s) + beta(r, s) * d_cand) % N
    ki_bytes = ki.to_bytes(32, "big")
    V2w = [int.from_bytes(ki_bytes[4 * w : 4 * w + 4], "big") for w in range(8)]
    st8 = b2_entry_state(d32, z32)
    out = b2_window_out_full(st8, V2w, d32)
    out_bits.extend((w >> b) & 1 for w in out for b in range(32))
  return out_bits


def search_nullspace_step(
    d_curr: int,
    dx_particular: list[int],
    nullspace_basis: list[list[int]],
    target_bits: list[int],
    eval_fn,
    max_comb_weight: int = 2,
) -> tuple[int, int]:
  """
    Tests dx_particular XORed with up to `max_comb_weight` nullspace basis vectors.
    Returns (best_d_next, best_hamming_error).
    """
  base_dx_int = bits_to_int(dx_particular)
  null_ints = [bits_to_int(v) for v in nullspace_basis]

  # Start by scoring the pure particular solution (weight 0 nullspace combination)
  best_d = d_curr ^ base_dx_int
  best_err = sum(x ^ y for x, y in zip(eval_fn(best_d), target_bits))

  if best_err == 0 or not null_ints:
    return best_d, best_err

  # Search combinations of 1..max_comb_weight nullspace vectors
  for w in range(1, min(max_comb_weight, len(null_ints)) + 1):
    for combo in combinations(null_ints, w):
      dx_cand_int = base_dx_int
      for v_int in combo:
        dx_cand_int ^= v_int

      d_cand = d_curr ^ dx_cand_int
      err = sum(x ^ y for x, y in zip(eval_fn(d_cand), target_bits))

      if err < best_err:
        best_err = err
        best_d = d_cand
        if best_err == 0:
          return best_d, 0

  return best_d, best_err

def make_constant_target(
    target_words_per_sig: list[int], num_sigs: int
) -> list[int]:
  single_sig_bits = [
      (w >> b) & 1 for w in target_words_per_sig for b in range(32)
  ]
  return single_sig_bits * num_sigs

def eval_residual_dy(
    sigs: list,
    d_curr: int,
    b2_entry_state,
    b2_window_out_full,
    expected_fn,
    alpha,
    beta,
    N: int,
) -> list[int]:
  d32 = d_curr.to_bytes(32, "big")
  dy = []
  for r, s, z in sigs:
    z32 = z.to_bytes(32, "big")
    ki = int(alpha(z, s) + beta(r, s) * d_curr) % N
    ki_bytes = ki.to_bytes(32, "big")
    V2w = [int.from_bytes(ki_bytes[4 * w : 4 * w + 4], "big") for w in range(8)]

    st8 = b2_entry_state(d32, z32)
    out_actual = b2_window_out_full(st8, V2w, d32)
    out_target = expected_fn(d32, z32)

    # XOR word-by-word first, then unpack bits (8x faster than unpacking both)
    diff_words = [a ^ b for a, b in zip(out_actual, out_target)]
    dy.extend((w >> b) & 1 for w in diff_words for b in range(32))
  return dy

from concurrent.futures import ProcessPoolExecutor
import os

# Module-level worker state for zero-copy fork/spawn efficiency
_WORKER_CTX = {}


def _init_worker(
    sigs, d, base_outs, b2_entry_state, b2_window_out_full, alpha, beta, N
):
  _WORKER_CTX["sigs"] = sigs
  _WORKER_CTX["d"] = d
  _WORKER_CTX["base_outs"] = base_outs
  _WORKER_CTX["b2_entry_state"] = b2_entry_state
  _WORKER_CTX["b2_window_out_full"] = b2_window_out_full
  _WORKER_CTX["alpha"] = alpha
  _WORKER_CTX["beta"] = beta
  _WORKER_CTX["N"] = N


def _compute_jacobian_row(j: int) -> list[int]:
  """Computes row j of Jstack across all signatures."""
  ctx = _WORKER_CTX
  d_pert_int = ctx["d"] ^ (1 << (255 - j))
  d_pert = d_pert_int.to_bytes(32, "big")

  b2_entry = ctx["b2_entry_state"]
  b2_win = ctx["b2_window_out_full"]
  alpha = ctx["alpha"]
  beta = ctx["beta"]
  N = ctx["N"]

  row = []
  for (r, s, z), base_out in zip(ctx["sigs"], ctx["base_outs"]):
    z32 = z.to_bytes(32, "big")
    ki_pert = int(alpha(z, s) + beta(r, s) * d_pert_int) % N
    ki_pert_bytes = ki_pert.to_bytes(32, "big")
    V2w_pert = [
        int.from_bytes(ki_pert_bytes[4 * w : 4 * w + 4], "big")
        for w in range(8)
    ]

    st8_pert = b2_entry(d_pert, z32)
    out_pert = b2_win(st8_pert, V2w_pert, d_pert)

    # XOR 32-bit integers before unpacking into bits
    diff_words = [a ^ b for a, b in zip(out_pert, base_out)]
    row.extend((w >> b) & 1 for w in diff_words for b in range(32))

  return row


def build_jacobian_parallel(
    sigs: list,
    d: int,
    b2_entry_state,
    b2_window_out_full,
    alpha,
    beta,
    N: int,
    workers: int | None = None,
) -> tuple[list[list[int]], list[int]]:
  """Builds the 256 x (256 * len(sigs)) Jacobian across multiple CPU cores."""
  d32 = d.to_bytes(32, "big")
  base_outs = []
  stacked_base_bits = []

  for r, s, z in sigs:
    z32 = z.to_bytes(32, "big")
    ki = int(alpha(z, s) + beta(r, s) * d) % N
    ki_bytes = ki.to_bytes(32, "big")
    V2w = [int.from_bytes(ki_bytes[4 * w : 4 * w + 4], "big") for w in range(8)]

    st8 = b2_entry_state(d32, z32)
    base_out = b2_window_out_full(st8, V2w, d32)
    base_outs.append(base_out)
    stacked_base_bits.extend((w >> b) & 1 for w in base_out for b in range(32))

  num_workers = workers or os.cpu_count() or 4
  with ProcessPoolExecutor(
      max_workers=num_workers,
      initializer=_init_worker,
      initargs=(
          sigs,
          d,
          base_outs,
          b2_entry_state,
          b2_window_out_full,
          alpha,
          beta,
          N,
      ),
  ) as executor:
    # chunksize=8 reduces IPC scheduling overhead across 256 tasks
    Jstack = list(executor.map(_compute_jacobian_row, range(256), chunksize=8))

  return Jstack, stacked_base_bits

# Represent an ANF polynomial as a list/set of integer monomial bitmasks:
# Example: f(x0, x1, x2) = (x0 & x1 & x2) ^ (x0 & x2) ^ x1 ^ 1
# Monomials: 0b111 (7), 0b101 (5), 0b010 (2), 0b000 (0)
f_poly = [0b111, 0b101, 0b010, 0b000]


def anf_derivative(poly: list[int], var_idx: int) -> list[int]:
  """Computes exact symbolic partial derivative df / dx_{var_idx} over GF(2)."""
  bit = 1 << var_idx
  # Keep monomials containing var_idx and remove var_idx from the product
  deriv = [m ^ bit for m in poly if (m & bit)]
  # Cancel duplicate monomials (since m ^ m = 0 in GF(2))
  unique_terms = set()
  for m in deriv:
    if m in unique_terms:
      unique_terms.remove(m)
    else:
      unique_terms.add(m)
  return list(unique_terms)


def eval_anf(poly: list[int], x: int) -> int:
  """Evaluates an ANF polynomial at assignment bitmask x."""
  acc = 0
  for m in poly:
    if (x & m) == m:  # True iff every variable in monomial m is 1 in x
      acc ^= 1
  return acc


def build_anf_jacobian_system(polys: list[list[int]], n_vars: int):
  """
    Precomputes the symbolic Jacobian matrix J[eq_idx][var_idx] once,
    returning a fast evaluator function J(x) -> list[int] (row bitmasks).
    """
  # Precompute symbolic partial derivatives once before solving
  sym_J = [
      [anf_derivative(poly, j) for j in range(n_vars)] for poly in polys
  ]

  def eval_jacobian_rows(x: int) -> list[int]:
    rows = []
    for eq_derivs in sym_J:
      row_mask = 0
      for j, d_poly in enumerate(eq_derivs):
        if eval_anf(d_poly, x):
          row_mask |= 1 << j
      rows.append(row_mask)
    return rows

  return eval_jacobian_rows
