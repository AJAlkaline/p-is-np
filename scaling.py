"""One scaling cell: python scaling.py <family> <size>
Prints: family,size,vars,clauses,result,seconds
"""
import sys
import time

from sat_benchmarks import (
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)
import jacsat


def main():
  fam, size = sys.argv[1], int(sys.argv[2])
  if fam == "tseitin":
    pos, neg, all_c, n, _ = gen_tseitin_unsat(n_vertices=size)
    expect = False
  elif fam == "php":
    pos, neg, all_c, n, _ = gen_pigeonhole_unsat(pigeons=size)
    expect = False
  elif fam == "phase":
    pos, neg, all_c, n, _ = gen_phase_transition_3sat(n_vars=size)
    expect = True
  else:
    raise ValueError(fam)

  t0 = time.perf_counter()
  sol = jacsat.solve(pos, neg, all_c, n)
  dt = time.perf_counter() - t0
  assert (sol is not None) == expect
  if sol is not None:
    assert jacsat.sat_mask(pos, neg, sol, n) == all_c
  print(
      f"{fam},{size},{n},{all_c.bit_count()},"
      f"{'SAT' if sol is not None else 'UNSAT'},{dt:.3f}"
  )


if __name__ == "__main__":
  main()
