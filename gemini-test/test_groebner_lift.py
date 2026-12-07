import random
import unittest

from groebner_lift import clause_anf, sat_3sat, solve_groebner_lift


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


def brute_force_3sat(n, clauses):
  for x in range(1 << n):
    ok = True
    for cl in clauses:
      if not any(
          ((x >> (abs(lit) - 1)) & 1) == (1 if lit > 0 else 0) for lit in cl
      ):
        ok = False
        break
    if ok:
      return x
  return None


def xor3_clauses(a, b, c, parity):
  """Encode a ^ b ^ c = parity (1-based variable indices) as 4 3-SAT clauses.
  Falsified iff (val_a ^ val_b ^ val_c) != parity.
  """
  out = []
  for va in (0, 1):
    for vb in (0, 1):
      for vc in (0, 1):
        if (va ^ vb ^ vc) != parity:
          # Clause falsified when a=va, b=vb, c=vc -> negate each literal
          cl = [
              -a if va else a,
              -b if vb else b,
              -c if vc else c,
          ]
          out.append(cl)
  return out


class TestGroebnerLift3SAT(unittest.TestCase):
  def test_anf_single_3sat_clause(self):
    # Clause (x0 v ~x1 v x2): falsified only when x0=0, x1=1, x2=0
    # pos_mask = 0b101 (vars 0, 2), neg_mask = 0b010 (var 1)
    lhs, rhs = clause_anf(0b101, 0b010)
    self.assertEqual(rhs, 0)
    self.assertNotEqual(lhs, 0)

  def test_sat_3sat_instance(self):
    clauses = [
        [1, 2, 3],
        [-1, 2, -3],
        [1, -2, -3],
        [-1, -2, 3],
    ]
    pos, neg, m, n = clauses_to_bitmasks(3, clauses)
    sol = solve_groebner_lift(pos, neg, m, n)
    self.assertIsNotNone(sol)
    self.assertTrue(sat_3sat(pos, neg, m, sol))

  def test_unsat_full_8_3sat_clauses_on_3_vars(self):
    # All 8 possible falsifying assignments on 3 vars are forbidden -> UNSAT
    clauses = []
    for mask in range(8):
      cl = [
          -(i + 1) if ((mask >> i) & 1) else (i + 1) for i in range(3)
      ]
      clauses.append(cl)
    pos, neg, m, n = clauses_to_bitmasks(3, clauses)
    self.assertIsNone(solve_groebner_lift(pos, neg, m, n))

  def test_xor3_system_sat_and_unsat(self):
    # SAT: x1 ^ x2 ^ x3 = 1 and x2 ^ x3 ^ x4 = 0 (4 vars)
    sat_cls = xor3_clauses(1, 2, 3, 1) + xor3_clauses(2, 3, 4, 0)
    pos, neg, m, n = clauses_to_bitmasks(4, sat_cls)
    sol = solve_groebner_lift(pos, neg, m, n)
    self.assertIsNotNone(sol)
    self.assertTrue(sat_3sat(pos, neg, m, sol))

    # UNSAT: x1 ^ x2 ^ x3 = 1 and x1 ^ x2 ^ x3 = 0 (3 vars)
    unsat_cls = xor3_clauses(1, 2, 3, 1) + xor3_clauses(1, 2, 3, 0)
    pos_u, neg_u, m_u, n_u = clauses_to_bitmasks(3, unsat_cls)
    self.assertIsNone(solve_groebner_lift(pos_u, neg_u, m_u, n_u))

def test_unit_and_implication_chain_3sat(self):
    # Force x1=1 (forbid all x1=0 assignments) and x1=0 (forbid all x1=1 assignments)
    clauses = [
        [1, 2, 3],
        [1, -2, 3],
        [1, 2, -3],
        [1, -2, -3],
        [-1, 2, 3],
        [-1, -2, 3],
        [-1, 2, -3],
        [-1, -2, -3],
        ]
    pos, neg, m, n = clauses_to_bitmasks(3, clauses)
    self.assertIsNone(solve_groebner_lift(pos, neg, m, n))

  def test_representative_random_3sat_batch_vs_oracle(self):
    rng = random.Random(2026)
    n = 6
    # Representative ratios: under-constrained (2.0), near threshold (4.3), over-constrained (5.5)
    for m in (12, 26, 33):
      for _ in range(10):
        clauses = []
        for _ in range(m):
          vs = rng.sample(range(1, n + 1), 3)
          clauses.append([v if rng.getrandbits(1) else -v for v in vs])
        pos, neg, _, _ = clauses_to_bitmasks(n, clauses)
        expected = brute_force_3sat(n, clauses)
        got = solve_groebner_lift(pos, neg, m, n)
        if expected is None:
          self.assertIsNone(got)
        else:
          self.assertIsNotNone(got)
          self.assertTrue(sat_3sat(pos, neg, m, got))


if __name__ == "__main__":
  unittest.main(verbosity=2)