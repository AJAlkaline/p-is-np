import argparse
from dataclasses import dataclass, field
import time
from typing import Optional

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
        "  --- Step-by-Step Timing & Search Breakdown ---",
        (
            f"  Bitwise BCP (Unit/Empty) : {self.t_bcp:7.3f}s ({pct(self.t_bcp):5.1f}%)"
            f" | calls={self.prop_calls}, forced={self.forced_units_bcp}"
        ),
        (
            f"  GF(2) Linear RREF (2-CNF): {self.t_rref_lin:7.3f}s ({pct(self.t_rref_lin):5.1f}%)"
            f" | calls={self.rref_lin_calls}, forced={self.forced_units_rref}"
        ),
        (
            f"  Jacobian Prefix/Suffix   : {self.t_jac_build:7.3f}s ({pct(self.t_jac_build):5.1f}%)"
            f" | probes={self.newton_calls}, steps={self.newton_steps_run}"
        ),
        (
            f"  Newton RREF Solver       : {self.t_newton_rref:7.3f}s ({pct(self.t_newton_rref):5.1f}%)"
            f" | direct_hits={self.newton_hits}"
        ),
        (
            f"  Bit-Parallel Leaf Eval   : {self.t_leaf:7.3f}s ({pct(self.t_leaf):5.1f}%)"
            f" | leaves={self.leaves}, states={self.leaf_states_eval:,}"
        ),
        (
            f"  Shannon Branch Overhead  : {t_overhead:7.3f}s ({pct(t_overhead):5.1f}%)"
            f" | branches={self.branches}"
        ),
    ]
    return "\n".join(lines)


# =====================================================================
# 2. Direct DIMACS .cnf Loader -> Column-Major Jacobian Bitmasks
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


# =====================================================================
# 3. Core Pure-Integer Bitwise Column Operations
# =====================================================================
def eval_sat_mask_cols(
    pos_col: list[int], neg_col: list[int], x: int, n_vars: int
) -> int:
  """Evaluates all m clauses simultaneously via column ORs."""
  sat = 0
  for v in range(n_vars):
    sat |= pos_col[v] if ((x >> v) & 1) else neg_col[v]
  return sat


def build_jacobian_cols_fast(
    pos_col: list[int],
    neg_col: list[int],
    x: int,
    n_vars: int,
    free_mask: int,
) -> tuple[int, list[int]]:
  """
  Computes the m-bit SAT mask AND all GF(2) Jacobian columns in O(n)
  using prefix/suffix OR trees.
  """
  active = [
      pos_col[v] if ((x >> v) & 1) else neg_col[v] for v in range(n_vars)
  ]

  prefix = [0] * (n_vars + 1)
  suffix = [0] * (n_vars + 1)
  for v in range(n_vars):
    prefix[v + 1] = prefix[v] | active[v]
  for v in range(n_vars - 1, -1, -1):
    suffix[v] = suffix[v + 1] | active[v]

  sat_x = prefix[n_vars]
  j_cols = [0] * n_vars

  tmp = free_mask
  while tmp:
    lb = tmp & -tmp
    v = lb.bit_length() - 1
    other_sat = prefix[v] | suffix[v + 1]
    j_cols[v] = (other_sat | pos_col[v]) ^ (other_sat | neg_col[v])
    tmp &= tmp - 1

  return sat_x, j_cols


def gf2_rref_solve_cols(
    j_cols: list[int], y_res: int, n_vars: int
) -> tuple[int, int]:
  """
  Solves J * dx = y_res (mod 2) strictly on Python integers where j_cols[v]
  is the m-bit column for variable v and y_res is the m-bit UNSAT residual.
  """
  rows: list[int] = []
  active_rows = y_res
  for v in range(n_vars):
    active_rows |= j_cols[v]

  tmp_r = active_rows
  while tmp_r:
    rb = tmp_r & -tmp_r
    r_idx = rb.bit_length() - 1
    row = 0
    for v in range(n_vars):
      if (j_cols[v] >> r_idx) & 1:
        row |= 1 << v
    if (y_res >> r_idx) & 1:
      row |= 1 << n_vars
    rows.append(row)
    tmp_r &= tmp_r - 1

  num_rows = len(rows)
  p_row = 0
  pivots: dict[int, int] = {}

  for v in range(n_vars):
    bv = 1 << v
    sel = next((r for r in range(p_row, num_rows) if rows[r] & bv), -1)
    if sel == -1:
      continue
    rows[p_row], rows[sel] = rows[sel], rows[p_row]
    pivots[v] = p_row
    piv = rows[p_row]
    for r in range(num_rows):
      if r != p_row and (rows[r] & bv):
        rows[r] ^= piv
    p_row += 1
    if p_row == num_rows:
      break

  dx = 0
  rhs_bit = 1 << n_vars
  for v, r in pivots.items():
    if rows[r] & rhs_bit:
      dx |= 1 << v

  return dx, len(pivots)


def gf2_newton_probe_cols(
    pos_col: list[int],
    neg_col: list[int],
    all_clauses_mask: int,
    n_vars: int,
    known_mask: int,
    val_mask: int,
    max_steps: int,
    tel: SolverTelemetry,
    is_root: bool = False,
) -> Optional[int]:
  """GF(2) Jacobian Newton solver with step-level timing and residual logging."""
  tel.newton_calls += 1
  free_mask = ((1 << n_vars) - 1) & ~known_mask
  x = val_mask & known_mask

  for step in range(max_steps):
    tel.newton_steps_run += 1

    t0 = time.perf_counter()
    sat_x, j_cols = build_jacobian_cols_fast(
        pos_col, neg_col, x, n_vars, free_mask
    )
    tel.t_jac_build += time.perf_counter() - t0

    y_res = all_clauses_mask ^ sat_x
    err_count = y_res.bit_count()
    if is_root:
      tel.log(f"Root Newton step {step}: unsat_clauses={err_count}")

    if y_res == 0:
      return x

    t0 = time.perf_counter()
    dx, rank = gf2_rref_solve_cols(j_cols, y_res, n_vars)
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

  if eval_sat_mask_cols(pos_col, neg_col, x, n_vars) == all_clauses_mask:
    return x
  return None


# =====================================================================
# 4. Bitwise BCP + GF(2) 2-Clause Linear RREF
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
) -> Optional[tuple[int, int, int]]:
  """Pure bitwise BCP + 2-variable GF(2) parity RREF with timing instrumentation."""
  tel.prop_calls += 1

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

    # 3-bit-plane ripple counter across all clauses simultaneously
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

    if new_known == 0:
      return sat_mask, known_mask, val_mask

    known_mask |= new_known
    val_mask = (val_mask & ~new_known) | (new_vals & new_known)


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
# 6. Top-Level Consolidated Solver Entry Point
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
) -> tuple[Optional[int], SolverTelemetry]:
  """
  Consolidated pure-integer bitwise SAT solver operating directly on
  column-major Jacobian bitmasks with full telemetry and verbose logging.
  """
  tel = SolverTelemetry(verbose=verbose, log_interval=log_interval)
  tel.log(
      f"Starting solve: {n_vars} vars, {all_clauses_mask.bit_count()} clauses"
      f" (leaf_width=2^{max_leaf_vars}, newton_steps={newton_steps})"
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
      wit = gf2_newton_probe_cols(
          pos_col,
          neg_col,
          all_clauses_mask,
          n_vars,
          known_m,
          val_m,
          max_steps=newton_steps,
          tel=tel,
          is_root=is_root,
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

  sol_int = _search(0, 0, depth=0)
  return sol_int, tel


# =====================================================================
# 7. CLI Entry Point & Benchmark Harness
# =====================================================================
if __name__ == "__main__":
  parser = argparse.ArgumentParser(
      description="Consolidated Column-Major GF(2) Jacobian SAT Solver"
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
