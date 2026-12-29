"""Independently verify the SAT witness and every candidate at its abort state."""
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
    source = Path(__file__).with_name("sat_abort.json")
    data = json.loads(source.read_text(encoding="utf-8"))
    clauses = tuple(tuple(int(lit) for lit in clause) for clause in data["clauses"])
    model = {int(var): bool(value) for var, value in data["witness"].items()}

    # Deliberately use a standalone evaluator rather than the solver's verifier.
    independent_verification = all(
        any(model[abs(lit)] == (lit > 0) for lit in clause)
        for clause in clauses
    )
    assert independent_verification
    assert all(len(clause) == 3 for clause in clauses)
    assert data["result"]["status"] == "ABORTED"

    nvars = int(data["summary"]["nvars"])
    result = data["result"]
    residual = tuple(tuple(clause) for clause in result["residual"])
    remaining = [int(var) for var in result["remaining"]]
    rows = []
    for target in remaining:
        raw = eliminate(residual, target)
        rup, _ = rup_reduce(raw.after)
        combined, _ = combined_reduce(raw.after, nvars)
        rup_new = len(set(rup) - set(residual))
        combined_new = len(set(combined) - set(residual))
        rows.append({
            "target": target,
            "raw_new": raw.new_clauses,
            "rup_new": rup_new,
            "combined_new": combined_new,
            "combined_total": len(combined),
            "qualifies": combined_new <= 7 and len(combined) <= 7 * nvars,
        })
    qualifiers = [row["target"] for row in rows if row["qualifies"]]
    assert not qualifiers

    output = {
        "ground_truth": "SAT",
        "initial_variables": nvars,
        "initial_exact_3cnf_clauses": len(clauses),
        "independent_witness_verification": independent_verification,
        "solver_status": result["status"],
        "steps_completed": result["steps"],
        "remaining_variable_count": len(remaining),
        "abort_residual_variables": sorted(variables(residual)),
        "abort_residual_clauses": len(residual),
        "abort_residual_width": max((len(clause) for clause in residual), default=0),
        "minimum_raw_new": min(row["raw_new"] for row in rows),
        "minimum_rup_new": min(row["rup_new"] for row in rows),
        "minimum_combined_new": min(row["combined_new"] for row in rows),
        "qualifying_targets": qualifiers,
        "rows": rows,
        "false_unsat_if_aborted_is_defaulted_to_unsat": True,
    }
    destination = Path(__file__).with_name("sat_abort_analysis.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"independent SAT witness: {independent_verification}; exact-3CNF clauses={len(clauses)}")
    print(
        f"ABORT after {result['steps']} steps; remaining={len(remaining)}; "
        f"minimum new raw/RUP/combined={output['minimum_raw_new']}/"
        f"{output['minimum_rup_new']}/{output['minimum_combined_new']}; "
        f"qualifiers={qualifiers}"
    )
    print("default ABORTED -> UNSAT would be a false UNSAT verdict")
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
