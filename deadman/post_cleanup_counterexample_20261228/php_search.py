"""Test exact-3CNF pigeonhole encodings against the post-cleanup solver."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause
from post_cleanup_counterexample_20261228.counterexample_search import solve


def php_exact3(holes: int) -> tuple[int, tuple[Clause, ...]]:
    """Encode an injection from holes+1 pigeons into holes, which is impossible."""
    pigeons = holes + 1
    next_var = pigeons * holes + 1
    clauses: list[Clause] = []

    def x(pigeon: int, hole: int) -> int:
        return (pigeon - 1) * holes + hole

    def binary(a: int, b: int) -> None:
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


def main() -> None:
    results = []
    for holes in (2, 3, 4):
        nvars, clauses = php_exact3(holes)
        print(f"PHP holes={holes}: vars={nvars}, clauses={len(clauses)}", flush=True)
        result = solve(nvars, clauses)
        summary = {
            "holes": holes, "nvars": nvars, "clauses": len(clauses),
            "status": result["status"], "steps": result.get("steps"),
            "max_new": result.get("max_new"), "max_total": result.get("max_total"),
        }
        results.append(summary)
        print(summary, flush=True)
        if result["status"] == "ABORTED":
            output = {
                "summary": summary,
                "ground_truth": "UNSAT by pigeonhole principle",
                "clauses": clauses,
                "result": result,
            }
            destination = Path(__file__).with_name("counterexample.json")
            destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
            print(f"COUNTEREXAMPLE: {destination}", flush=True)
            return
        if result["status"] != "UNSAT":
            raise AssertionError(("wrong PHP verdict", result["status"]))
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"no PHP counterexample through tested sizes; wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
