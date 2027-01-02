"""Run the original Sword validation cases against the reverse subclass."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SWORD = ROOT / "sword_of_origin"
sys.path.insert(0, str(SWORD))

import test_sword_of_origin as cases
from reverse_sword import ReverseSwordOfOrigin


def solve(nvars, clauses, local_check_budget=None):
    return ReverseSwordOfOrigin(
        nvars, clauses, local_check_budget=local_check_budget,
        branch_clause_limit=5000, time_limit=120.0,
    ).solve()


def main() -> None:
    cases.so.solve_sword_of_origin = solve
    rows = []
    cases.test_random(rows, trials=500)
    cases.test_deterministic(rows)
    cases.test_binary_equivalences(rows)
    cases.test_xor(rows)
    destination = HERE / "test_results.json"
    destination.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print(json.dumps(rows, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
