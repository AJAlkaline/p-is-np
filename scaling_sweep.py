"""One scaling cell with seed support: python scaling_sweep.py <family> <size> <seed>
Prints CSV: family,size,seed,vars,clauses,result,seconds
"""
import sys
import time

from sat_benchmarks import (
    gen_factoring_circuit_sat,
    gen_phase_transition_3sat,
    gen_pigeonhole_unsat,
    gen_tseitin_unsat,
)
import jacsat

# Prime pairs sized to fit each operand width for the factoring family
PRIMES = {
    6: (53, 59),
    7: (113, 127),
    8: (241, 251),
    9: (503, 509),
    10: (1013, 1021),
}


def build(fam: str, size: int, seed: int):
  if fam == "tseitin":
    pos, neg, all_c, n, _ = gen_tseitin_unsat(n_vertices=size, seed=seed)
    return pos, neg, all_c, n, False
  if fam == "php":
    pos, neg, all_c, n, _ = gen_pigeonhole_unsat(pigeons=size)
    return pos, neg, all_c, n, False
  if fam == "phase":
    pos, neg, all_c, n, _ = gen_phase_transition_3sat(n_vars=size, seed=seed)
    return pos, neg, all_c, n, True
  if fam == "factor":
    p, q = PRIMES[size]
    pos, neg, all_c, n, _ = gen_factoring_circuit_sat(p=p, q=q, bits=size)
    return pos, neg, all_c, n, True
  raise ValueError(fam)


def main():
  fam, size, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
  pos, neg, all_c, n, expect = build(fam, size, seed)
  t0 = time.perf_counter()
  sol = jacsat.solve(pos, neg, all_c, n)
  dt = time.perf_counter() - t0
  assert (sol is not None) == expect, f"WRONG RESULT on {fam}/{size}/{seed}"
  if sol is not None:
    assert jacsat.sat_mask(pos, neg, sol, n) == all_c
  print(
      f"{fam},{size},{seed},{n},{all_c.bit_count()},"
      f"{'SAT' if sol is not None else 'UNSAT'},{dt:.4f}"
  )


if __name__ == "__main__":
  main()
