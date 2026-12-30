"""Tests for the exact consolidation solver and proof traces."""
from __future__ import annotations

from dataclasses import replace
import itertools
import json
import random
import unittest

try:
    from .consolidation import (
        Circuit,
        Relation,
        RelationStore,
        _canonical,
        consolidate,
        consolidate_with_trace,
        cnf_factors,
        evaluate_relation,
        factor_components,
        factor_relation,
        proof_trace_from_dict,
        proof_trace_to_dict,
        projection_cost,
        residual_trace_from_dict,
        residual_trace_to_dict,
        schedule_cost,
        solve,
        solve_cnf,
        table_cost,
        verify_residual_trace,
        verify_trace,
    )
except ImportError:
    from consolidation import (
        Circuit,
        Relation,
        RelationStore,
        _canonical,
        consolidate,
        consolidate_with_trace,
        cnf_factors,
        evaluate_relation,
        factor_components,
        factor_relation,
        proof_trace_from_dict,
        proof_trace_to_dict,
        projection_cost,
        residual_trace_from_dict,
        residual_trace_to_dict,
        schedule_cost,
        solve,
        solve_cnf,
        table_cost,
        verify_residual_trace,
        verify_trace,
    )


def brute_sat(nvars: int, factors) -> tuple[bool, tuple[bool, ...] | None]:
    for bits in itertools.product((False, True), repeat=nvars):
        if all(evaluate_relation(rel, bits) for rel in factors):
            return True, bits
    return False, None


class ConsolidationTests(unittest.TestCase):
    def test_and_gate_sat_and_trace(self) -> None:
        c = Circuit()
        x, y = c.input(), c.input()
        z = c.and_(x, y)
        c.assert_(z)
        result = c.solve()
        self.assertTrue(result.sat)
        assert result.model is not None
        self.assertTrue(result.model[x - 1])
        self.assertTrue(result.model[y - 1])
        self.assertTrue(result.model[z - 1])
        self.assertTrue(verify_trace(result.trace, c.factors))
        self.assertGreaterEqual(result.width, 3)

    def test_unsat_x_and_not_x(self) -> None:
        c = Circuit()
        x = c.input()
        c.assert_(x)
        c.assert_(-x)
        result = c.solve()
        self.assertFalse(result.sat)
        self.assertIsNone(result.model)
        self.assertTrue(verify_trace(result.trace, c.factors))

    def test_circuit_xor_or_ite(self) -> None:
        c = Circuit()
        a, b, d = c.input(), c.input(), c.input()
        x = c.xor_(a, b)
        y = c.or_(x, d)
        z = c.ite(a, y, b)
        c.assert_(z)
        result = c.solve()
        expected_sat, _ = brute_sat(c.nvars, c.factors)
        self.assertEqual(result.sat, expected_sat)
        self.assertTrue(verify_trace(result.trace, c.factors))
        if result.sat:
            assert result.model is not None
            self.assertTrue(all(evaluate_relation(rel, result.model) for rel in c.factors))

    def test_consolidate_matches_bruteforce(self) -> None:
        c = Circuit()
        x0, x1, w0, w1 = c.input(), c.input(), c.input(), c.input()
        g1 = c.xor_(x0, w0)
        g2 = c.and_(w0, w1)
        g3 = c.or_(x1, g2)
        c.assert_(g1)
        c.assert_(g3)
        boundary = (0, 1)
        factored = consolidate(c.factors, boundary)
        self.assertTrue(set(factored.scope) <= set(boundary))

        for b0, b1 in itertools.product((False, True), repeat=2):
            boundary_model = [False] * c.nvars
            boundary_model[0], boundary_model[1] = b0, b1
            got = evaluate_relation(factored, boundary_model)
            expected = False
            for internal in itertools.product((False, True), repeat=c.nvars - 2):
                model = [b0, b1, *internal]
                if all(evaluate_relation(rel, model) for rel in c.factors):
                    expected = True
                    break
            self.assertEqual(got, expected, (b0, b1))

    def test_consolidate_with_trace(self) -> None:
        c = Circuit()
        x0, x1, w = c.input(), c.input(), c.input()
        gate = c.and_(x0, w)
        c.assert_(gate)
        c.assert_(c.xor_(x1, gate))
        boundary = (0, 1)
        result = consolidate_with_trace(c.factors, boundary)
        self.assertEqual(result.relation, consolidate(c.factors, boundary))
        self.assertTrue(verify_residual_trace(result.trace, c.factors, boundary))
        self.assertEqual(result.trace.step_widths[0], 2)

    def test_consolidation_preserves_closed_context(self) -> None:
        c = Circuit()
        x0, x1, w = c.input(), c.input(), c.input()
        gate = c.and_(x0, w)
        c.assert_(gate)
        c.assert_(c.xor_(x1, gate))
        factored = consolidate(c.factors, (0, 1))
        boundary_context = [Relation((0,), 2), Relation((1,), 1)]

        original = solve(c.factors, nvars=c.nvars)
        closed = solve([*factored_context(factored), *boundary_context], nvars=2)
        self.assertEqual(original.sat, closed.sat)
        self.assertTrue(verify_trace(original.trace, c.factors))
        self.assertTrue(verify_trace(closed.trace))

    def test_random_cnf_against_bruteforce(self) -> None:
        rng = random.Random(20261221)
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
            result = solve_cnf(nvars, clauses)
            expected_sat, _ = brute_sat(nvars, factors)
            self.assertEqual(result.sat, expected_sat, trial)
            self.assertTrue(verify_trace(result.trace, factors), trial)
            if result.sat:
                assert result.model is not None
                self.assertTrue(all(evaluate_relation(rel, result.model) for rel in factors))
            else:
                self.assertIsNone(result.model)

    def test_free_variables_are_assigned(self) -> None:
        result = solve_cnf(5, [[1]])
        self.assertTrue(result.sat)
        assert result.model is not None
        self.assertEqual(len(result.model), 5)
        self.assertTrue(result.model[0])
        self.assertFalse(any(result.model[1:]))
        self.assertTrue(verify_trace(result.trace))

    def test_tautology_and_empty_clause(self) -> None:
        result = solve_cnf(1, [[1, -1]])
        self.assertTrue(result.sat)
        self.assertTrue(verify_trace(result.trace))
        result = solve_cnf(2, [[1, -1], []])
        self.assertFalse(result.sat)
        self.assertTrue(verify_trace(result.trace))

    def test_tampered_trace_and_witness_fail(self) -> None:
        c = Circuit()
        a, b = c.input(), c.input()
        c.assert_(c.xor_(a, b))
        result = c.solve()
        self.assertTrue(result.sat)
        assert result.model is not None
        self.assertTrue(verify_trace(result.trace, c.factors))

        bad_witness = replace(result.trace, model=(False, False, False))
        self.assertFalse(verify_trace(bad_witness, c.factors))

        bad_relation = Relation((0,), 1)
        bad_relations = list(result.trace.relations)
        bad_relations[0] = bad_relation
        bad_trace = replace(result.trace, relations=tuple(bad_relations))
        self.assertFalse(verify_trace(bad_trace, c.factors))

    def test_factor_components(self) -> None:
        f01 = factor_relation((0, 1), lambda a: a[0] or a[1])
        f12 = factor_relation((1, 2), lambda a: a[1] != a[2])
        f34 = factor_relation((3, 4), lambda a: a[3] and a[4])
        constant = Relation((), 1)
        components = factor_components([f01, f12, f34, constant])
        self.assertEqual(len(components), 3)
        self.assertEqual(set(components[0]), {f01, f12})
        self.assertEqual(components[1], (f34,))
        self.assertEqual(components[2], (constant,))

    def test_minimal_support_canonicalization(self) -> None:
        projected = factor_relation((0, 1), lambda a: a[0])
        self.assertEqual(projected, Relation((0,), 2))
        conjunction = factor_relation((0, 1, 2), lambda a: a[0] and a[2])
        self.assertEqual(conjunction, Relation((0, 2), 8))
        self.assertEqual(consolidate([conjunction], (0, 1, 2)), conjunction)

        redundant = Relation((0, 1), 0b1010)
        result = solve([redundant], nvars=2)
        self.assertTrue(result.sat)
        self.assertTrue(verify_trace(result.trace, [redundant]))
        self.assertEqual(result.trace.relations[result.trace.input_ids[0]].scope, (0,))

    def test_cost_model(self) -> None:
        self.assertEqual(table_cost(3), 8)
        self.assertEqual(projection_cost(3), 16)
        self.assertEqual(schedule_cost([3, 3]), 32)
        result = solve_cnf(3, [[1, 2], [-1, 3]])
        self.assertEqual(result.schedule_cost, schedule_cost(result.step_widths))

    def test_ripple_carry_stays_narrow(self) -> None:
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
        result = c.solve()
        self.assertTrue(result.sat)
        self.assertLessEqual(result.width, 4)
        self.assertTrue(verify_trace(result.trace, c.factors))
        assert result.model is not None
        self.assertTrue(all(evaluate_relation(rel, result.model) for rel in c.factors))

    def test_proof_trace_json_roundtrip(self) -> None:
        c = Circuit()
        a, b = c.input(), c.input()
        c.assert_(c.xor_(a, b))
        result = c.solve()
        encoded = json.loads(json.dumps(proof_trace_to_dict(result.trace)))
        decoded = proof_trace_from_dict(encoded)
        self.assertEqual(decoded, result.trace)
        self.assertTrue(verify_trace(decoded, c.factors))

    def test_residual_trace_json_roundtrip(self) -> None:
        c = Circuit()
        x0, x1, w = c.input(), c.input(), c.input()
        gate = c.and_(x0, w)
        c.assert_(gate)
        c.assert_(c.xor_(x1, gate))
        boundary = (0, 1)
        result = consolidate_with_trace(c.factors, boundary)
        encoded = json.loads(json.dumps(residual_trace_to_dict(result.trace)))
        decoded = residual_trace_from_dict(encoded)
        self.assertEqual(decoded, result.trace)
        self.assertTrue(verify_residual_trace(decoded, c.factors, boundary))

    def test_residual_trace_tamper_fails(self) -> None:
        c = Circuit()
        x0, x1, w = c.input(), c.input(), c.input()
        gate = c.and_(x0, w)
        c.assert_(gate)
        c.assert_(c.xor_(x1, gate))
        boundary = (0, 1)
        result = consolidate_with_trace(c.factors, boundary)
        trace = result.trace
        self.assertTrue(verify_residual_trace(trace, c.factors, boundary))

        bad_widths = tuple(w + 1 for w in trace.step_widths)
        self.assertFalse(
            verify_residual_trace(replace(trace, step_widths=bad_widths), c.factors, boundary)
        )
        self.assertFalse(
            verify_residual_trace(
                replace(trace, schedule_cost=trace.schedule_cost + 1), c.factors, boundary
            )
        )
        relations = list(trace.relations)
        relations[-1] = Relation(relations[-1].scope, relations[-1].table ^ 1)
        self.assertFalse(
            verify_residual_trace(
                replace(trace, relations=tuple(relations)), c.factors, boundary
            )
        )

    def test_proof_trace_records_source_and_replays(self) -> None:
        clauses = [[1, 2], [-1, 3], [-2, -3]]
        result = solve_cnf(3, clauses)
        self.assertTrue(result.sat)
        self.assertIsNotNone(result.trace.clause_inputs)
        self.assertIsNone(result.trace.circuit_specs)
        encoded = json.loads(json.dumps(proof_trace_to_dict(result.trace)))
        decoded = proof_trace_from_dict(encoded)
        self.assertEqual(decoded, result.trace)
        factors = cnf_factors(3, clauses)
        self.assertTrue(verify_trace(decoded, factors))
        self.assertTrue(verify_trace(decoded))

        plain = solve([Relation((0,), 2)], nvars=1)
        self.assertIsNone(plain.trace.clause_inputs)
        self.assertIsNone(plain.trace.circuit_specs)

    def test_circuit_trace_records_specs_and_replays(self) -> None:
        c = Circuit()
        a, b = c.input(), c.input()
        c.assert_(c.ite(a, b, c.not_(b)))
        result = c.solve()
        self.assertIsNotNone(result.trace.circuit_specs)
        self.assertIsNone(result.trace.clause_inputs)
        encoded = json.loads(json.dumps(proof_trace_to_dict(result.trace)))
        decoded = proof_trace_from_dict(encoded)
        self.assertEqual(decoded, result.trace)
        self.assertTrue(verify_trace(decoded, c.factors))
        self.assertTrue(verify_trace(decoded))

    def test_relation_store_hash_consing(self) -> None:
        store = RelationStore()
        rel = factor_relation((0, 1), lambda a: a[0] != a[1])
        other = factor_relation((1, 2), lambda a: a[1] and a[2])
        first = store.intern(rel)
        second = store.intern(factor_relation((1, 0), lambda a: a[1] != a[0]))
        third = store.intern(other)
        self.assertEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertEqual(len(store), 2)
        self.assertEqual(store[first], rel)

    def test_factor_components_transitive_and_deterministic(self) -> None:
        f01 = factor_relation((0, 1), lambda a: a[0] or a[1])
        f12 = factor_relation((1, 2), lambda a: a[1] != a[2])
        f23 = factor_relation((2, 3), lambda a: a[2] and a[3])
        f45 = factor_relation((4, 5), lambda a: a[5])
        forward = factor_components([f23, f45, f01, f12])
        self.assertEqual(len(forward), 2)
        self.assertEqual(set(forward[0]), {f01, f12, f23})
        self.assertEqual(set(forward[1]), {f45})
        backward = factor_components([f12, f01, f45, f23])
        self.assertEqual({frozenset(c) for c in backward}, {frozenset(c) for c in forward})

    def test_canonical_cache_consistency(self) -> None:
        expected = factor_relation((0, 1), lambda a: a[0])
        first = _canonical((0, 1), 0b1010)
        second = _canonical((1, 0), 0b1010)
        third = _canonical((1, 0, 1), 0b1010)
        self.assertIs(first, second)
        self.assertIs(first, third)
        self.assertEqual(first, expected)

        wider = _canonical((0, 1, 2), 0b1010)
        self.assertEqual(wider, Relation((0, 2), 2))

    def test_min_degree_order_same_result(self) -> None:
        clauses = [[1, 2], [-1, 3], [-2, -3], [4, -3], [-4, 2]]
        a = solve_cnf(4, clauses, method="minfill")
        b = solve_cnf(4, clauses, method="mindegree")
        self.assertEqual(a.sat, b.sat)
        self.assertTrue(verify_trace(a.trace))
        self.assertTrue(verify_trace(b.trace))
        expected, _ = brute_sat(4, cnf_factors(4, clauses))
        self.assertEqual(a.sat, expected)


def factored_context(factored: Relation):
    return [factored]


if __name__ == "__main__":
    unittest.main()
