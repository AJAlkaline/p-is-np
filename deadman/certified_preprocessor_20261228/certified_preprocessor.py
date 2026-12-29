"""Combine RUP and width-3 resolution for sound redundancy preprocessing."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clause_parity_20261228.clause_parity import rup_conflict
from consolidation_validation_20261228.consolidation_validator import satisfying_models
from iterated_elimination_20261228.elimination_bounds import eliminate, iterated_rule
from local_block_rule_20261228.local_block_analysis import Clause, verify
from resolution_certificate_20261228.resolution_certificate import (
    resolution_closure,
    target_witness,
    verify_closure,
)
from targeted_redundancy_20261228.targeted_certificate import proof_ancestors


def combined_reduce(
    clauses: Sequence[Clause], nvars: int
) -> tuple[tuple[Clause, ...], list[dict[str, object]]]:
    residual = tuple(clauses)
    certificates: list[dict[str, object]] = []
    changed = True
    while changed:
        changed = False
        for index, clause in enumerate(residual):
            rest = residual[:index] + residual[index + 1:]
            if rup_conflict(rest, [-lit for lit in clause]):
                certificates.append({"clause": clause, "method": "RUP"})
                residual = rest
                changed = True
                break
            closure = resolution_closure(rest, 20000, 3)
            assert verify_closure(closure)
            witness = target_witness(closure, clause)
            if witness is None:
                continue
            certificates.append({
                "clause": clause,
                "method": "width-3 resolution",
                "closure_derivations": len(closure.derivations),
                "closure_budget_exhausted": closure.budget_exhausted,
                "proof_derived_clauses": len(proof_ancestors(closure, witness)),
                "witness_clause": closure.clauses[witness],
            })
            residual = rest
            changed = True
            break
    return residual, certificates


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data = json.loads((root / "iterated_elimination_20261228" / "results.json").read_text())["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(clause) for clause in data["clauses"])
    reduced, certificates = combined_reduce(original, nvars)
    original_models = satisfying_models(original, list(range(1, nvars + 1)))
    reduced_models = satisfying_models(reduced, list(range(1, nvars + 1)))
    assert {
        tuple(model[var] for var in range(1, nvars + 1)) for model in original_models
    } == {
        tuple(model[var] for var in range(1, nvars + 1)) for model in reduced_models
    }
    eliminations = [eliminate(reduced, var) for var in range(1, nvars + 1)]
    run = iterated_rule(nvars, reduced)
    if run.status == "SAT":
        assert run.model is not None and verify(original, run.model)
    output = {
        "certificates": certificates,
        "remaining_clauses": len(reduced),
        "reduced_clauses": reduced,
        "models_before": len(original_models),
        "models_after": len(reduced_models),
        "first_elimination_new": [step.new_clauses for step in eliminations],
        "minimum_first_new": min(step.new_clauses for step in eliminations),
        "iterated_status": run.status,
        "iterated_reason": run.reason,
        "iterated_steps": run.steps,
        "iterated_max_new": run.max_new,
        "iterated_max_total": run.max_total,
        "iterated_max_width": run.max_width,
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"certified removals: {certificates}", flush=True)
    print(f"remaining={len(reduced)}, models={len(reduced_models)}, "
          f"minimum_first_new={output['minimum_first_new']}", flush=True)
    print(f"iterated status={run.status}, steps={run.steps}, reason={run.reason}", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
