"""Regression-check memory-light initialization against exhaustive SAT."""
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
import lucky_seven as ls
from memory_light_sword import MemoryLightReverseSwordOfOrigin


def brute(nvars, clauses):
    for bits in product((False, True), repeat=nvars):
        model = dict(enumerate(bits, 1))
        if ls.verify(clauses, model):
            return True
    return False


def main():
    rng = random.Random(20261265)
    cases = 100
    for _ in range(cases):
        nvars = rng.randint(1, 6)
        clauses = []
        for _ in range(rng.randint(1, 14)):
            width = rng.randint(1, min(3, nvars))
            variables = rng.sample(range(1, nvars + 1), width)
            clause = tuple(v if rng.random() < 0.5 else -v for v in variables)
            clauses.append(clause)
            if rng.random() < 0.2:
                clauses.append(clause)  # exercise retained duplicate clauses
        expected = brute(nvars, clauses)
        result = MemoryLightReverseSwordOfOrigin(
            nvars, clauses, preprocess="index", global_xor=False,
            residual_anf=False, time_limit=10,
        ).solve()
        assert result.status in {"SAT", "UNSAT"}, result.status
        assert (result.status == "SAT") == expected
        if result.model is not None:
            assert ls.verify(clauses, result.model)
    output = {
        "random_cases": cases,
        "all_verdicts_match_brute_force": True,
        "all_returned_models_verified": True,
        "duplicate_clauses_exercised": True,
    }
    destination = HERE / "memory_light_tests.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
