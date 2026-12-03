"""bench_one.py — run a single (solver, benchmark) pair, print one CSV line."""
import inspect
import sys
import time

from sat_benchmarks import (
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)

USAGE = """bench_one.py — run a single (solver, benchmark) pair and print a CSV result line.

Usage: python bench_one.py <solver> <bench> [options]

Solvers:
  old    run_solver_jacobianclauses.py  (pure-int column solver)
  v1     run_jacobian_solver_v1.py      (reconstructed vectorized baseline)
  new    run_jacobian_solver.py         (optimized, instrumented)
  mini   jacsat.py                      (minimalist pure-Python solver)

Benchmarks:
  1      Tseitin parity expander, UNSAT      (48 vars)
  2      Phase-transition planted 3-SAT, SAT (42 vars; 'minute' -> 54)
  3      Pigeonhole principle, UNSAT         (7 pigeons; 'minute' -> 8)
  4      Semiprime factoring circuit, SAT    (9-bit; 'minute' -> 12-bit)

Options:
  minute       use the heavier instance variant
  v            verbose: print the solver's telemetry breakdown to stderr
  nsteps=N     Newton probe steps per node (default 6; 0 disables the probe)
  key=value    extra solver kwargs, e.g. newton_max_resid=0 use_xor=0
               (only forwarded to solvers that accept them)

Output columns:
  solver,bench,vars,clauses,result,seconds,newton_hits,branches,leaves

Examples:
  python bench_one.py mini 1
  python bench_one.py new 4 v
  python bench_one.py old 2 nsteps=0
"""


def get_bench(idx: int, minute: bool):
  if idx == 1:
    return "tseitin", gen_tseitin_unsat(n_vertices=32), False
  if idx == 2:
    n = 54 if minute else 42
    return f"phase3sat_{n}", gen_phase_transition_3sat(n_vars=n), True
  if idx == 3:
    p = 8 if minute else 7
    return f"php_{p}", gen_pigeonhole_unsat(pigeons=p), False
  if idx == 4:
    if minute:
      return "factor_12b", gen_factoring_circuit_sat(p=3989, q=4001, bits=12), True
    return "factor_9b", gen_factoring_circuit_sat(p=251, q=257, bits=9), True
  raise ValueError(idx)


def main() -> None:
  if len(sys.argv) < 3 or sys.argv[1] in ("-h", "--help"):
    print(USAGE)
    sys.exit(0 if len(sys.argv) >= 3 or sys.argv[1:] else 1)

  solver = sys.argv[1]
  idx = int(sys.argv[2])
  extra = sys.argv[3:]
  minute = "minute" in extra
  verbose = "v" in extra
  nsteps = 6
  kwargs: dict = {}
  for a in extra:
    if a.startswith("nsteps="):
      nsteps = int(a.split("=")[1])
    elif "=" in a:
      kk, vv = a.split("=", 1)
      kwargs[kk] = int(vv)

  name, (pos_c, neg_c, all_c, nv, desc), expected_sat = get_bench(idx, minute)

  if solver == "old":
    import run_solver_jacobianclauses as S
  elif solver == "v1":
    import run_jacobian_solver_v1 as S
  elif solver == "new":
    import run_jacobian_solver as S
  elif solver == "mini":
    import jacsat as S
  else:
    raise ValueError(solver)

  if solver == "mini":
    t0 = time.perf_counter()
    sol = S.solve(pos_c, neg_c, all_c, nv, newton_steps=nsteps)
    dt = time.perf_counter() - t0
    tel = None
  else:
    # Only pass kwargs the solver actually accepts
    sig = inspect.signature(S.solve_column_jacobian_sat)
    call_kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}

    t0 = time.perf_counter()
    sol, tel = S.solve_column_jacobian_sat(
        pos_c, neg_c, all_c, nv,
        max_leaf_vars=16, newton_steps=nsteps, verbose=verbose, **call_kwargs
    )
    dt = time.perf_counter() - t0

  if verbose and tel is not None:
    print(tel.summary_table(dt), file=sys.stderr)

  satf = getattr(S, "eval_sat_mask_cols", None) or S.sat_mask
  is_sat = sol is not None
  assert is_sat == expected_sat, f"WRONG RESULT on {name}: got {is_sat}"
  if is_sat:
    assert satf(pos_c, neg_c, sol, nv) == all_c, f"INVALID WITNESS on {name}"

  hits = tel.newton_hits if tel is not None else "-"
  br = tel.branches if tel is not None else "-"
  lv = tel.leaves if tel is not None else "-"
  print(
      f"{solver},{name},{nv},{all_c.bit_count()},"
      f"{'SAT' if is_sat else 'UNSAT'},{dt:.3f},{hits},{br},{lv}"
  )


if __name__ == "__main__":
  main()
