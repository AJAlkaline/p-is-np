"""Force recursive branching and compare reverse Sword with brute force."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sword_of_origin"))

from reverse_sword import ReverseSwordOfOrigin
from test_sword_of_origin import php_exact3
import lucky_seven as ls


def brute(nvars, clauses):
    for bits in product((False, True), repeat=nvars):
        model = {var: bits[var - 1] for var in range(1, nvars + 1)}
        if ls.verify(clauses, model):
            return True
    return False


def main():
    rng = random.Random(20261231)
    total_branches = 0
    for trial in range(500):
        nvars = rng.randint(1, 7)
        clauses = []
        for _ in range(rng.randint(1, 18)):
            width = rng.randint(1, min(4, nvars))
            vertices = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(v if rng.random() < 0.5 else -v for v in vertices))
        expected = brute(nvars, clauses)
        solver = ReverseSwordOfOrigin(
            nvars, tuple(clauses), branch_clause_limit=1,
            max_branch_depth=64, time_limit=30.0,
        )
        result = solver.solve()
        if result.status not in {"SAT", "UNSAT"}:
            print("ABORT DEBUG", trial, nvars, clauses, result.status, solver.shared,
                  "steps", result.steps, "pending", getattr(solver, "pending_total", None),
                  "remaining", len(getattr(solver, "remaining", [])),
                  "residual", len(getattr(solver, "residual", [])), flush=True)
        assert result.status in {"SAT", "UNSAT"}, (trial, result.status)
        assert (result.status == "SAT") == expected, (trial, expected, result.status)
        if result.status == "SAT":
            assert ls.verify(clauses, result.model)
        total_branches += solver.shared["branches"]
    nvars, clauses = php_exact3(4)
    relaxed = tuple(c for c in clauses if all(abs(l) != 29 for l in c))
    solver = ReverseSwordOfOrigin(nvars, relaxed, branch_clause_limit=1, time_limit=30)
    result = solver.solve()
    assert result.status == "SAT" and ls.verify(relaxed, result.model)
    total_branches += solver.shared["branches"]
    output = {"random_trials": 500, "relaxed_php": "SAT", "forced_branches": total_branches}
    destination = HERE / "recursive_test_results.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
