"""Small exhaustive soundness tests for carry-aware streaming."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from array import array
import itertools
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab"), str(HERE)):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streaming as S
from carry_stream_sword import (
    CarryResourceAbort, CarryStreamingSword, index_gate_records,
)


def reverse_schedule(nvars, clauses):
    total = len(clauses)
    first = array("i", [-1]) * (nvars + 1)
    for index, clause in enumerate(clauses):
        for lit in clause:
            var = abs(lit)
            if first[var] < 0:
                first[var] = index
    result = array("i", [-1]) * (nvars + 1)
    for var in range(2, nvars + 1):
        if first[var] >= 0:
            result[var] = total - 1 - first[var]
    return result


def forward_schedule(nvars, clauses):
    result = array("i", [-1]) * (nvars + 1)
    for index, clause in enumerate(clauses):
        for lit in clause:
            result[abs(lit)] = index
    return result


def exhaustive(n, clauses):
    solutions = []
    for bits in itertools.product((False, True), repeat=n):
        model = {i + 2: bits[i] for i in range(n)}
        if all(any(model[abs(lit)] == (lit > 0) for lit in clause) for clause in clauses):
            solutions.append(model)
    return solutions


def solve_plain(n, clauses, direction):
    nvars = n + 1
    schedule = (
        reverse_schedule(nvars, clauses) if direction == "backward"
        else forward_schedule(nvars, clauses)
    )
    solver = CarryStreamingSword(nvars, schedule, len(clauses))
    solver.ready_batch = 1
    solver.decision_limit = 8
    solver.decision_guess = False
    solver.active_clause_cap = 100000
    solver.generated_clause_cap = 100000
    stream = reversed(clauses) if direction == "backward" else clauses
    for clause in stream:
        solver.add_clause(clause)
    model = solver.finish()
    if model is not None:
        assert all(any(model.get(abs(lit), False) == (lit > 0) for lit in clause) for clause in clauses)
    return solver.unsat, model


def test_random_cnfs():
    rng = random.Random(20261231)
    checked = 0
    for n in range(2, 8):
        variables = list(range(2, n + 2))
        for _ in range(25):
            clauses = []
            for _ in range(rng.randrange(0, 15)):
                width = rng.randrange(1, min(3, n) + 1)
                clause = tuple(
                    var if rng.randrange(2) else -var
                    for var in rng.sample(variables, width)
                )
                clauses.append(clause)
                if rng.randrange(8) == 0:
                    clauses.append(clause)  # explicit duplicate input
            expected = exhaustive(n, clauses)
            for direction in ("forward", "backward"):
                unsat, model = solve_plain(n, clauses, direction)
                assert unsat == (not expected), (n, clauses, direction, unsat, len(expected))
                assert (model is not None) == bool(expected), (n, clauses, direction)
                checked += 1
    return checked


def test_full_adders():
    checked = 0
    for av, bv, cv in itertools.product((0, 1), repeat=3):
        c = S.CountingCNF()
        a, b, cin = c.var(), c.var(), c.var()
        sum_lit, carry = c.FA(a, b, cin)
        for lit, value in ((a, av), (b, bv), (cin, cv)):
            c.add_clause([lit if value else -lit])
        # Pin both outputs too, exercising all eight rows as complete CNFs.
        expected_sum = av ^ bv ^ cv
        expected_carry = int(av + bv + cv >= 2)
        c.add_clause([sum_lit if expected_sum else -sum_lit])
        c.add_clause([carry if expected_carry else -carry])
        clauses = c.saved_clauses
        kinds, inputs, roles, adders, stats = index_gate_records(c.n, c.all_gates)
        assert stats["paired_full_adders"] == 1, stats
        solver = CarryStreamingSword(
            c.n, reverse_schedule(c.n, clauses), len(clauses),
            gate_kinds=kinds, gate_inputs=inputs, adder_role=roles,
            all_gates=adders, full_clauses=None,
        )
        solver.ready_batch = 1
        solver.decision_guess = False
        for clause in reversed(clauses):
            solver.add_clause(clause)
        model = solver.finish()
        assert not solver.unsat and model is not None
        assert model[abs(sum_lit)] == bool(expected_sum)
        assert model[carry] == bool(expected_carry)
        assert solver.functional_by_kind["xor3"] == 1
        assert solver.functional_by_kind["maj"] == 1
        checked += 1
    return checked


def elimination_resource_solver(**kwargs):
    # Variables 2,3,4; eliminating 2 produces exactly (3,4).
    solver = CarryStreamingSword(4, array("i", [0]) * 5, 0, **kwargs)
    solver.local_check_budget = 0  # retain the resolvent for the strict-cap test
    for var in (2, 3, 4):
        solver._introduce_variable(var)
    solver._add_active((2, 3))
    solver._add_active((-2, 4))
    solver.tracking_step = True
    solver.step_added = 0
    return solver


def test_resource_aborts_are_not_unsat():
    solver = CarryStreamingSword(2, array("i", [-1]) * 3, 1, active_clause_cap=0)
    try:
        solver.add_clause((2,))
        raise AssertionError("active cap did not fire")
    except CarryResourceAbort as exc:
        assert exc.status == "ABORTED_ACTIVE_CLAUSE_CAP"
        assert not solver.unsat

    solver = elimination_resource_solver(
        strict_step_limit=True, step_clause_limit=0,
        active_clause_cap=100, generated_clause_cap=100,
    )
    try:
        solver._eliminate(2)
        raise AssertionError("step cap did not fire")
    except CarryResourceAbort as exc:
        assert exc.status == "ABORTED_STEP_CLAUSE_LIMIT"
        assert not solver.unsat

    solver = elimination_resource_solver(
        active_clause_cap=100, generated_clause_cap=0,
    )
    try:
        solver._eliminate(2)
        raise AssertionError("generated cap did not fire")
    except CarryResourceAbort as exc:
        assert exc.status == "ABORTED_GENERATED_CLAUSE_CAP"
        assert not solver.unsat
    return 3


def main():
    random_count = test_random_cnfs()
    adder_count = test_full_adders()
    abort_count = test_resource_aborts_are_not_unsat()
    print({
        "status": "PASS",
        "random_cnf_direction_runs": random_count,
        "full_adder_rows": adder_count,
        "resource_abort_cases": abort_count,
        "duplicate_clauses_included": True,
    })


if __name__ == "__main__":
    main()
