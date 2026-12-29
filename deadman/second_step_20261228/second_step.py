"""Analyze the residual after the certified six-new first elimination."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import combinations
import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from blocked_clause_20261228.blocked_clause import blocked_reduce
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import gf2_rank
from consolidation_validation_20261228.consolidation_validator import Model, satisfying_models
from functional_obstruction_20261228.functional_definitions import (
    FunctionDefinition,
    semantic_definition,
    substitute_definition,
)
from iterated_elimination_20261228.elimination_bounds import eliminate
from local_block_rule_20261228.local_block_analysis import Clause, variables, verify


def assignment_mask(model: Model, active: Sequence[int]) -> int:
    return sum(int(model[var]) << index for index, var in enumerate(active))


def affine_summary(models: Sequence[Model], active: Sequence[int]) -> dict[str, object]:
    augmented = [
        assignment_mask(model, active) | (1 << len(active)) for model in models
    ]
    rank = gf2_rank(augmented)
    relations = []
    for coefficients in range(1, 1 << (len(active) + 1)):
        if all((row & coefficients).bit_count() % 2 == 0 for row in augmented):
            support = [
                var for index, var in enumerate(active)
                if coefficients & (1 << index)
            ]
            relations.append({
                "support": support,
                "constant": bool(coefficients & (1 << len(active))),
            })
    return {
        "active_variables": len(active),
        "model_count": len(models),
        "augmented_rank": rank,
        "full_rank": len(active) + 1,
        "relations": relations,
    }


def verify_function_substitution(
    clauses: tuple[Clause, ...],
    rewritten: tuple[Clause, ...],
    definition: FunctionDefinition,
    models: Sequence[Model],
    active: Sequence[int],
) -> None:
    remaining = [var for var in active if var != definition.target]
    transformed_models = satisfying_models(rewritten, remaining)
    projected = [
        {var: value for var, value in model.items() if var != definition.target}
        for model in models
    ]
    assert all(model in transformed_models for model in projected)
    for model in transformed_models:
        lifted = dict(model)
        lifted[definition.target] = definition.evaluate(model)
        assert verify(clauses, lifted)


def measure_functions(
    clauses: tuple[Clause, ...], models: Sequence[Model], active: Sequence[int], arity: int
) -> dict[str, object]:
    count = qualifying = 0
    best_key = None
    best_definition = None
    best_residual = None
    for target in active:
        for sources in combinations([var for var in active if var != target], arity):
            table = semantic_definition(models, target, sources)
            if table is None:
                continue
            count += 1
            definition = FunctionDefinition(target, sources, table, ())
            rewritten = substitute_definition(clauses, definition)
            new = len(set(rewritten) - set(clauses))
            total = len(rewritten)
            width = max((len(clause) for clause in rewritten), default=0)
            qualifying += int(new <= 7 and total <= 84)
            key = (new, total, width, target, sources)
            if best_key is None or key < best_key:
                best_key = key
                best_definition = definition
                best_residual = rewritten
    if best_definition is not None and best_residual is not None:
        verify_function_substitution(
            clauses, best_residual, best_definition, models, active
        )
    return {
        "definitions": count,
        "qualifying": qualifying,
        "best_new": best_key[0] if best_key else None,
        "best_total": best_key[1] if best_key else None,
        "best_width": best_key[2] if best_key else None,
        "best_definition": best_definition.as_json() if best_definition else None,
        "best_residual": best_residual,
    }


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data = json.loads((root / "iterated_elimination_20261228" / "results.json").read_text())["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(clause) for clause in data["clauses"])
    preprocessed, initial_certificates = combined_reduce(original, nvars)
    first = eliminate(preprocessed, 3)
    assert first.new_clauses == 6
    residual = first.after
    active = sorted(variables(residual))
    assert 3 not in active
    before_models = satisfying_models(residual, active)

    reduced, second_certificates = combined_reduce(residual, nvars)
    reduced_models = satisfying_models(reduced, active)
    assert {
        tuple(model[var] for var in active) for model in before_models
    } == {
        tuple(model[var] for var in active) for model in reduced_models
    }
    blocked, blocked_removed = blocked_reduce(reduced)
    remaining = [var for var in range(1, nvars + 1) if var != 3]
    before_eliminations = [eliminate(residual, var) for var in remaining]
    after_eliminations = [eliminate(reduced, var) for var in remaining]
    blocked_eliminations = [eliminate(blocked, var) for var in remaining]
    affine = affine_summary(reduced_models, active)
    functions = {
        "2": measure_functions(reduced, reduced_models, active, 2),
        "3": measure_functions(reduced, reduced_models, active, 3),
    }
    output = {
        "initial_certificates": initial_certificates,
        "first_target": 3,
        "first_new": first.new_clauses,
        "first_deleted": first.deleted_clauses,
        "first_total_after": first.total_after,
        "first_width_after": first.max_width_after,
        "second_residual": residual,
        "second_active_variables": active,
        "second_model_count": len(before_models),
        "second_certificates": second_certificates,
        "second_reduced_clause_count": len(reduced),
        "second_reduced_clauses": reduced,
        "second_reduced_model_count": len(reduced_models),
        "blocked_clauses_removed": blocked_removed,
        "before_second_elimination_new": {
            step.target: step.new_clauses for step in before_eliminations
        },
        "after_second_elimination_new": {
            step.target: step.new_clauses for step in after_eliminations
        },
        "after_blocked_elimination_new": {
            step.target: step.new_clauses for step in blocked_eliminations
        },
        "minimum_second_new_before": min(step.new_clauses for step in before_eliminations),
        "minimum_second_new_after": min(step.new_clauses for step in after_eliminations),
        "minimum_second_new_blocked": min(step.new_clauses for step in blocked_eliminations),
        "affine": affine,
        "functional_definitions": functions,
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"first: target=3, new={first.new_clauses}, deleted={first.deleted_clauses}, "
          f"total={first.total_after}, width={first.max_width_after}")
    print(f"second residual: vars={len(active)}, clauses={len(residual)}, models={len(before_models)}")
    print(f"second preprocessing: removals={second_certificates}, remaining={len(reduced)}")
    print(f"second safe-elimination new before={output['before_second_elimination_new']}")
    print(f"second safe-elimination new after={output['after_second_elimination_new']}")
    print(f"minimum second new: before={output['minimum_second_new_before']}, "
          f"after={output['minimum_second_new_after']}, blocked={output['minimum_second_new_blocked']}")
    print(f"affine rank={affine['augmented_rank']}/{affine['full_rank']}, "
          f"relations={len(affine['relations'])}")
    for arity, result in functions.items():
        print(f"arity {arity}: definitions={result['definitions']}, "
              f"qualifying={result['qualifying']}, best_new={result['best_new']}")
    print(f"wrote {destination.name}")
    print("all preprocessing model sets and best functional substitutions checked")


if __name__ == "__main__":
    main()
