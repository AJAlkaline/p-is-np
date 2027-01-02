"""Brute-force regression for lightweight large-circuit preprocessing."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(HERE)):
    sys.path.insert(0, str(path))

from reverse_sword import ReverseSwordOfOrigin
import lucky_seven as ls


def brute(nvars, clauses):
    for bits in product((False, True), repeat=nvars):
        model = dict(enumerate(bits, 1))
        if ls.verify(clauses, model):
            return True
    return False


def main():
    rng = random.Random(912731)
    for trial in range(500):
        nvars = rng.randint(1, 7)
        clauses = []
        for _ in range(rng.randint(1, 18)):
            width = rng.randint(1, min(4, nvars))
            variables = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(v if rng.random() < 0.5 else -v for v in variables))
        expected = brute(nvars, clauses)
        solver = ReverseSwordOfOrigin(
            nvars, tuple(clauses), preprocess="light", global_xor=False,
            branch_clause_limit=1, time_limit=30,
        )
        result = solver.solve()
        assert result.status in {"SAT", "UNSAT"}, (trial, result.status)
        assert (result.status == "SAT") == expected, (trial, expected, result.status)
        if result.status == "SAT":
            assert ls.verify(clauses, result.model)
        indexed = ReverseSwordOfOrigin(
            nvars, tuple(clauses), preprocess="index", global_xor=False,
            residual_anf=False, elimination_rup=False,
            branch_clause_limit=1, time_limit=30,
        ).solve()
        assert indexed.status in {"SAT", "UNSAT"}, (trial, indexed.status)
        assert (indexed.status == "SAT") == expected, (trial, expected, indexed.status)
        if indexed.status == "SAT":
            assert ls.verify(clauses, indexed.model)
    output = {
        "random_trials_per_mode": 500,
        "preprocess_modes": ["light", "index"],
        "global_xor": False,
        "index_residual_anf": False,
        "all_verdicts_match_brute_force": True,
        "all_models_verified": True,
    }
    destination = HERE / "light_test_results.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
