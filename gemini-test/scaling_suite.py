import math
import random
import time

from groebner_lift import sat_3sat, solve_with_groebner_lift


def clauses_to_bitmasks(n, clauses):
  pos = [0] * n
  neg = [0] * n
  for idx, cl in enumerate(clauses):
    bit = 1 << idx
    for lit in cl:
      v = abs(lit) - 1
      if lit > 0:
        pos[v] |= bit
      else:
        neg[v] |= bit
  return pos, neg, len(clauses), n


def gen_random_3sat(n, ratio=4.27, seed=42):
  rng = random.Random(seed)
  m = int(round(n * ratio))
  clauses = []
  for _ in range(m):
    vs = rng.sample(range(1, n + 1), 3)
    clauses.append([v if rng.getrandbits(1) else -v for v in vs])
  return n, clauses


def gen_dense_xor3_system(n, num_eqs, seed=101):
  """Generate `num_eqs` random 3-variable XOR equations over 1..n, each encoded
  as 4 three-literal clauses."""
  rng = random.Random(seed)
  clauses = []
  for _ in range(num_eqs):
    a, b, c = rng.sample(range(1, n + 1), 3)
    parity = rng.getrandbits(1)
    for va in (0, 1):
      for vb in (0, 1):
        for vc in (0, 1):
          if (va ^ vb ^ vc) != parity:
            clauses.append([
                -a if va else a,
                -b if vb else b,
                -c if vc else c,
            ])
  return n, clauses


def run_scaling_suite():
  print("=== Scaling by n: Random 3-SAT (ratio=4.27, full degree d=n) ===")
  for n in (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
    _, cls = gen_random_3sat(n, ratio=4.27, seed=100 + n)
    pos, neg, m, _ = clauses_to_bitmasks(n, cls)
    t0 = time.perf_counter()
    sol = solve_with_groebner_lift(n, cls)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    cols = (1 << n) - 1
    if sol is None:
      verdict = "UNSAT"
    else:
      verdict = f"SAT(valid={sat_3sat(pos, neg, m, sol)})"
    print(
        f"  n={n:2d}, m={m:2d}, cols={cols:4d}: {verdict:16s} time={dt_ms:8.2f} ms"
    )

  print("\n=== Scaling by n: Dense XOR-3 System (n equations, full degree d=n) ===")
  for n in (5, 6, 7, 8, 9, 10, 11, 12):
    _, cls = gen_dense_xor3_system(n, num_eqs=n, seed=200 + n)
    pos, neg, m, _ = clauses_to_bitmasks(n, cls)
    t0 = time.perf_counter()
    sol = solve_with_groebner_lift(n, cls)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    cols = (1 << n) - 1
    if sol is None:
      verdict = "UNSAT"
    else:
      verdict = f"SAT(valid={sat_3sat(pos, neg, m, sol)})"
    print(
        f"  n={n:2d}, m={m:2d}, cols={cols:4d}: {verdict:16s} time={dt_ms:8.2f} ms"
    )

  print("\n=== Scaling by clause count m at fixed n=7 ===")
  n_fixed = 7
  for ratio in (2.0, 4.27, 6.0, 8.0, 10.0, 12.0):
    _, cls = gen_random_3sat(n_fixed, ratio=ratio, seed=int(ratio * 100))
    pos, neg, m, _ = clauses_to_bitmasks(n_fixed, cls)
    t0 = time.perf_counter()
    sol = solve_with_groebner_lift(n_fixed, cls)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    cols = (1 << n_fixed) - 1
    if sol is None:
      verdict = "UNSAT"
    else:
      verdict = f"SAT(valid={sat_3sat(pos, neg, m, sol)})"
    print(
        f"  ratio={ratio:4.2f}, m={m:2d}, cols={cols:4d}: {verdict:16s} time={dt_ms:8.2f} ms"
    )


if __name__ == "__main__":
  run_scaling_suite()