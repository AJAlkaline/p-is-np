"""Validation for the recursive-prefix greedy-2SAT lucky-seven variation."""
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
import lucky_seven_prefix as lp
import test_lucky_seven as t


def brute_models(clauses, nvars):
    models = []
    for bits in product((False, True), repeat=nvars):
        model = {var: bits[var - 1] for var in range(1, nvars + 1)}
        if ls.verify(clauses, model):
            models.append(model)
    return models


def gf2_consistent(nvars, edges, clauses):
    equations = {}
    for edge in edges:
        key = tuple(sorted(edge))
        for clause in clauses:
            if tuple(sorted(abs(lit) for lit in clause)) == key:
                bits = [1 if lit < 0 else 0 for lit in clause]
                parity = 1 ^ (sum(bits) % 2)
                equations[key] = (
                    sum(1 << (var - 1) for var in key),
                    parity,
                )
                break
    basis = {}
    for mask, rhs in equations.values():
        while mask:
            pivot = mask.bit_length() - 1
            if pivot in basis:
                bm, br = basis[pivot]
                mask ^= bm
                rhs ^= br
            else:
                basis[pivot] = (mask, rhs)
                break
        else:
            if rhs:
                return False
    return True


def check(nvars, clauses, result, expected_status):
    if result.status != expected_status:
        raise AssertionError(("status mismatch", result.status, expected_status))
    initial = len(lp.normalize_residual(clauses))
    if result.max_residual_clauses > max(7 * nvars, initial):
        raise AssertionError(("clause bound exceeded", result.max_residual_clauses))
    if result.max_residual_clauses > initial:
        raise AssertionError(("prefix residual grew", result.max_residual_clauses, initial))
    if result.status == "SAT":
        if result.model is None or set(result.model) != set(range(1, nvars + 1)):
            raise AssertionError("model not total")
        if not ls.verify(clauses, result.model):
            raise AssertionError("model failed original CNF")


def test_deterministic(summary):
    nvars, clauses = t.unique_model_formula()
    result = lp.solve_prefix(nvars, clauses)
    check(nvars, clauses, result, "SAT")
    summary["unique_model"] = {
        "status": result.status, "states": result.states,
        "branches": result.branch_nodes,
    }

    nvars, clauses = t.parity_triangle()
    result = lp.solve_prefix(nvars, clauses)
    check(nvars, clauses, result, "UNSAT")
    summary["parity_triangle"] = {
        "status": result.status, "states": result.states,
        "branches": result.branch_nodes,
    }

    data = json.loads(
        (Path(__file__).resolve().parent.parent
         / "iterated_elimination_20261228" / "results.json").read_text()
    )["regular_obstruction"]
    clauses = tuple(tuple(clause) for clause in data["clauses"])
    result = lp.solve_prefix(12, clauses)
    check(12, clauses, result, "SAT")
    summary["regular_obstruction"] = {
        "status": result.status, "states": result.states,
        "branches": result.branch_nodes, "max_clauses": result.max_residual_clauses,
    }

    for k in (4, 8, 12):
        clauses = tuple((3 * i + 1, 3 * i + 2, 3 * i + 3) for i in range(k))
        result = lp.solve_prefix(3 * k, clauses)
        check(3 * k, clauses, result, "SAT")
        if result.states > 4 * k + 5:
            raise AssertionError(("greedy selector failed G_k", k, result.states))
        summary[f"G_{k}"] = {"status": result.status, "states": result.states}

    wide_sat = (
        (1, 2, 3, 4, 5, 6, 7, 8),
        (-1,), (-2,), (-3,), (-4,), (-5,), (-6,), (-7,),
    )
    result = lp.solve_prefix(8, wide_sat)
    check(8, wide_sat, result, "SAT")
    summary["wide_sat"] = {"status": result.status}


def test_pigeonhole(summary):
    rows = []
    for holes in (2, 3, 4):
        nvars, clauses = t.php_exact3(holes)
        started = time.perf_counter()
        result = lp.solve_prefix(nvars, clauses, local_check_budget=20000)
        elapsed = time.perf_counter() - started
        check(nvars, clauses, result, "UNSAT")
        rows.append({
            "holes": holes, "nvars": nvars, "clauses": len(clauses),
            "status": result.status, "states": result.states,
            "memo_hits": result.memo_hits, "branches": result.branch_nodes,
            "max_clauses": result.max_residual_clauses,
            "seconds": round(elapsed, 3),
        })
    summary["pigeonhole"] = rows

    nvars, clauses = t.php_exact3(4)
    relaxed = tuple(
        clause for clause in clauses if all(abs(lit) != 29 for lit in clause)
    )
    result = lp.solve_prefix(nvars, relaxed, local_check_budget=20000)
    check(nvars, relaxed, result, "SAT")
    summary["pigeonhole_relaxed"] = {
        "status": result.status, "states": result.states,
        "branches": result.branch_nodes, "max_clauses": result.max_residual_clauses,
    }


def test_seven_n_xor(summary):
    from seven_n_counterexample import build_counterexample

    rows = []
    for n in (28, 32):
        clauses, edges = build_counterexample(n)
        expected = "SAT" if gf2_consistent(n, edges, clauses) else "UNSAT"
        started = time.perf_counter()
        result = lp.solve_prefix(n, clauses, local_check_budget=20000)
        elapsed = time.perf_counter() - started
        check(n, clauses, result, expected)
        assert result.max_residual_clauses == 7 * n
        rows.append({
            "n": n, "clauses": 7 * n, "status": result.status,
            "states": result.states, "memo_hits": result.memo_hits,
            "branches": result.branch_nodes,
            "max_clauses": result.max_residual_clauses,
            "seconds": round(elapsed, 3),
        })
    summary["seven_n_xor"] = rows


def test_small_random(summary, trials=250):
    rng = random.Random(20261228)
    sat = unsat = 0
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
        clauses = tuple(clauses)
        expected = "SAT" if brute_models(clauses, nvars) else "UNSAT"
        result = lp.solve_prefix(nvars, clauses)
        check(nvars, clauses, result, expected)
        if expected == "SAT":
            sat += 1
        else:
            unsat += 1
    summary["small_random_arbitrary_cnf"] = {
        "trials": trials, "sat": sat, "unsat": unsat,
    }


def main():
    summary = {}
    test_deterministic(summary)
    test_small_random(summary)
    test_pigeonhole(summary)
    test_seven_n_xor(summary)
    destination = Path(__file__).with_name("test_lucky_seven_prefix_results.json")
    destination.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
