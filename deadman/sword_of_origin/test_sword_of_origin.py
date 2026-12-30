"""Validation suite for the sword_of_origin solver."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from itertools import combinations, product
import json
from pathlib import Path
import random
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sword_of_origin as so
import lucky_seven as ls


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


def xor3_clauses(a, b, c, parity):
    return [
        tuple(var if bit == 0 else -var for var, bit in zip((a, b, c), bits))
        for bits in product((0, 1), repeat=3)
        if (bits[0] ^ bits[1] ^ bits[2]) != parity
    ]


def test_random(rows, trials=500):
    rng = random.Random(20261228)
    for trial in range(trials):
        nvars = rng.randint(0, 6) if trial % 19 else 0
        if nvars == 0:
            clauses = [] if trial % 2 else [()]
        else:
            clauses = []
            for _ in range(rng.randint(0, 14)):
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
        result = so.solve_sword_of_origin(nvars, clauses)
        if result.status != expected:
            raise AssertionError(("random mismatch", trial, nvars, clauses,
                                  result.status, expected))
        if expected == "SAT":
            assert result.model is not None and ls.verify(clauses, result.model)
    rows.append({"name": "random_small", "trials": trials})


def test_deterministic(rows):
    nvars, clauses = 6, (
        (-1, -5, -6), (2, -3, -5), (-3, 4, -6), (3, -4, 5),
        (3, 4, 5), (-1, 5, 6), (1, 2, 5), (1, 3, -5),
        (1, -3, 6), (2, -3, 5), (2, 4, -5), (-2, 3, 4),
        (1, 4, -5), (-2, -5, 6), (-4, 5, 6), (-1, 2, 6),
        (1, 4, 6), (3, 4, -6), (1, -2, -6),
    )
    result = so.solve_sword_of_origin(nvars, clauses)
    assert result.status == "SAT" and ls.verify(clauses, result.model)
    rows.append({"name": "unique_model", "status": result.status})

    base = ((1, 2), (-1, -2), (2, 3), (-2, -3), (3, 1), (-3, -1))
    parity = []
    fresh = 4
    for clause in base:
        parity.append((*clause, fresh))
        parity.append((*clause, -fresh))
        fresh += 1
    result = so.solve_sword_of_origin(fresh - 1, tuple(parity))
    assert result.status == "UNSAT"
    rows.append({"name": "parity_triangle", "status": result.status})

    data = json.loads(
        (Path(__file__).resolve().parent.parent
         / "iterated_elimination_20261228" / "results.json").read_text()
    )["regular_obstruction"]
    clauses = tuple(tuple(c) for c in data["clauses"])
    result = so.solve_sword_of_origin(12, clauses)
    assert result.status == "SAT" and ls.verify(clauses, result.model)
    rows.append({"name": "regular_obstruction_12", "status": result.status})

    for k in (4, 8, 12):
        clauses = tuple((3 * i + 1, 3 * i + 2, 3 * i + 3) for i in range(k))
        result = so.solve_sword_of_origin(3 * k, clauses)
        assert result.status == "SAT" and ls.verify(clauses, result.model)
        rows.append({"name": f"G_{k}", "status": result.status})

    for n in (4, 6, 8, 10):
        clauses = tuple(combinations(range(1, n + 1), 3))
        result = so.solve_sword_of_origin(n, clauses)
        assert result.status == "SAT" and ls.verify(clauses, result.model)
        rows.append({"name": f"F_n_{n}", "status": result.status})

    for holes in (2, 3, 4):
        nvars, clauses = php_exact3(holes)
        result = so.solve_sword_of_origin(nvars, clauses)
        assert result.status == "UNSAT"
        rows.append({"name": f"PHP_{holes+1}_{holes}", "status": result.status})

    nvars, clauses = php_exact3(4)
    relaxed = tuple(c for c in clauses if all(abs(l) != 29 for l in c))
    result = so.solve_sword_of_origin(nvars, relaxed)
    assert result.status == "SAT" and ls.verify(relaxed, result.model)
    rows.append({"name": "PHP_5_4_relaxed", "status": result.status})


def test_binary_equivalences(rows):
    rng = random.Random(9)
    for trial in range(100):
        nvars = rng.randint(3, 7)
        clauses = []
        for var in range(1, nvars):
            other = var + 1
            opposite = rng.random() < 0.5
            clauses.extend(((-var, other if not opposite else -other),
                            (var, -other if not opposite else other)))
        for _ in range(rng.randint(1, 8)):
            width = rng.randint(1, min(3, nvars))
            chosen = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(v if rng.random() < 0.5 else -v for v in chosen))
        clauses = tuple(clauses)
        expected = "SAT" if brute_sat(clauses, nvars) else "UNSAT"
        result = so.solve_sword_of_origin(nvars, clauses)
        assert result.status == expected, (trial, clauses, result.status, expected)
        if expected == "SAT":
            assert ls.verify(clauses, result.model)
    rows.append({"name": "binary_equivalences", "trials": 100})


def test_xor(rows):
    for n in (28, 32):
        clauses = []
        rng = random.Random(1000 + n)
        gates = 7 * n // 4
        edges = []
        used_pairs = set()
        # reuse the standard linear-XOR constructor via the sibling test helper
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lucky_seven"))
        from seven_n_counterexample import build_counterexample
        clauses, _ = build_counterexample(n)
        result = so.solve_sword_of_origin(n, clauses)
        assert result.status == "UNSAT"
        rows.append({"name": f"xor_{n}", "status": result.status,
                     "xor_groups": result.stats.xor_groups})


def main():
    rows = []
    test_random(rows)
    test_deterministic(rows)
    test_binary_equivalences(rows)
    test_xor(rows)
    destination = Path(__file__).with_name("test_results.json")
    destination.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2))
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
