"""Tests for the compressed ROBDD backend."""
from __future__ import annotations

from dataclasses import replace
import itertools
import json
import random
import unittest

try:
    from .bdd import (
        BDDManager,
        bdd_trace_from_dict,
        bdd_trace_to_dict,
        solve_bdd,
        solve_bdd_circuit,
        solve_bdd_cnf,
        verify_bdd_trace,
    )
    from .consolidation import (
        Circuit,
        Relation,
        cnf_factors,
        evaluate_relation,
        factor_relation,
        solve_cnf,
    )
except ImportError:
    from bdd import (
        BDDManager,
        bdd_trace_from_dict,
        bdd_trace_to_dict,
        solve_bdd,
        solve_bdd_circuit,
        solve_bdd_cnf,
        verify_bdd_trace,
    )
    from consolidation import (
        Circuit,
        Relation,
        cnf_factors,
        evaluate_relation,
        factor_relation,
        solve_cnf,
    )


def brute_sat(nvars: int, factors):
    for bits in itertools.product((False, True), repeat=nvars):
        if all(evaluate_relation(rel, bits) for rel in factors):
            return True, bits
    return False, None


class BDDTests(unittest.TestCase):
    def test_canonical_operations_and_complements(self) -> None:
        m = BDDManager([0, 1, 2])
        x, y, z = m.var(0), m.var(1), m.var(2)
        self.assertEqual(m.and_(x, y), m.and_(y, x))
        self.assertEqual(m.or_(x, y), m.or_(y, x))
        self.assertEqual(m.xor_(x, y), m.xor_(y, x))
        self.assertEqual(m.and_(x, m.neg(x)), 0)
        self.assertEqual(m.or_(x, m.neg(x)), 1)
        self.assertEqual(m.neg(m.neg(x)), x)
        self.assertEqual(m.and_(x, 1), x)
        self.assertEqual(m.or_(x, 0), x)
        self.assertEqual(m.xor_(x, 1), m.neg(x))

        formula = m.ite(m.and_(x, m.neg(y)), m.xor_(y, z), m.or_(x, z))
        for bits in itertools.product((False, True), repeat=3):
            model = {0: bits[0], 1: bits[1], 2: bits[2]}
            condition = bits[0] and not bits[1]
            expected = (bits[1] != bits[2]) if condition else (bits[0] or bits[2])
            self.assertEqual(m.evaluate(formula, model), expected)
        self.assertNotEqual(formula, 0)
        self.assertNotEqual(formula, 1)

    def test_exists_quantification(self) -> None:
        m = BDDManager([0, 1, 2])
        x, y, z = m.var(0), m.var(1), m.var(2)
        self.assertEqual(m.exists_var(m.and_(x, y), 0), y)
        self.assertEqual(m.exists_var(m.or_(x, y), 0), 1)
        self.assertEqual(m.exists_var(m.and_(x, m.neg(y)), 0), m.neg(y))
        conjunction = m.and_(m.or_(x, y), m.or_(m.neg(x), z))
        self.assertEqual(m.exists_var(conjunction, 0), m.or_(y, z))

    def test_from_relation_truth_table_and_order(self) -> None:
        relation = factor_relation(
            (1, 3, 5),
            lambda a: (a[1] and not a[3]) or (a[5] and a[1]),
        )
        for order in ([1, 3, 5], [5, 3, 1]):
            m = BDDManager(order)
            root = m.from_relation(relation)
            self.assertTrue(set(m.support_vars(root)) <= {1, 3, 5})
            for bits in itertools.product((False, True), repeat=3):
                model = {1: bits[0], 3: bits[1], 5: bits[2]}
                full = [False] * 6
                for var, value in model.items():
                    full[var] = value
                self.assertEqual(m.evaluate(root, model), evaluate_relation(relation, full))
            self.assertIsNotNone(m.model(root))

    def test_direct_clause_construction(self) -> None:
        m = BDDManager([0, 1, 2])
        clause_roots = m.from_cnf(3, [[1, 2], [-1, -2]])
        self.assertEqual(len(clause_roots), 2)
        for bits in itertools.product((False, True), repeat=3):
            model = {0: bits[0], 1: bits[1], 2: bits[2]}
            first = bits[0] or bits[1]
            second = (not bits[0]) or (not bits[1])
            self.assertEqual(m.evaluate(clause_roots[0], model), first)
            self.assertEqual(m.evaluate(clause_roots[1], model), second)

    def test_from_circuit_direct(self) -> None:
        c = Circuit()
        a, b, d = c.input(), c.input(), c.input()
        g1 = c.and_(a, -b)
        g2 = c.xor_(g1, d)
        g3 = c.ite(b, g2, a)
        c.assert_(c.or_(g3, c.const(True)))

        m = BDDManager(range(c.nvars))
        roots = m.from_circuit(c)
        self.assertEqual(len(roots), len(c.factors))
        for bits in itertools.product((False, True), repeat=c.nvars):
            model = {i: bits[i] for i in range(c.nvars)}
            values = [m.evaluate(root, model) for root in roots]
            expected = [evaluate_relation(rel, bits) for rel in c.factors]
            self.assertEqual(values, expected)

    def test_solve_bdd_circuit_direct(self) -> None:
        c = Circuit()
        a, b, d = c.input(), c.input(), c.input()
        g1 = c.and_(a, -b)
        g2 = c.xor_(g1, d)
        g3 = c.ite(b, g2, a)
        c.assert_(c.or_(g3, c.const(True)))
        direct = c.solve_bdd()
        table = solve_bdd(c.factors, nvars=c.nvars)
        self.assertEqual(direct.sat, table.sat)
        self.assertTrue(verify_bdd_trace(direct.trace, c.factors))
        self.assertIsNotNone(direct.trace.circuit_specs)
        if direct.sat:
            assert direct.model is not None
            self.assertTrue(all(evaluate_relation(rel, direct.model) for rel in c.factors))

    def test_solve_bdd_cnf_direct(self) -> None:
        clauses = [[1, 2], [-1, 2], [-2, 3]]
        factors = cnf_factors(3, clauses)
        direct = solve_bdd_cnf(3, clauses)
        table = solve_bdd(factors, nvars=3)
        self.assertEqual(direct.sat, table.sat)
        self.assertTrue(verify_bdd_trace(direct.trace, factors))
        self.assertIsNotNone(direct.trace.clause_inputs)
        if direct.sat:
            assert direct.model is not None
            self.assertTrue(all(evaluate_relation(rel, direct.model) for rel in factors))

    def test_bdd_parity_is_small(self) -> None:
        m = BDDManager(range(8))
        root = 0
        for var in range(8):
            root = m.xor_(root, m.var(var))
        self.assertLess(m.node_count, 64)
        self.assertEqual(len(m.support_levels(root)), 8)
        self.assertIsNotNone(m.model(root))

    def test_solve_bdd_random_cnf(self) -> None:
        rng = random.Random(20261222)
        for trial in range(25):
            nvars = 6
            clauses = []
            for _ in range(10):
                width = rng.randint(0, 3)
                clause = []
                while len(clause) < width:
                    var = rng.randint(1, nvars)
                    lit = var if rng.choice((False, True)) else -var
                    if lit not in clause and -lit not in clause:
                        clause.append(lit)
                clauses.append(clause)
            factors = cnf_factors(nvars, clauses)
            expected, _ = brute_sat(nvars, factors)
            result = solve_bdd(factors, nvars=nvars)
            self.assertEqual(result.sat, expected, trial)
            if result.sat:
                assert result.model is not None
                self.assertTrue(all(evaluate_relation(rel, result.model) for rel in factors))
            else:
                self.assertIsNone(result.model)

    def test_solve_bdd_matches_table_solver(self) -> None:
        clauses = [[1, 2], [-1, 3], [-2, -3], [4, -3], [-4, 2]]
        table = solve_cnf(4, clauses)
        bdd = solve_bdd(cnf_factors(4, clauses), nvars=4)
        self.assertEqual(bdd.sat, table.sat)
        self.assertTrue(bdd.order)
        if bdd.sat:
            assert bdd.model is not None
            self.assertTrue(all(evaluate_relation(rel, bdd.model) for rel in cnf_factors(4, clauses)))

    def test_solve_bdd_ripple_carry(self) -> None:
        c = Circuit()
        n = 4
        a = [c.input() for _ in range(n)]
        b = [c.input() for _ in range(n)]
        carry = c.const(False)
        sums = []
        for i in range(n):
            ab = c.xor_(a[i], b[i])
            sums.append(c.xor_(ab, carry))
            carry = c.or_(c.and_(a[i], b[i]), c.and_(carry, ab))
        for i in range(n):
            c.assert_(sums[i] if ((3 >> i) & 1) else -sums[i])
        result = solve_bdd(c.factors, nvars=c.nvars)
        self.assertTrue(result.sat)
        self.assertLessEqual(result.width, 4)
        assert result.model is not None
        self.assertTrue(all(evaluate_relation(rel, result.model) for rel in c.factors))

    def test_bdd_trace_json_roundtrip(self) -> None:
        c = Circuit()
        a, b = c.input(), c.input()
        c.assert_(c.xor_(a, b))
        result = c.solve_bdd()
        encoded = json.loads(json.dumps(bdd_trace_to_dict(result.trace)))
        decoded = bdd_trace_from_dict(encoded)
        self.assertEqual(decoded, result.trace)
        self.assertTrue(verify_bdd_trace(decoded, c.factors))

    def test_bdd_trace_verification_and_tamper(self) -> None:
        factors = cnf_factors(3, [[1, 2], [-1, 2], [-2, 3]])
        result = solve_bdd(factors, nvars=3)
        self.assertTrue(result.sat)
        self.assertTrue(verify_bdd_trace(result.trace, factors))
        assert result.model is not None

        bad_witness = replace(result.trace, model=(False, False, False))
        self.assertFalse(verify_bdd_trace(bad_witness, factors))

        first = result.trace.steps[0]
        bad_step = replace(first, output=999999)
        bad_steps = (bad_step, *result.trace.steps[1:])
        bad_trace = replace(result.trace, steps=bad_steps)
        self.assertFalse(verify_bdd_trace(bad_trace, factors))

        unsat = solve_bdd(cnf_factors(2, [[1], [-1]]), nvars=2)
        self.assertFalse(unsat.sat)
        self.assertTrue(verify_bdd_trace(unsat.trace))

    def test_solve_bdd_unsat(self) -> None:
        factors = cnf_factors(2, [[1], [-1]])
        result = solve_bdd(factors, nvars=2)
        self.assertFalse(result.sat)
        self.assertIsNone(result.model)
        self.assertEqual(result.node_count, 1)
        self.assertTrue(verify_bdd_trace(result.trace, factors))

    def test_bdd_relation_cache_reuse(self) -> None:
        m = BDDManager([0, 1])
        rel = factor_relation((0, 1), lambda a: a[0] != a[1])
        first = m.from_relation(rel)
        before = m.node_count
        second = m.from_relation(rel)
        self.assertEqual(first, second)
        self.assertEqual(m.node_count, before)
        reversed_order = BDDManager([1, 0])
        other = reversed_order.from_relation(rel)
        for bits in itertools.product((False, True), repeat=2):
            model = {0: bits[0], 1: bits[1]}
            self.assertEqual(reversed_order.evaluate(other, model), bits[0] != bits[1])

    def test_bdd_width_matches_table_width(self) -> None:
        clauses = [[1, 2], [-1, 3], [-2, -3], [4, -3], [-4, 2], [1, 4]]
        factors = cnf_factors(4, clauses)
        table = solve_cnf(4, clauses)
        bdd = solve_bdd(factors, nvars=4)
        self.assertEqual(table.sat, bdd.sat)
        self.assertEqual(table.width, bdd.width)

        c = Circuit()
        a, b, d = c.input(), c.input(), c.input()
        g1 = c.and_(a, -b)
        g2 = c.xor_(g1, d)
        c.assert_(c.or_(g2, a))
        direct = c.solve_bdd()
        table_c = c.solve()
        self.assertEqual(direct.sat, table_c.sat)
        self.assertEqual(direct.width, table_c.width)
        self.assertTrue(verify_bdd_trace(direct.trace, c.factors))


if __name__ == "__main__":
    unittest.main()
