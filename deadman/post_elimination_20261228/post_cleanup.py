"""Test whether post-elimination redundancy cleanup produces a seven-new second step."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import redundancy_reduction
from consolidation_validation_20261228.consolidation_validator import satisfying_models
from iterated_elimination_20261228.elimination_bounds import eliminate
from local_block_rule_20261228.local_block_analysis import variables


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data = json.loads((root / "iterated_elimination_20261228" / "results.json").read_text())["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(clause) for clause in data["clauses"])
    initial, _ = combined_reduce(original, nvars)
    first = eliminate(initial, 3)
    second, _ = combined_reduce(first.after, nvars)
    remaining = [var for var in range(1, nvars + 1) if var != 3]
    rows = []
    for target in remaining:
        raw = eliminate(second, target)
        active = sorted(variables(raw.after))
        exact, removed, _counts = redundancy_reduction(raw.after, nvars)
        exact_models = satisfying_models(exact, active)
        raw_models = satisfying_models(raw.after, active)
        assert {
            tuple(model[var] for var in active) for model in exact_models
        } == {
            tuple(model[var] for var in active) for model in raw_models
        }
        exact_new = len(set(exact) - set(second))
        row = {
            "target": target,
            "raw_new": raw.new_clauses,
            "raw_total": raw.total_after,
            "exact_removed": removed,
            "exact_new": exact_new,
            "exact_total": len(exact),
            "exact_qualifies": exact_new <= 7 and len(exact) <= 7 * nvars,
        }
        if row["exact_qualifies"]:
            certified, certificates = combined_reduce(raw.after, nvars)
            certified_new = len(set(certified) - set(second))
            certified_models = satisfying_models(certified, active)
            assert {
                tuple(model[var] for var in active) for model in certified_models
            } == {
                tuple(model[var] for var in active) for model in raw_models
            }
            row.update({
                "certificates": certificates,
                "certified_new": certified_new,
                "certified_total": len(certified),
                "certified_qualifies": certified_new <= 7 and len(certified) <= 7 * nvars,
            })
        rows.append(row)
        print(row, flush=True)
    output = {
        "second_clause_count": len(second),
        "rows": rows,
        "minimum_exact_new": min(row["exact_new"] for row in rows),
        "exact_qualifying_targets": [row["target"] for row in rows if row["exact_qualifies"]],
        "certified_qualifying_targets": [row["target"] for row in rows if row.get("certified_qualifies")],
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"minimum exact post-cleanup new={output['minimum_exact_new']}; "
          f"exact qualifiers={output['exact_qualifying_targets']}; "
          f"certified qualifiers={output['certified_qualifying_targets']}", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
