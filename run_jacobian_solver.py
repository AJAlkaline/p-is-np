import argparse
from dataclasses import dataclass, field
import time
from typing import Optional
import numpy as np

try:
  import cupy as cp

  HAS_CUPY = True
except Exception:
  cp = None
  HAS_CUPY = False

from sat_benchmarks import (
    ColumnJacobianBuilder,
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)


# =====================================================================
# 1. Telemetry & Verbose Logging Tracker
# =====================================================================
@dataclass
class SolverTelemetry:
  backend_name: str = "NumPy-SIMD-64"
  verbose: bool = False
  log_interval: int = 250
  t_start: float = field(default_factory=time.perf_counter)

  # Stage timers (seconds)
  t_bcp: float = 0.0
  t_rref_lin: float = 0.0
  t_jac_build: float = 0.0
  t_newton_rref: float = 0.0
  t_leaf: float = 0.0

  # Counters
  prop_calls: int = 0
  rref_lin_calls: int = 0
  forced_units_bcp: int = 0
  forced_units_rref: int = 0
  newton_calls: int = 0
  newton_steps_run: int = 0
  newton_hits: int = 0
  newton_stalls: int = 0
  xor_eqs: int = 0
  xor_forced_root: int = 0
  branches: int = 0
  leaves: int = 0
  leaf_states_eval: int = 0

  def log(self, msg: str):
    if self.verbose:
      elapsed = time.perf_counter() - self.t_start
      print(f"  [{elapsed:7.3f}s] {msg}")

  def summary_table(self, total_time: float) -> str:
    accounted = (
        self.t_bcp
        + self.t_rref_lin
        + self.t_jac_build
        + self.t_newton_rref
        + self.t_leaf
    )
    t_overhead = max(0.0, total_time - accounted)

    def pct(t: float) -> float:
      return (100.0 * t / total_time) if total_time > 0 else 0.0

    lines = [
        f"  --- Step-by-Step Timing Breakdown ({self.backend_name}) ---",
        (
            f"  Bitwise BCP (Int Fast)   : {self.t_bcp:7.3f}s ({pct(self.t_bcp):5.1f}%)"
            f" | calls={self.prop_calls}, forced={self.forced_units_bcp}"
        ),
        (
            f"  GF(2) RREF + XOR-Prop  : {self.t_rref_lin:7.3f}s ({pct(self.t_rref_lin):5.1f}%)"
            f" | calls={self.rref_lin_calls}, forced={self.forced_units_rref},"
            f" xor_eqs={self.xor_eqs}"
        ),
        (
            f"  Vec Jacobian Prefix/Suf  : {self.t_jac_build:7.3f}s ({pct(self.t_jac_build):5.1f}%)"
            f" | probes={self.newton_calls}, steps={self.newton_steps_run},"
            f" stalls={self.newton_stalls}"
        ),
        (
            f"  Vec Newton RREF Solver   : {self.t_newton_rref:7.3f}s ({pct(self.t_newton_rref):5.1f}%)"
            f" | direct_hits={self.newton_hits}"
        ),
        (
            f"  Vec Bit-Parallel Leaf    : {self.t_leaf:7.3f}s ({pct(self.t_leaf):5.1f}%)"
            f" | leaves={self.leaves}, states={self.leaf_states_eval:,}"
        ),
        (
            f"  Shannon Branch Overhead  : {t_overhead:7.3f}s ({pct(t_overhead):5.1f}%)"
            f" | branches={self.branches}"
        ),
    ]
    return "\n".join(lines)


# =====================================================================
# 2. Direct DIMACS .cnf Loader & Vector Packing
# =====================================================================
def load_dimacs_to_columns(
    filepath: str,
) -> tuple[list[int], list[int], int, int]:
  """Loads a standard DIMACS .cnf file directly into column-major bitmasks."""
  with open(filepath, "r", encoding="utf-8") as f:
    text = f.read()

  n_vars = 0
  raw_clauses: list[list[tuple[int, bool]]] = []
  curr: list[tuple[int, bool]] = []

  for raw_line in text.splitlines():
    line = raw_line.strip()
    if not line or line.startswith(("c", "%", "0")):
      continue
    if line.startswith("p cnf"):
      n_vars = int(line.split()[2])
      continue
    for tok in line.split():
      lit = int(tok)
      if lit == 0:
        if curr:
          raw_clauses.append(curr)
          curr = []
      else:
        v = abs(lit) - 1
        n_vars = max(n_vars, v + 1)
        curr.append((v, lit > 0))
  if curr:
    raw_clauses.append(curr)

  builder = ColumnJacobianBuilder(n_vars)
  for c in raw_clauses:
    builder.add_clause(*c)
  return builder.build()


def pack_cols_to_xp(
    pos_col: list[int],
    neg_col: list[int],
    all_clauses_mask: int,
    n_vars: int,
    xp,
):
  """Packs Python integer column masks into 2D xp.uint64 matrices (n_vars, num_c_words)."""
  num_clauses = all_clauses_mask.bit_count()
  num_c_words = max(1, (num_clauses + 63) // 64)

  pos_np = np.zeros((n_vars, num_c_words), dtype=np.uint64)
  neg_np = np.zeros((n_vars, num_c_words), dtype=np.uint64)
  all_np = np.zeros(num_c_words, dtype=np.uint64)

  mask_64 = 0xFFFFFFFFFFFFFFFF
  for w in range(num_c_words):
    shift = w * 64
    all_np[w] = np.uint64((all_clauses_mask >> shift) & mask_64)
    for v in range(n_vars):
      pos_np[v, w] = np.uint64((pos_col[v] >> shift) & mask_64)
      neg_np[v, w] = np.uint64((neg_col[v] >> shift) & mask_64)

  return xp.asarray(pos_np), xp.asarray(neg_np), xp.asarray(all_np)


def eval_sat_mask_cols(
    pos_col: list[int], neg_col: list[int], x: int, n_vars: int
) -> int:
  sat = 0
  for v in range(n_vars):
    sat |= pos_col[v] if ((x >> v) & 1) else neg_col[v]
  return sat


# =====================================================================
# 3. Vectorized GF(2) RREF & Jacobian Newton Probe
# =====================================================================
def gf2_rref_vec(j_mat, y_vec, n_vars: int, xp) -> tuple[int, int]:
  """
  Vectorized GF(2) Gauss-Jordan RREF over xp.uint64 matrices.
  - j_mat: shape (n_vars, num_c_words)
  - y_vec: shape (num_c_words,)
  Returns (dx_int_mask, rank).
  """
  num_v_words = (n_vars + 64) // 64
  rhs_word = n_vars // 64
  rhs_bit = np.uint64(1 << (n_vars % 64))

  # Transfer active mask to host uint64 for bit-scan indexing
  active_c = y_vec | xp.bitwise_or.reduce(j_mat, axis=0)
  active_host = xp.asnumpy(active_c) if xp is not np else active_c

  eq_indices = []
  for w in range(len(active_host)):
    word = int(active_host[w])
    while word:
      lb = word & -word
      eq_indices.append(w * 64 + (lb.bit_length() - 1))
      word &= word - 1

  num_eqs = len(eq_indices)
  if num_eqs == 0:
    return 0, 0

  j_host = xp.asnumpy(j_mat) if xp is not np else j_mat
  y_host = xp.asnumpy(y_vec) if xp is not np else y_vec

  aug_host = np.zeros((num_eqs, num_v_words), dtype=np.uint64)
  for r, c_idx in enumerate(eq_indices):
    cw = c_idx // 64
    cb = np.uint64(1 << (c_idx % 64))
    has_var = (j_host[:, cw] & cb) != 0
    for v in np.flatnonzero(has_var):
      aug_host[r, v // 64] |= np.uint64(1 << (v % 64))
    if y_host[cw] & cb:
      aug_host[r, rhs_word] |= rhs_bit

  aug = xp.asarray(aug_host)
  p_row = 0
  pivots: dict[int, int] = {}

  for v in range(n_vars):
    vw = v // 64
    vb = xp.uint64(1 << (v % 64))

    col_bits = aug[p_row:, vw] & vb
    nz = xp.flatnonzero(col_bits)
    if len(nz) == 0:
      continue

    sel = p_row + int(nz[0])
    if sel != p_row:
      aug[[p_row, sel]] = aug[[sel, p_row]]

    pivots[v] = p_row
    # Broadcasted SIMD XOR elimination across ALL other rows simultaneously
    elim_mask = (aug[:, vw] & vb) != 0
    elim_mask[p_row] = False
    aug[elim_mask] ^= aug[p_row]

    p_row += 1
    if p_row == num_eqs:
      break

  aug_final = xp.asnumpy(aug) if xp is not np else aug
  dx = 0
  for v, r in pivots.items():
    if aug_final[r, rhs_word] & rhs_bit:
      dx |= 1 << v

  return dx, len(pivots)


def gf2_newton_probe_vec(
    pos_mat,
    neg_mat,
    all_c_vec,
    n_vars: int,
    known_mask: int,
    val_mask: int,
    max_steps: int,
    tel: SolverTelemetry,
    xp,
    is_root: bool = False,
    stall_patience: int = 1,
) -> Optional[int]:
  """
  Vectorized prefix/suffix Jacobian build + SIMD RREF Newton probe.

  Stall abort: over GF(2) there is no step-size damping, so when the residual
  stops improving the linearization has hit a non-linear barrier (rank
  deficiency / carry cascades). Per the design notes, abort as soon as the
  residual fails to improve on the best value seen (`stall_patience`
  consecutive non-improving steps).
  """
  tel.newton_calls += 1
  free_mask = ((1 << n_vars) - 1) & ~known_mask
  x = val_mask & known_mask
  best_err: Optional[int] = None
  stalls = 0

  for step in range(max_steps):
    tel.newton_steps_run += 1

    t0 = time.perf_counter()
    x_bits = xp.asarray([(x >> v) & 1 for v in range(n_vars)], dtype=bool)
    active = xp.where(x_bits[:, None], pos_mat, neg_mat)

    prefix = xp.zeros_like(pos_mat)
    suffix = xp.zeros_like(pos_mat)
    if n_vars > 1:
      prefix[1:] = xp.bitwise_or.accumulate(active[:-1], axis=0)
      suffix[:-1] = xp.bitwise_or.accumulate(active[:0:-1], axis=0)[::-1]

    sat_vec = prefix[-1] | active[-1]
    y_vec = all_c_vec ^ sat_vec
    tel.t_jac_build += time.perf_counter() - t0

    if not bool(xp.any(y_vec)):
      return x

    y_host = xp.asnumpy(y_vec) if xp is not np else y_vec
    err_cnt = sum(int(w).bit_count() for w in y_host)

    if best_err is not None and err_cnt >= best_err:
      stalls += 1
      tel.newton_stalls += 1
      if stalls >= stall_patience:
        return None
    else:
      stalls = 0
      best_err = err_cnt

    if is_root:
      tel.log(f"Root Vec-Newton step {step}: unsat_clauses={err_cnt}")

    t0 = time.perf_counter()
    other_sat = prefix | suffix
    j_mat = (other_sat | pos_mat) ^ (other_sat | neg_mat)
    dx, _ = gf2_rref_vec(j_mat, y_vec, n_vars, xp)
    tel.t_newton_rref += time.perf_counter() - t0

    dx &= free_mask
    if dx == 0:
      if free_mask == 0:
        return None
      tmp = free_mask
      for _ in range(step % free_mask.bit_count()):
        tmp &= tmp - 1
      dx = tmp & -tmp

    x ^= dx

  x_bits = xp.asarray([(x >> v) & 1 for v in range(n_vars)], dtype=bool)
  sat_final = xp.bitwise_or.reduce(
      xp.where(x_bits[:, None], pos_mat, neg_mat), axis=0
  )
  return x if bool(xp.array_equal(sat_final, all_c_vec)) else None


# =====================================================================
# 4. Fast Integer Bitwise BCP + GF(2) 2-Clause Linear RREF + XOR-Prop
# =====================================================================
def propagate_cols_bitwise(
    pos_col: list[int],
    neg_col: list[int],
    all_clauses_mask: int,
    n_vars: int,
    known_mask: int,
    val_mask: int,
    tel: SolverTelemetry,
    is_root: bool = False,
    xor_ctx: Optional[tuple[list[tuple[int, int]], list[list[int]]]] = None,
) -> Optional[tuple[int, int, int]]:
  """Fast Python-int BCP + 2-variable GF(2) parity RREF (zero dispatch overhead).

  When `xor_ctx` = (xor_eqs, var_to_eqs) is provided, recovered GF(2) linear
  equations are unit-propagated alongside BCP: an equation with exactly one
  unassigned variable forces it; a fully assigned equation with wrong parity
  is a conflict.
  """
  tel.prop_calls += 1
  xor_scanned = 0

  while True:
    t0 = time.perf_counter()
    sat_mask = 0
    tmp = known_mask
    while tmp:
      lb = tmp & -tmp
      v = lb.bit_length() - 1
      sat_mask |= pos_col[v] if (val_mask & lb) else neg_col[v]
      tmp &= tmp - 1

    unsat_clauses = all_clauses_mask ^ sat_mask
    if unsat_clauses == 0:
      tel.t_bcp += time.perf_counter() - t0
      return sat_mask, known_mask, val_mask

    free_mask = ((1 << n_vars) - 1) & ~known_mask
    cnt0 = 0
    cnt1 = 0
    ovf = 0

    tmp = free_mask
    while tmp:
      lb = tmp & -tmp
      v = lb.bit_length() - 1
      lit_c = (pos_col[v] | neg_col[v]) & unsat_clauses
      c0 = cnt0 & lit_c
      cnt0 ^= lit_c
      c1 = cnt1 & c0
      cnt1 ^= c0
      ovf |= c1
      tmp &= tmp - 1

    empty_clauses = unsat_clauses & ~(cnt0 | cnt1 | ovf)
    if empty_clauses != 0:
      tel.t_bcp += time.perf_counter() - t0
      return None

    unit_clauses = unsat_clauses & cnt0 & ~cnt1 & ~ovf
    new_known = 0
    new_vals = 0

    if unit_clauses != 0:
      tmp = free_mask
      while tmp:
        lb = tmp & -tmp
        v = lb.bit_length() - 1
        forced_pos = pos_col[v] & unit_clauses
        forced_neg = neg_col[v] & unit_clauses
        if forced_pos and forced_neg:
          tel.t_bcp += time.perf_counter() - t0
          return None
        if forced_pos:
          if (new_known & lb) and not (new_vals & lb):
            tel.t_bcp += time.perf_counter() - t0
            return None
          new_known |= lb
          new_vals |= lb
        elif forced_neg:
          if (new_known & lb) and (new_vals & lb):
            tel.t_bcp += time.perf_counter() - t0
            return None
          new_known |= lb
        tmp &= tmp - 1

    tel.t_bcp += time.perf_counter() - t0
    if new_known != 0:
      tel.forced_units_bcp += new_known.bit_count()

    # Extract 2-variable GF(2) equivalences from binary clauses via column intersections
    bin_clauses = unsat_clauses & ~cnt0 & cnt1 & ~ovf
    if new_known == 0 and bin_clauses != 0:
      t_r0 = time.perf_counter()
      tel.rref_lin_calls += 1

      lin_cols = [0] * n_vars
      lin_rhs = 0
      eq_idx = 0
      free_vars = []
      tmp = free_mask
      while tmp:
        lb = tmp & -tmp
        free_vars.append(lb.bit_length() - 1)
        tmp &= tmp - 1

      for idx_i, v1 in enumerate(free_vars):
        p1 = pos_col[v1] & bin_clauses
        n1 = neg_col[v1] & bin_clauses
        if not (p1 | n1):
          continue
        for v2 in free_vars[idx_i + 1 :]:
          p2 = pos_col[v2] & bin_clauses
          n2 = neg_col[v2] & bin_clauses
          if (p1 & n2) and (n1 & p2):
            lin_cols[v1] |= 1 << eq_idx
            lin_cols[v2] |= 1 << eq_idx
            eq_idx += 1
          if (p1 & p2) and (n1 & n2):
            lin_cols[v1] |= 1 << eq_idx
            lin_cols[v2] |= 1 << eq_idx
            lin_rhs |= 1 << eq_idx
            eq_idx += 1

      if eq_idx > 0:
        rows: list[int] = []
        for r in range(eq_idx):
          row = 0
          for v in free_vars:
            if (lin_cols[v] >> r) & 1:
              row |= 1 << v
          if (lin_rhs >> r) & 1:
            row |= 1 << n_vars
          rows.append(row)

        p_row = 0
        for v in free_vars:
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
            tel.t_rref_lin += time.perf_counter() - t_r0
            if is_root:
              tel.log(
                  "Root GF(2) Linear RREF detected 0=1 parity contradiction!"
              )
            return None
          if lhs.bit_count() == 1:
            if new_known & lhs:
              if (1 if (new_vals & lhs) else 0) != rhs:
                tel.t_rref_lin += time.perf_counter() - t_r0
                return None
            new_known |= lhs
            if rhs:
              new_vals |= lhs

        if new_known != 0:
          tel.forced_units_rref += new_known.bit_count()
          if is_root:
            tel.log(
                f"Root GF(2) RREF derived {new_known.bit_count()} forced"
                f" variables from {eq_idx} parity equations"
            )

      tel.t_rref_lin += time.perf_counter() - t_r0

    # XOR-equation unit propagation over the recovered linear subsystem
    if xor_ctx is not None:
      xor_eqs, var_to_eqs = xor_ctx
      dirty = (known_mask | new_known) & ~xor_scanned
      if dirty != 0:
        t_x0 = time.perf_counter()
        stack: list[int] = []
        tmp = dirty
        while tmp:
          lb = tmp & -tmp
          stack.append(lb.bit_length() - 1)
          tmp &= tmp - 1
        xor_scanned |= dirty

        while stack:
          v = stack.pop()
          for ei in var_to_eqs[v]:
            em, rhs = xor_eqs[ei]
            comb_known = known_mask | new_known
            un = em & ~comb_known
            assigned = (val_mask & known_mask & em) | (new_vals & new_known & em)
            if un == 0:
              if (assigned.bit_count() & 1) != rhs:
                # Fully assigned linear equation with wrong parity -> conflict
                tel.t_rref_lin += time.perf_counter() - t_x0
                return None
            elif un & (un - 1) == 0:
              need = rhs ^ (assigned.bit_count() & 1)
              new_known |= un
              if need:
                new_vals |= un
              tel.forced_units_rref += 1
              xor_scanned |= un
              stack.append(un.bit_length() - 1)
        tel.t_rref_lin += time.perf_counter() - t_x0

    if new_known == 0:
      return sat_mask, known_mask, val_mask

    known_mask |= new_known
    val_mask = (val_mask & ~new_known) | (new_vals & new_known)


# =====================================================================
# 4b. XOR-Gadget Recovery (Parity-Coset Clause Groups -> GF(2) Equations)
# =====================================================================
def recover_xor_gadgets(
    pos_col: list[int],
    neg_col: list[int],
    all_clauses_mask: int,
    n_vars: int,
) -> list[tuple[int, int]]:
  """
  Detects groups of clauses over an identical k-variable support whose
  falsifying assignments are exactly the 2^(k-1) patterns of one parity
  class. Such a group is logically equivalent to the single GF(2) equation

      XOR_{v in support} x_v = 1 ^ p

  where p is the common parity of the falsifying patterns. This recovers
  XOR gates (4 clauses over 3 vars), Tseitin vertex gadgets, and unit
  clauses (k=1) from plain CNF without any false positives: the parity
  property is verified explicitly, so every returned equation is sound.
  """
  m = all_clauses_mask.bit_count()
  sup_of = [0] * m
  for v in range(n_vars):
    bv = 1 << v
    tmp = pos_col[v] | neg_col[v]
    while tmp:
      lb = tmp & -tmp
      sup_of[lb.bit_length() - 1] |= bv
      tmp &= tmp - 1

  groups: dict[int, list[int]] = {}
  for c, sup in enumerate(sup_of):
    groups.setdefault(sup, []).append(c)

  eqs: list[tuple[int, int]] = []
  for sup, cs in groups.items():
    k = sup.bit_count()
    if k == 0 or len(cs) != (1 << (k - 1)):
      continue

    patterns: set[int] = set()
    parity: Optional[int] = None
    ok = True
    for c in cs:
      cb = 1 << c
      patt = 0
      i = 0
      t = sup
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        if neg_col[v] & cb:  # negative literal -> falsified when v = 1
          patt |= 1 << i
        i += 1
        t &= t - 1
      pc = bin(patt).count("1") & 1
      if parity is None:
        parity = pc
      elif pc != parity:
        ok = False
        break
      patterns.add(patt)

    # Require 2^(k-1) DISTINCT same-parity patterns (guards against
    # duplicate clauses mimicking a gadget).
    if ok and parity is not None and len(patterns) == (1 << (k - 1)):
      eqs.append((sup, 1 ^ parity))

  return eqs


def gf2_linear_root_solve(
    xor_eqs: list[tuple[int, int]], n_vars: int
) -> Optional[tuple[int, int]]:
  """
  Gauss-Jordan RREF over the recovered GF(2) equations.
  Returns None on a 0=1 contradiction (instance is UNSAT purely by linear
  algebra), else (known_mask, val_mask) of variables forced to constants.
  """
  rhs_pos = n_vars
  rows = [em | (rhs << rhs_pos) for em, rhs in xor_eqs]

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
  known = 0
  vals = 0
  for row in rows:
    lhs = row & var_all
    rhs = (row >> rhs_pos) & 1
    if lhs == 0:
      if rhs:
        return None
    elif lhs.bit_count() == 1:
      known |= lhs
      if rhs:
        vals |= lhs
  return known, vals


# =====================================================================
# 5. Exact Bit-Parallel Leaf Truth-Table Solver
# =====================================================================
def leaf_solve_cols_bitwise(
    pos_col: list[int],
    neg_col: list[int],
    unsat_clauses: int,
    free_mask: int,
    known_mask: int,
    val_mask: int,
    tel: SolverTelemetry,
) -> Optional[int]:
  """Exact bit-parallel truth-table AND/OR/shift solver over remaining free variables."""
  t0 = time.perf_counter()
  tel.leaves += 1

  k = free_mask.bit_count()
  total_states = 1 << k
  tel.leaf_states_eval += total_states
  all_states = (1 << total_states) - 1

  var_tt_masks: dict[int, int] = {}
  tmp = free_mask
  free_idx = 0
  while tmp:
    lb = tmp & -tmp
    v = lb.bit_length() - 1
    stride = 1 << free_idx
    m = ((1 << stride) - 1) << stride
    span = stride << 1
    while span < total_states:
      m |= m << span
      span <<= 1
    var_tt_masks[v] = m
    free_idx += 1
    tmp &= tmp - 1

  surviving = all_states
  tmp_c = unsat_clauses
  while tmp_c:
    cb = tmp_c & -tmp_c
    c_mask = 0
    tmp_v = free_mask
    while tmp_v:
      vb = tmp_v & -tmp_v
      v = vb.bit_length() - 1
      if pos_col[v] & cb:
        c_mask |= var_tt_masks[v]
      elif neg_col[v] & cb:
        c_mask |= all_states & ~var_tt_masks[v]
      tmp_v &= tmp_v - 1
    surviving &= c_mask
    if surviving == 0:
      tel.t_leaf += time.perf_counter() - t0
      return None
    tmp_c &= tmp_c - 1

  u = (surviving & -surviving).bit_length() - 1
  result_x = val_mask & known_mask
  tmp = free_mask
  free_idx = 0
  while tmp:
    lb = tmp & -tmp
    if (u >> free_idx) & 1:
      result_x |= lb
    free_idx += 1
    tmp &= tmp - 1

  tel.t_leaf += time.perf_counter() - t0
  return result_x


# =====================================================================
# 6. Top-Level Consolidated Solver Entry Point (Vectorized Newton Probe)
# =====================================================================
def solve_column_jacobian_sat(
    pos_col: list[int],
    neg_col: list[int],
    all_clauses_mask: int,
    n_vars: int,
    max_leaf_vars: int = 16,
    newton_steps: int = 6,
    verbose: bool = False,
    log_interval: int = 250,
    use_gpu: bool = False,
    use_xor: bool = True,
    newton_max_resid: int = 24,
    stall_patience: int = 1,
) -> tuple[Optional[int], SolverTelemetry]:
  """
  Consolidated SAT solver operating directly on column-major Jacobian bitmasks:
  XOR-gadget recovery -> root GF(2) linear solve -> pure-integer bitwise BCP +
  GF(2) parity RREF + XOR unit propagation -> vectorized (NumPy/CuPy) Jacobian
  Newton probe with stall abort -> exact bit-parallel truth-table leaf solver.

  Probe policy: the Newton probe runs at the root, and at non-root nodes only
  when the residual unsat-clause count is <= `newton_max_resid`
  (0 = root only, -1 = every node), aborting after `stall_patience`
  consecutive non-improving steps.
  """
  xp = np
  if use_gpu:
    if not HAS_CUPY:
      raise RuntimeError("use_gpu=True requested but CuPy is not installed.")
    xp = cp

  tel = SolverTelemetry(
      backend_name=("CuPy-CUDA-64" if xp is cp else "NumPy-SIMD-64"),
      verbose=verbose,
      log_interval=log_interval,
  )

  # --- XOR-gadget recovery + root GF(2) linear solve -------------------
  xor_ctx = None
  known0, val0 = 0, 0
  if use_xor:
    t_xr0 = time.perf_counter()
    xor_eqs = recover_xor_gadgets(pos_col, neg_col, all_clauses_mask, n_vars)
    tel.xor_eqs = len(xor_eqs)
    tel.log(
        f"XOR recovery: {len(xor_eqs)} GF(2) equations"
        f" in {time.perf_counter() - t_xr0:.3f}s"
    )
    if xor_eqs:
      var_to_eqs: list[list[int]] = [[] for _ in range(n_vars)]
      for ei, (em, _rhs) in enumerate(xor_eqs):
        tmp = em
        while tmp:
          lb = tmp & -tmp
          var_to_eqs[lb.bit_length() - 1].append(ei)
          tmp &= tmp - 1
      xor_ctx = (xor_eqs, var_to_eqs)

      t_lr0 = time.perf_counter()
      lin = gf2_linear_root_solve(xor_eqs, n_vars)
      tel.t_rref_lin += time.perf_counter() - t_lr0
      if lin is None:
        tel.log(
            "Root GF(2) linear solve found 0=1 contradiction -> UNSAT"
            " (pure linear algebra, zero search)."
        )
        return None, tel
      known0, val0 = lin
      tel.xor_forced_root = known0.bit_count()
      if known0:
        tel.log(
            f"Root GF(2) linear solve forced {known0.bit_count()} variables."
        )

  pos_xp = neg_xp = all_xp = None
  if newton_steps > 0:
    pos_xp, neg_xp, all_xp = pack_cols_to_xp(
        pos_col, neg_col, all_clauses_mask, n_vars, xp
    )

  tel.log(
      f"Starting solve: {n_vars} vars, {all_clauses_mask.bit_count()} clauses"
      f" (backend={tel.backend_name}, leaf_width=2^{max_leaf_vars},"
      f" newton_steps={newton_steps}, max_resid={newton_max_resid},"
      f" xor_eqs={tel.xor_eqs})"
  )

  def _search(known_m: int, val_m: int, depth: int = 0) -> Optional[int]:
    is_root = depth == 0
    prop = propagate_cols_bitwise(
        pos_col,
        neg_col,
        all_clauses_mask,
        n_vars,
        known_m,
        val_m,
        tel,
        is_root=is_root,
        xor_ctx=xor_ctx,
    )
    if prop is None:
      if is_root:
        tel.log("Root propagation proved UNSAT immediately.")
      return None

    sat_mask, known_m, val_m = prop
    unsat_clauses = all_clauses_mask ^ sat_mask
    free_m = ((1 << n_vars) - 1) & ~known_m

    if is_root:
      tel.log(
          f"Post-root propagation: {known_m.bit_count()}/{n_vars} vars fixed,"
          f" {free_m.bit_count()} free, {unsat_clauses.bit_count()} unsat"
          " clauses"
      )

    if unsat_clauses == 0:
      return val_m & known_m

    if newton_steps > 0:
      resid = unsat_clauses.bit_count()
      if is_root or newton_max_resid < 0 or resid <= newton_max_resid:
        wit = gf2_newton_probe_vec(
            pos_xp,
            neg_xp,
            all_xp,
            n_vars,
            known_m,
            val_m,
            max_steps=newton_steps,
            tel=tel,
            xp=xp,
            is_root=is_root,
            stall_patience=stall_patience,
        )
        if wit is not None:
          tel.newton_hits += 1
          tel.log(f"Newton probe found exact SAT witness at depth={depth}!")
          return wit

    if free_m.bit_count() <= max_leaf_vars:
      return leaf_solve_cols_bitwise(
          pos_col, neg_col, unsat_clauses, free_m, known_m, val_m, tel
      )

    # Pick free variable touching the most unsatisfied clauses
    best_bit = free_m & -free_m
    best_score = -1
    tmp = free_m
    while tmp:
      lb = tmp & -tmp
      v = lb.bit_length() - 1
      score = ((pos_col[v] | neg_col[v]) & unsat_clauses).bit_count()
      if score > best_score:
        best_score = score
        best_bit = lb
      tmp &= tmp - 1

    tel.branches += 1
    if tel.verbose and (tel.branches % tel.log_interval == 0):
      tel.log(
          f"Heartbeat: branches={tel.branches}, leaves={tel.leaves},"
          f" depth={depth}, free_vars={free_m.bit_count()},"
          f" unsat={unsat_clauses.bit_count()}"
      )

    res = _search(known_m | best_bit, val_m | best_bit, depth + 1)
    if res is not None:
      return res
    return _search(known_m | best_bit, val_m & ~best_bit, depth + 1)

  sol_int = _search(known0, val0, depth=0)
  return sol_int, tel


# =====================================================================
# 7. CLI Entry Point & Benchmark Harness
# =====================================================================
if __name__ == "__main__":
  parser = argparse.ArgumentParser(
      description="Consolidated Column-Major GF(2) Jacobian SAT Solver"
      " (Vectorized NumPy/CuPy Newton Probe + XOR-Gadget Recovery)"
  )
  parser.add_argument(
      "cnf_file", nargs="?", help="Optional path to a DIMACS .cnf file"
  )
  parser.add_argument(
      "-v",
      "--verbose",
      action="store_true",
      help="Enable verbose step-by-step progress logging",
  )
  parser.add_argument(
      "--log-interval",
      type=int,
      default=250,
      help="Branches between progress heartbeats when --verbose is set",
  )
  parser.add_argument(
      "--leaf-vars",
      type=int,
      default=16,
      help="Max free variables for bit-parallel leaf evaluation (default: 16)",
  )
  parser.add_argument(
      "--newton-steps",
      type=int,
      default=6,
      help="GF(2) Jacobian Newton iterations per search node (default: 6)",
  )
  parser.add_argument(
      "--newton-max-resid",
      type=int,
      default=24,
      help="Probe non-root nodes only when unsat clauses <= this"
      " (0 = root only, -1 = every node; default: 24)",
  )
  parser.add_argument(
      "--stall-patience",
      type=int,
      default=1,
      help="Abort a Newton probe after this many non-improving steps"
      " (default: 1)",
  )
  parser.add_argument(
      "--no-xor",
      action="store_true",
      help="Disable XOR-gadget recovery and XOR unit propagation",
  )
  parser.add_argument(
      "--gpu",
      action="store_true",
      help="Run the vectorized Newton probe on a CUDA GPU via CuPy",
  )
  parser.add_argument(
      "--minute-scale",
      action="store_true",
      help="Run heavier ~30-90s benchmark instances",
  )
  args = parser.parse_args()

  if args.cnf_file:
    t_load0 = time.perf_counter()
    pos_c, neg_c, all_c, nv = load_dimacs_to_columns(args.cnf_file)
    t_load = time.perf_counter() - t_load0
    print(
        f"Loaded '{args.cnf_file}' into column masks in {t_load:.3f}s:"
        f" {nv} vars, {all_c.bit_count()} clauses"
    )

    t0 = time.perf_counter()
    sol_int, tel = solve_column_jacobian_sat(
        pos_c,
        neg_c,
        all_c,
        nv,
        max_leaf_vars=args.leaf_vars,
        newton_steps=args.newton_steps,
        verbose=args.verbose,
        log_interval=args.log_interval,
        use_gpu=args.gpu,
        use_xor=not args.no_xor,
        newton_max_resid=args.newton_max_resid,
        stall_patience=args.stall_patience,
    )
    dt = time.perf_counter() - t0

    if sol_int is not None:
      assert eval_sat_mask_cols(pos_c, neg_c, sol_int, nv) == all_c
      print(f"RESULT: SAT in {dt:.3f}s | witness={sol_int:#x}")
    else:
      print(f"RESULT: UNSAT in {dt:.3f}s")
    print(tel.summary_table(dt))
  else:
    if args.minute_scale:
      benchmarks = [
          (
              "1. Tseitin Parity Expander",
              lambda: gen_tseitin_unsat(n_vertices=32),
              False,
          ),
          (
              "2. Phase-Transition 3-SAT",
              lambda: gen_phase_transition_3sat(n_vars=54),
              True,
          ),
          (
              "3. Pigeonhole Principle",
              lambda: gen_pigeonhole_unsat(pigeons=8),
              False,
          ),
          (
              "4. Semiprime Factoring",
              lambda: gen_factoring_circuit_sat(p=3989, q=4001, bits=12),
              True,
          ),
      ]
    else:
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
      print("============================================================")
      print(f"Benchmark: {title}")
      t_gen0 = time.perf_counter()
      pos_c, neg_c, all_c, nv, desc = gen_fn()
      t_gen = time.perf_counter() - t_gen0
      print(
          f"Generated {nv} vars, {all_c.bit_count()} clauses in {t_gen:.3f}s"
          f" ({desc})"
      )

      t0 = time.perf_counter()
      sol_int, tel = solve_column_jacobian_sat(
          pos_c,
          neg_c,
          all_c,
          nv,
          max_leaf_vars=args.leaf_vars,
          newton_steps=args.newton_steps,
          verbose=args.verbose,
          log_interval=args.log_interval,
          use_gpu=args.gpu,
          use_xor=not args.no_xor,
          newton_max_resid=args.newton_max_resid,
          stall_patience=args.stall_patience,
      )
      dt = time.perf_counter() - t0

      is_sat = sol_int is not None
      assert is_sat == expected_sat, f"Mismatch on {title}"
      if is_sat:
        assert (
            eval_sat_mask_cols(pos_c, neg_c, sol_int, nv) == all_c
        ), f"Invalid witness on {title}"

      status = "SAT" if is_sat else "UNSAT"
      print(f"Outcome: {status} | Total Solve Time: {dt:.3f}s")
      print(tel.summary_table(dt))
      print()
