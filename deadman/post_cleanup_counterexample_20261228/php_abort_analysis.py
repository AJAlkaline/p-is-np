"""Independently enumerate every candidate at the PHP abort state."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import rup_reduce
from iterated_elimination_20261228.elimination_bounds import eliminate
from local_block_rule_20261228.local_block_analysis import variables


def main() -> None:
    source = Path(__file__).with_name("counterexample.json")
    data = json.loads(source.read_text(encoding="utf-8"))
    nvars = int(data["summary"]["nvars"])
    result = data["result"]
    residual = tuple(tuple(clause) for clause in result["residual"])
    remaining = [int(var) for var in result["remaining"]]
    rows = []
    for target in remaining:
        raw = eliminate(residual, target)
        rup, rup_removed = rup_reduce(raw.after)
        rup_new = len(set(rup) - set(residual))
        combined, certificates = combined_reduce(raw.after, nvars)
        combined_new = len(set(combined) - set(residual))
        row = {
            "target": target,
            "raw_new": raw.new_clauses,
            "raw_total": raw.total_after,
            "raw_width": raw.max_width_after,
            "rup_new": rup_new,
            "rup_total": len(rup),
            "rup_removed": len(rup_removed),
            "combined_new": combined_new,
            "combined_total": len(combined),
            "combined_removed": len(certificates),
            "combined_qualifies": combined_new <= 7 and len(combined) <= 7 * nvars,
        }
        rows.append(row)
        print(row, flush=True)
    output = {
        "initial_nvars": nvars,
        "initial_clauses": data["summary"]["clauses"],
        "ground_truth": data["ground_truth"],
        "steps_completed": result["steps"],
        "remaining_variables": remaining,
        "abort_residual_variables": sorted(variables(residual)),
        "abort_residual_clauses": len(residual),
        "abort_residual_width": max((len(clause) for clause in residual), default=0),
        "rows": rows,
        "minimum_raw_new": min(row["raw_new"] for row in rows),
        "minimum_rup_new": min(row["rup_new"] for row in rows),
        "minimum_combined_new": min(row["combined_new"] for row in rows),
        "qualifying_targets": [row["target"] for row in rows if row["combined_qualifies"]],
    }
    assert not output["qualifying_targets"]
    destination = Path(__file__).with_name("abort_analysis.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"abort residual: vars={len(output['abort_residual_variables'])}, "
          f"clauses={output['abort_residual_clauses']}, width={output['abort_residual_width']}", flush=True)
    print(f"minimum new raw={output['minimum_raw_new']}, RUP={output['minimum_rup_new']}, "
          f"combined={output['minimum_combined_new']}; qualifiers={output['qualifying_targets']}", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
