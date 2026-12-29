"""Diagnostic full run using exact (exponential) redundancy at every step."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clause_parity_20261228.clause_parity import redundancy_reduction
from iterated_elimination_20261228.elimination_bounds import eliminate, lift_history
from local_block_rule_20261228.local_block_analysis import verify


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    source = root / "iterated_elimination_20261228" / "results.json"
    data = json.loads(source.read_text(encoding="utf-8"))["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(int(lit) for lit in clause) for clause in data["clauses"])
    residual = original
    remaining = list(range(1, nvars + 1))
    history = []
    removed_total = 0
    new_counts = []
    totals = [len(residual)]
    while remaining:
        residual, removed, _model_counts = redundancy_reduction(residual, nvars)
        removed_total += len(removed)
        candidates = []
        for target in remaining:
            step = eliminate(residual, target)
            if step.new_clauses <= 7 and step.total_after <= 7 * nvars:
                candidates.append(step)
        if not candidates:
            result = {
                "status": "ABORTED", "steps": len(history), "removed": removed_total,
                "new_counts": new_counts, "totals": totals,
            }
            break
        step = min(candidates, key=lambda item: (
            item.new_clauses, item.total_after, item.max_width_after, item.target
        ))
        history.append(step)
        remaining.remove(step.target)
        residual = step.after
        new_counts.append(step.new_clauses)
        totals.append(step.total_after)
    else:
        assert not any(len(clause) == 0 for clause in residual)
        model = lift_history(history)
        assert model is not None and verify(original, model)
        result = {
            "status": "SAT", "steps": len(history), "removed": removed_total,
            "new_counts": new_counts, "totals": totals, "model": model,
        }
    destination = Path(__file__).with_name("exact_run_results.json")
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result)
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
