"""Validation suite for lucky_seven."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from itertools import combinations, product
import json
from pathlib import Path
import random
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucky_seven as ls


def brute_models(clauses, nvars):
    models = []
    for bits in product((False, True), repeat=nvars):
        model = {var: bits[var - 1] for var in range(1, nvars + 1)}
        if ls.verify(clauses, model):
            models.append(model)
    return models


def random_exact3(nvars, count, rng):
    pool = [
        tuple(var if sign else -var for var, sign in zip(vertices, signs))
        for vertices in combinations(range(1, nvars + 1), 3)
        for signs in product((False, True), repeat=3)
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


def unique_model_formula():
    return 6, (
        (-1, -5, -6), (2, -3, -5), (-3, 4, -6), (3, -4, 5),
        (3, 4, 5), (-1, 5, 6), (1, 2, 5), (1, 3, -5),
        (1, -3, 6), (2, -3, 5), (2, 4, -5), (-2, 3, 4),
        (1, 4, -5), (-2, -5, 6), (-4, 5, 6), (-1, 2, 6),
        (1, 4, 6), (3, 4, -6), (1, -2, -6),
    )


def parity_triangle():
    base = (
        (1, 2), (-1, -2),
        (2, 3), (-2, -3),
        (3, 1), (-3, -1),
    )
    result = []
    fresh = 4
    for clause in base:
        result.append((*clause, fresh))
        result.append((*clause, -fresh))
        fresh += 1
    return fresh - 1, tuple(result)


def regular_balanced_formula(nvars, rng, max_backtracks=200000):
    required = {literal: 4 for var in range(1, nvars + 1) for literal in (var, -var)}
    total = sum(required.values())
    clause_count = total // 3
    clauses = []
    seen = set()
    backtracks = 0

    def search():
        nonlocal backtracks
        if len(clauses) == clause_count:
            return not any(required.values())
        pool = [literal for literal, count in required.items() for _ in range(count)]
        attempts = 0
        while attempts < 100 and backtracks < max_backtracks:
            attempts += 1
            selected = rng.sample(pool, 3)
            if len({abs(literal) for literal in selected}) != 3:
                continue
            if not any(literal > 0 for literal in selected):
                continue
            clause = tuple(sorted(selected, key=lambda lit: (abs(lit), lit < 0)))
            if clause in seen:
                continue
            for literal in selected:
                required[literal] -= 1
            clauses.append(clause)
            seen.add(clause)
            if search():
                return True
            seen.remove(clause)
            clauses.pop()
            for literal in selected:
                required[literal] += 1
            backtracks += 1
        return False

    return tuple(clauses) if search() else None


def regular_obstruction():
    for seed in range(20261228, 20262228):
        formula = regular_balanced_formula(12, random.Random(seed))
        if formula is None:
            continue
        steps = [ls.eliminate(formula, var) for var in range(1, 13)]
        if min(step.new_clauses for step in steps) <= 7:
            continue
        return seed, formula
    raise AssertionError("no regular obstruction found")


def php_exact3(holes):
    pigeons = holes + 1
    next_var = pigeons * holes + 1
    clauses = []

    def x(pigeon, hole):
        return (pigeon - 1) * holes + hole

    def binary(a, b):
        nonlocal next_var
        witness = next_var
        next_var += 1
        clauses.append((a, b, witness))
        clauses.append((a, b, -witness))

    for pigeon in range(1, pigeons + 1):
        literals = [x(pigeon, hole) for hole in range(1, holes + 1)]
        if len(literals) <= 2:
            binary(*literals)
            continue
        if len(literals) == 3:
            clauses.append(tuple(literals))
            continue
        previous = None
        for index in range(len(literals) - 2):
            if index == 0:
                left = literals[0]
                second = literals[1]
            else:
                left = -previous
                second = literals[index + 1]
            if index == len(literals) - 3:
                clauses.append((left, second, literals[-1]))
            else:
                witness = next_var
                next_var += 1
                clauses.append((left, second, witness))
                previous = witness
    for hole in range(1, holes + 1):
        for first in range(1, pigeons + 1):
            for second in range(first + 1, pigeons + 1):
                binary(-x(first, hole), -x(second, hole))
    return next_var - 1, tuple(clauses)


def check_result(nvars, clauses, result, expected_status):
    if result.status != expected_status:
        raise AssertionError(("status mismatch", result.status, expected_status))
    if not result.certified or result.fallback is not None:
        raise AssertionError("fallback was used")
    if result.max_total > result.total_limit:
        raise AssertionError(("total limit exceeded", result.max_total, result.total_limit))
    if result.status == "SAT":
        if result.model is None:
            raise AssertionError("missing model")
        if set(result.model) != set(range(1, nvars + 1)):
            raise AssertionError("model is not total")
        if not ls.verify(clauses, result.model):
            raise AssertionError("model fails original CNF")
    else:
        if result.model is not None:
            raise AssertionError("UNSAT result has a model")


def test_deterministic_formulas(summary):
    nvars, clauses = unique_model_formula()
    result = ls.solve(nvars, clauses)
    check_result(nvars, clauses, result, "SAT")
    expected = {1: True, 2: True, 3: True, 4: True, 5: False, 6: True}
    assert result.model == expected
    summary["unique_model"] = {"status": result.status, "method": result.method}

    nvars, clauses = parity_triangle()
    result = ls.solve(nvars, clauses)
    check_result(nvars, clauses, result, "UNSAT")
    summary["parity_triangle"] = {"status": result.status, "method": result.method}

    seed, clauses = regular_obstruction()
    result = ls.solve(12, clauses)
    check_result(12, clauses, result, "SAT")
    assert result.certified and result.method == "certified_seven_new"
    assert result.max_new <= 7 and result.max_total <= 7 * 12
    summary["regular_obstruction"] = {
        "seed": seed,
        "status": result.status,
        "method": result.method,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
    }

    wide_sat = (
        (1, 2, 3, 4, 5, 6, 7, 8),
        (-1,), (-2,), (-3,), (-4,), (-5,), (-6,), (-7,),
        (1, -1, 9), (1, -1, 9),
    )
    result = ls.solve(9, wide_sat)
    check_result(9, wide_sat, result, "SAT")
    assert result.model[8] is True
    wide_unsat = (
        (1, 2, 3, 4, 5, 6, 7, 8),
        (-1,), (-2,), (-3,), (-4,), (-5,), (-6,), (-7,), (-8,),
    )
    result = ls.solve(8, wide_unsat)
    check_result(8, wide_unsat, result, "UNSAT")
    summary["wide_clause_arbitrary_cnf"] = {"sat_case": "SAT", "unsat_case": "UNSAT"}


def test_pigeonhole(summary):
    rows = []
    for holes in (2, 3, 4):
        nvars, clauses = php_exact3(holes)
        started = time.perf_counter()
        result = ls.solve(nvars, clauses)
        elapsed = time.perf_counter() - started
        check_result(nvars, clauses, result, "UNSAT")
        if holes == 4:
            assert result.certified and result.fallback is None
            assert result.stats["relaxed_steps"] > 0
        row = {
            "holes": holes,
            "nvars": nvars,
            "clauses": len(clauses),
            "status": result.status,
            "method": result.method,
            "certified": result.certified,
            "steps": result.steps,
            "max_new": result.max_new,
            "max_total": result.max_total,
            "relaxed_steps": result.stats["relaxed_steps"],
            "fallback": result.fallback,
            "seconds": round(elapsed, 3),
        }
        rows.append(row)
    summary["pigeonhole"] = rows

    nvars, clauses = php_exact3(4)
    auxiliary = 29
    relaxed = tuple(
        clause for clause in clauses
        if all(abs(lit) != auxiliary for lit in clause)
    )
    assert len(clauses) - len(relaxed) == 2
    result = ls.solve(nvars, relaxed)
    check_result(nvars, relaxed, result, "SAT")
    assert result.certified and result.fallback is None
    assert result.stats["relaxed_steps"] > 0
    summary["pigeonhole_relaxed_sat"] = {
        "nvars": nvars,
        "clauses": len(relaxed),
        "status": result.status,
        "method": result.method,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
        "relaxed_steps": result.stats["relaxed_steps"],
        "fallback": result.fallback,
    }


def test_saved_abort_states(summary):
    root = Path(__file__).resolve().parent.parent
    rows = []
    for name, relative, expected in (
        ("php_unsat", "post_cleanup_counterexample_20261228/counterexample.json", "UNSAT"),
        ("php_relaxed_sat", "abort_default_unsat_20261228/sat_abort.json", "SAT"),
    ):
        path = root / relative
        data = json.loads(path.read_text(encoding="utf-8"))
        nvars = int(data["summary"]["nvars"])
        clauses = tuple(tuple(int(lit) for lit in clause) for clause in data["clauses"])
        result = ls.solve(nvars, clauses)
        check_result(nvars, clauses, result, expected)
        assert result.certified and result.fallback is None
        rows.append({
            "case": name,
            "expected": expected,
            "status": result.status,
            "method": result.method,
            "steps": result.steps,
            "max_new": result.max_new,
            "max_total": result.max_total,
            "relaxed_steps": result.stats["relaxed_steps"],
            "fallback": result.fallback,
        })
    summary["saved_abort_states"] = rows


def test_small_random(summary, trials=350):
    rng = random.Random(20261228)
    sat_count = 0
    unsat_count = 0
    certified_count = 0
    fallback_count = 0
    for trial in range(trials):
        nvars = rng.randint(0, 6) if trial % 17 else 0
        if nvars == 0:
            clauses = [] if trial % 2 else [()]
        else:
            clause_count = rng.randint(0, 14)
            clauses = []
            for _ in range(clause_count):
                width = rng.randint(0, min(5, nvars + 1))
                if width == 0:
                    clauses.append(())
                    continue
                chosen = rng.sample(range(1, nvars + 1), min(width, nvars))
                clause = []
                for var in chosen:
                    if rng.random() < 0.15:
                        clause.extend((var, -var))
                    else:
                        clause.append(var if rng.random() < 0.5 else -var)
                clauses.append(tuple(clause))
            if rng.random() < 0.2 and clauses:
                clauses.append(clauses[rng.randrange(len(clauses))])
        clauses = tuple(clauses)
        models = brute_models(clauses, nvars)
        expected = "SAT" if models else "UNSAT"
        result = ls.solve(nvars, clauses)
        check_result(nvars, clauses, result, expected)
        if expected == "SAT":
            sat_count += 1
        else:
            unsat_count += 1
        if result.certified:
            certified_count += 1
        else:
            fallback_count += 1
    summary["small_random_arbitrary_cnf"] = {
        "trials": trials,
        "sat": sat_count,
        "unsat": unsat_count,
        "certified": certified_count,
        "fallback": fallback_count,
    }
    assert fallback_count == 0


def test_exact3_corpus(summary):
    rng = random.Random(20261228)
    rows = {"instances": 0, "SAT": 0, "UNSAT": 0, "certified": 0, "fallback": 0,
            "relaxed_steps": 0, "max_new": 0, "max_total": 0}
    for _ in range(200):
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        models = brute_models(clauses, nvars)
        expected = "SAT" if models else "UNSAT"
        result = ls.solve(nvars, clauses)
        check_result(nvars, clauses, result, expected)
        rows["instances"] += 1
        rows[expected] += 1
        rows["certified" if result.certified else "fallback"] += 1
        rows["relaxed_steps"] += result.stats["relaxed_steps"]
        rows["max_new"] = max(rows["max_new"], result.max_new)
        rows["max_total"] = max(rows["max_total"], result.max_total)
    summary["exact3_corpus"] = rows


def test_dimacs_round_trip(summary):
    nvars, clauses = unique_model_formula()
    text = ls.format_dimacs(nvars, clauses)
    parsed_n, parsed = ls.parse_dimacs(text)
    assert parsed_n == nvars
    assert ls.normalize(parsed) == ls.normalize(clauses)
    result = ls.solve(parsed_n, parsed)
    check_result(parsed_n, parsed, result, "SAT")
    summary["dimacs_round_trip"] = {"status": result.status}


def main():
    summary = {}
    test_deterministic_formulas(summary)
    test_small_random(summary)
    test_exact3_corpus(summary)
    test_pigeonhole(summary)
    test_saved_abort_states(summary)
    test_dimacs_round_trip(summary)
    destination = Path(__file__).with_name("test_results.json")
    destination.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
