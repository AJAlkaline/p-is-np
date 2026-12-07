import random


def gen_pigeonhole_3sat(pigeons, holes):
  """Pigeonhole principle PHP(pigeons -> holes) encoded in 3-SAT (UNSAT when pigeons > holes).
  Variables: x_{i,j} = pigeon i in hole j (1-based: i*holes + j + 1).
  Long at-least-one clauses are split into 3-SAT via auxiliary variables.
  """
  next_var = pigeons * holes + 1
  clauses = []

  def var(i, j):
    return i * holes + j + 1

  # Each pigeon must be in at least one hole (split long OR into 3-clauses)
  for i in range(pigeons):
    lits = [var(i, j) for j in range(holes)]
    if len(lits) <= 3:
      clauses.append(lits)
    else:
      prev = lits[0]
      for k in range(1, len(lits) - 2):
        aux = next_var
        next_var += 1
        clauses.append([prev, lits[k], aux])
        prev = -aux
      clauses.append([prev, lits[-2], lits[-1]])

  # No two pigeons in the same hole (binary AMO padded to 3-SAT via dummy var)
  dummy = next_var
  next_var += 1
  clauses.append([-dummy, -dummy, -dummy])  # force dummy = 0
  for j in range(holes):
    for i1 in range(pigeons):
      for i2 in range(i1 + 1, pigeons):
        clauses.append([-var(i1, j), -var(i2, j), dummy])

  return next_var - 1, clauses


def gen_urquhart_chain_3sat(k):
  """Nested parity/equivalence chain over k variables (UNSAT):
  Encodes x1 <-> (x2 <-> (... <-> xk)) and its negation, forcing degree-k
  monomial interactions in the Macaulay matrix.
  """
  clauses = []

  def equiv_clauses(a, b, c, negated=False):
    # Encodes a <-> (b <-> c)  (or negated) in 3-SAT
    target = 1 if negated else 0
    for va in (0, 1):
      for vb in (0, 1):
        for vc in (0, 1):
          if (va ^ vb ^ vc) != target:
            clauses.append([
                -a if va else a,
                -b if vb else b,
                -c if vc else c,
            ])

  # Chain variables 1..k with auxiliary chain variables k+1 .. 2k-2
  if k < 3:
    raise ValueError("k must be >= 3")
  cur = 1
  next_aux = k + 1
  for i in range(2, k):
    nxt = next_aux if i < k - 1 else k
    if i < k - 1:
      next_aux += 1
      equiv_clauses(cur, i, nxt, negated=False)
      cur = nxt
    else:
      # Assert both parity 0 and parity 1 at the end of the chain -> UNSAT
      equiv_clauses(cur, i, k, negated=False)
      equiv_clauses(cur, i, k, negated=True)

  return next_aux - 1, clauses


def gen_planted_hard_3sat(n, ratio=4.27, seed=99):
  """Planted-solution 3-SAT near the critical threshold (SAT, unique/few solutions):
  Every clause agrees with a secret assignment on at least one literal, eliminating
  easy random contradictions while maximizing RREF matrix fill-in.
  """
  rng = random.Random(seed)
  secret = rng.randrange(1 << n)
  m = int(n * ratio)
  clauses = []
  while len(clauses) < m:
    vs = rng.sample(range(1, n + 1), 3)
    cl = [v if rng.getrandbits(1) else -v for v in vs]
    # Keep clause only if satisfied by `secret`
    if any(((secret >> (abs(l) - 1)) & 1) == (1 if l > 0 else 0) for l in cl):
      clauses.append(cl)
  return n, clauses, secret

import time
from groebner_lift import sat_3sat, solve_groebner_lift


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


def run_probe(name, n, clauses, degrees):
  pos, neg, m, n = clauses_to_bitmasks(n, clauses)
  print(f"=== {name} (n={n}, m={m}) ===")
  for d in degrees:
    t0 = time.perf_counter()
    res = solve_groebner_lift(pos, neg, m, n)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    num_cols = sum(
        __import__("math").comb(n, k) for k in range(1, min(d, n) + 1)
    )
    if res is None:
      status = "UNSAT"
    else:
      ok = sat_3sat(pos, neg, m, res)
      status = f"SAT(valid={ok})"
    print(
        f"  max_degree={d}: {status:16s} cols={num_cols:5d} time={dt_ms:7.2f} ms"
    )


if __name__ == "__main__":
  # 1. Pigeonhole PHP(4 -> 3) in 3-SAT (UNSAT; aux vars make total n larger than 4)
  n_php, cls_php = gen_pigeonhole_3sat(4, 3)
  # Keep n small enough for full monomial bitmasking in pure Python
  n_php_small, cls_php_small = gen_pigeonhole_3sat(3, 2)
  run_probe("PHP(3->2) 3-SAT", n_php_small, cls_php_small, degrees=[1, 2, n_php_small])

  # 2. Nested equivalence / parity chain (UNSAT)
  n_urq, cls_urq = gen_urquhart_chain_3sat(4)
  run_probe("Urquhart chain k=4", n_urq, cls_urq, degrees=[1, 2, 3, n_urq])

  # 3. Planted 3-SAT near threshold (SAT)
  n_pl, cls_pl, secret = gen_planted_hard_3sat(n=7, ratio=4.27, seed=99)
  run_probe("Planted 3-SAT n=7", n_pl, cls_pl, degrees=[2, 4, n_pl])