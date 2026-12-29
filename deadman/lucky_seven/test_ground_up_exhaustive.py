"""Exhaustive and scaling tests for lucky_seven_ground_up."""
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
import lucky_seven_ground_up as gu


def brute_sat(clauses, nvars):
    for bits in product((False, True), repeat=nvars):
        model = {var: bits[var - 1] for var in range(1, nvars + 1)}
        if ls.verify(clauses, model):
            return True
    return False


def random_exact3(nvars, count, rng):
    pool = [
        tuple(var if sign else -var for var, sign in zip(vertices, signs))
        for vertices in combinations(range(1, nvars + 1), 3)
        for signs in product((False, True), repeat=3)
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


def record(name, nvars, clauses, expected=None, timeout=None):
    started = time.perf_counter()
    result = gu.solve_ground_up(nvars, clauses)
    elapsed = time.perf_counter() - started
    if expected is not None and result.status != expected:
        raise AssertionError((name, result.status, expected))
    if result.status == "SAT":
        assert result.model is not None
        assert set(result.model) == set(range(1, nvars + 1))
        assert ls.verify(clauses, result.model), name
    row = {
        "name": name,
        "nvars": nvars,
        "clauses": len(clauses),
        "status": result.status,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
        "total_limit": result.total_limit,
        "max_residual": result.stats.max_residual_clauses,
        "max_boundary": result.stats.max_boundary_variables,
        "eliminations": result.stats.eliminations,
        "assignments": result.stats.assignments,
        "local_checks": result.stats.local_checks,
        "local_budget_exhausted": result.stats.local_budget_exhausted,
        "relaxed_eliminations": result.stats.relaxed_eliminations,
        "seconds": round(elapsed, 4),
    }
    return row


def test_small_random(rows, trials=600):
    rng = random.Random(20261228)
    for trial in range(trials):
        nvars = rng.randint(0, 6) if trial % 19 else 0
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
            if rng.random() < 0.15 and clauses:
                clauses.append(clauses[rng.randrange(len(clauses))])
        clauses = tuple(clauses)
        expected = "SAT" if brute_sat(clauses, nvars) else "UNSAT"
        result = gu.solve_ground_up(nvars, clauses)
        if result.status != expected:
            raise AssertionError(("small random mismatch", trial, nvars, clauses,
                                  result.status, expected))
        if expected == "SAT":
            assert ls.verify(clauses, result.model)
    rows.append({"name": "small_random_600", "trials": trials})


def test_exact3_corpus(rows):
    rng = random.Random(20261228)
    max_total = max_residual = 0
    for _ in range(200):
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        expected = "SAT" if brute_sat(clauses, nvars) else "UNSAT"
        result = gu.solve_ground_up(nvars, clauses)
        if result.status != expected:
            raise AssertionError(("corpus mismatch", nvars, clauses, result.status, expected))
        if expected == "SAT":
            assert ls.verify(clauses, result.model)
        max_total = max(max_total, result.max_total)
        max_residual = max(max_residual, result.stats.max_residual_clauses)
    rows.append({
        "name": "exact3_corpus_200",
        "max_total": max_total,
        "max_residual": max_residual,
    })


def test_deterministic(rows):
    nvars, clauses = 6, (
        (-1, -5, -6), (2, -3, -5), (-3, 4, -6), (3, -4, 5),
        (3, 4, 5), (-1, 5, 6), (1, 2, 5), (1, 3, -5),
        (1, -3, 6), (2, -3, 5), (2, 4, -5), (-2, 3, 4),
        (1, 4, -5), (-2, -5, 6), (-4, 5, 6), (-1, 2, 6),
        (1, 4, 6), (3, 4, -6), (1, -2, -6),
    )
    rows.append(record("unique_model", nvars, clauses, "SAT"))

    base = ((1, 2), (-1, -2), (2, 3), (-2, -3), (3, 1), (-3, -1))
    parity = []
    fresh = 4
    for clause in base:
        parity.append((*clause, fresh))
        parity.append((*clause, -fresh))
        fresh += 1
    rows.append(record("parity_triangle", fresh - 1, tuple(parity), "UNSAT"))

    data = json.loads(
        (Path(__file__).resolve().parent.parent
         / "iterated_elimination_20261228" / "results.json").read_text()
    )["regular_obstruction"]
    clauses = tuple(tuple(c) for c in data["clauses"])
    rows.append(record("regular_obstruction_12", 12, clauses, "SAT"))

    for k in (4, 8, 12):
        clauses = tuple((3 * i + 1, 3 * i + 2, 3 * i + 3) for i in range(k))
        rows.append(record(f"G_{k}", 3 * k, clauses, "SAT"))

    for n in (4, 6, 8, 10):
        clauses = tuple(combinations(range(1, n + 1), 3))
        rows.append(record(f"F_n_{n}", n, clauses, "SAT"))

    for k in (2, 4, 8, 12):
        clauses = []
        for i in range(1, k + 1):
            clauses.extend([
                (i, k + 1, k + 2),
                (i, k + 1, -(k + 2)),
                (i, -(k + 1), k + 2),
                (i, -(k + 1), -(k + 2)),
            ])
        rows.append(record(f"H_{k}", k + 2, tuple(clauses), "SAT"))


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


def test_pigeonhole(rows):
    for holes in (2, 3, 4):
        nvars, clauses = php_exact3(holes)
        rows.append(record(f"PHP_{holes+1}_{holes}", nvars, clauses, "UNSAT"))
    nvars, clauses = php_exact3(4)
    relaxed = tuple(c for c in clauses if all(abs(l) != 29 for l in c))
    rows.append(record("PHP_5_4_relaxed", nvars, relaxed, "SAT"))


def test_scaling(rows):
    rng = random.Random(777)
    for n in (10, 20, 30, 40):
        clauses = random_exact3(n, int(4.26 * n), rng)
        rows.append(record(f"random_3sat_4.26n_n{n}", n, clauses))

    for n in (20, 40, 80):
        clauses = tuple((i, i + 1, i + 2) for i in range(1, n - 1))
        rows.append(record(f"chain_n{n}", n, clauses, "SAT"))

    planted_rng = random.Random(888)
    for n in (10, 20, 30):
        pool = [
            tuple(var if sign else -var for var, sign in zip(vertices, signs))
            for vertices in combinations(range(1, n + 1), 3)
            for signs in product((False, True), repeat=3)
            if any(signs)
        ]
        clauses = tuple(planted_rng.sample(pool, 3 * n))
        rows.append(record(f"planted_3n_n{n}", n, clauses, "SAT"))


def main():
    rows = []
    test_small_random(rows)
    print("small random done", flush=True)
    test_exact3_corpus(rows)
    print("corpus done", flush=True)
    test_deterministic(rows)
    print("deterministic done", flush=True)
    test_pigeonhole(rows)
    print("pigeonhole done", flush=True)
    test_scaling(rows)
    print("scaling done", flush=True)
    for row in rows:
        print(json.dumps(row), flush=True)
    destination = Path(__file__).with_name("test_ground_up_exhaustive_results.json")
    destination.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
