"""Test polynomial blocked-clause elimination before bounded safe elimination."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause, verify
from consolidation_validation_20261228.consolidation_validator import Model, satisfying_models
from iterated_elimination_20261228.elimination_bounds import eliminate, iterated_rule
from resolution_certificate_20261228.resolution_certificate import canon_clause


def blocked_literal(clauses: Sequence[Clause], index: int) -> int | None:
    """Return a literal on which the clause is blocked, if one exists."""
    clause = clauses[index]
    rest = clauses[:index] + clauses[index + 1:]
    for literal in clause:
        blocked = True
        for other in rest:
            if -literal not in other:
                continue
            resolvent = canon_clause(
                tuple(lit for lit in clause if lit != literal)
                + tuple(lit for lit in other if lit != -literal)
            )
            if resolvent is not None:
                blocked = False
                break
        if blocked:
            return literal
    return None


def blocked_reduce(
    clauses: Sequence[Clause]
) -> tuple[tuple[Clause, ...], list[tuple[Clause, int]]]:
    residual = tuple(clauses)
    removed: list[tuple[Clause, int]] = []
    changed = True
    while changed:
        changed = False
        for index in range(len(residual)):
            literal = blocked_literal(residual, index)
            if literal is None:
                continue
            removed.append((residual[index], literal))
            residual = residual[:index] + residual[index + 1:]
            changed = True
            break
    return residual, removed


def lift_blocked(model: Model, removed: Sequence[tuple[Clause, int]]) -> Model:
    """Reverse blocked-clause removals, flipping the blocked literal when needed."""
    lifted = dict(model)
    for clause, literal in reversed(removed):
        if verify((clause,), lifted):
            continue
        var = abs(literal)
        lifted[var] = not lifted[var]
        assert lifted[var] == (literal > 0)
        assert verify((clause,), lifted)
    return lifted


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    source = root / "iterated_elimination_20261228" / "results.json"
    data = json.loads(source.read_text(encoding="utf-8"))["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(int(lit) for lit in clause) for clause in data["clauses"])
    reduced, removed = blocked_reduce(original)
    eliminations = [eliminate(reduced, var) for var in range(1, nvars + 1)]
    run = iterated_rule(nvars, reduced)

    original_models = satisfying_models(original, list(range(1, nvars + 1)))
    reduced_models = satisfying_models(reduced, list(range(1, nvars + 1)))
    assert len(original_models) == 22
    assert all(verify(reduced, model) for model in original_models)
    lifted_models = []
    for model in reduced_models:
        candidate = lift_blocked(model, removed)
        if verify(original, candidate):
            lifted_models.append(candidate)
    assert lifted_models
    if run.status == "SAT":
        assert run.model is not None
        original_model = lift_blocked(run.model, removed)
        assert verify(original, original_model)
    else:
        original_model = None

    output = {
        "removed_blocked_clauses": [
            {"clause": clause, "literal": literal} for clause, literal in removed
        ],
        "remaining_clause_count": len(reduced),
        "reduced_clauses": reduced,
        "original_model_count": len(original_models),
        "reduced_model_count": len(reduced_models),
        "liftable_reduced_models": len(lifted_models),
        "first_elimination_new": [step.new_clauses for step in eliminations],
        "minimum_first_new": min(step.new_clauses for step in eliminations),
        "iterated_status": run.status,
        "iterated_reason": run.reason,
        "iterated_steps": run.steps,
        "iterated_max_new": run.max_new,
        "iterated_max_total": run.max_total,
        "iterated_max_width": run.max_width,
        "verified_original_model": original_model,
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"blocked clauses removed: {len(removed)}; remaining={len(reduced)}")
    print(f"models before={len(original_models)}, after={len(reduced_models)}, "
          f"liftable={len(lifted_models)}")
    print(f"first safe-elimination new counts: {output['first_elimination_new']}")
    print(f"minimum first-step new: {output['minimum_first_new']}")
    print(f"iterated bounded elimination: status={run.status}, reason={run.reason}, "
          f"steps={run.steps}, max_new={run.max_new}")
    print(f"wrote {destination.name}")
    print("blocked-clause lifting and any returned original model checked")


if __name__ == "__main__":
    main()
