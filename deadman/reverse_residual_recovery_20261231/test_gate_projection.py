"""Exhaustively compare each functional gate projection with DP projection."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(HERE)):
    sys.path.insert(0, str(path))

from reverse_sword import ReverseSwordOfOrigin
import lucky_seven as ls


def projection(clauses, variables, target):
    answer = set()
    ordered = sorted(variables)
    for bits in product((False, True), repeat=len(ordered)):
        model = dict(zip(ordered, bits))
        if ls.verify(clauses, model):
            answer.add(tuple(model[var] for var in ordered if var != target))
    return answer


def main():
    rows = []
    kinds = ("and", "or", "xor", "xor3", "mux", "maj")
    for kind in kinds:
        target = 4
        inputs = (2, 3) if kind in {"and", "or", "xor"} else (2, 3, -5)
        solver = ReverseSwordOfOrigin(8, (), gates=[(kind, target, inputs)])
        definition = solver._gate_definition(kind, target, inputs)
        before = tuple(tuple(sorted(c)) for c in definition) + ((4, 6), (-4, 7, 8))
        variables = ls.variables(before)
        expected = projection(before, variables, target)
        raw = solver._gate_elimination(before, target)
        assert raw is not None, kind
        actual = projection(raw.after, variables - {target}, target)
        dp = ls.eliminate(before, target)
        dp_models = projection(dp.after, variables - {target}, target)
        assert actual == expected == dp_models, (
            kind, len(expected), len(actual), len(dp_models),
        )
        rows.append({"gate": kind, "projected_assignments": len(expected), "exact": True})
    output = {"gates": rows, "all_exact": True}
    destination = HERE / "gate_projection_results.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
