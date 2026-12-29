"""Symbolic residual consolidation with no Boolean-bit guesses and an exact final residual."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from pathlib import Path
import random
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import (
    Clause,
    incident_block,
    parity_triangle_counterexample,
    variables,
    verify,
)
from consolidation_validation_20261228.consolidation_validator import (
    Model,
    VariableMap,
    consolidation_map,
    lift_model,
    random_exact3,
    satisfying_models,
    unique_counterexample,
    rewrite_cnf,
)


@dataclass
class PipelineResult:
    mode: str
    status: str
    model: Model | None
    steps: int
    forced_merges: int
    unforced_merges: int
    bit_guesses: int
    final_sat: bool
    final_model_count: int
    lifted_model_count: int
    final_clauses: int
    final_variables: int
    max_clauses: int
    final_cnf: tuple[Clause, ...]


def compose_mapping(cumulative: VariableMap, step: VariableMap) -> VariableMap:
    """Compose original->current and current->new parity representatives."""
    composed: VariableMap = {}
    for original, (current, old_parity) in cumulative.items():
        new, new_parity = step.get(current, (current, False))
        composed[original] = (new, old_parity != new_parity)
    return composed


def symbolic_pipeline(
    nvars: int,
    clauses: Sequence[Clause],
    mode: str,
    order: Sequence[int] | None = None,
) -> PipelineResult:
    """Consolidate all but the final residual; never guess a Boolean value.

    safe mode merges only equivalences entailed by all local models.
    aggressive mode merges according to one local model and records every merge
    as an unforced symbolic assumption. Final UNSAT is therefore inconclusive
    whenever unforced merges occurred.
    """
    if mode not in ("safe", "aggressive"):
        raise ValueError("unknown mode")
    original = tuple(tuple(c) for c in clauses)
    residual = original
    variable_order = tuple(order or range(1, nvars + 1))
    rank = {var: i for i, var in enumerate(variable_order)}
    cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
    steps = 0
    forced_merges = 0
    unforced_merges = 0
    max_clauses = len(residual)

    while residual and not any(len(c) == 0 for c in residual) and steps < nvars - 1:
        active = sorted(variables(residual), key=lambda v: rank.get(v, nvars + v))
        if len(active) <= 1:
            break
        boundary = active[0]
        block = incident_block(residual, boundary)
        block_vars = sorted(variables(block))
        local_models = satisfying_models(block, block_vars)
        if not local_models:
            residual = ((),)
            break
        local_mapping = consolidation_map(block_vars, local_models, mode)
        residual, step_mapping = rewrite_cnf(nvars, residual, local_mapping)
        cumulative = compose_mapping(cumulative, step_mapping)
        merges = len(active) - len({step_mapping[v][0] for v in active})
        if mode == "safe":
            forced_merges += merges
        else:
            unforced_merges += merges
        steps += 1
        max_clauses = max(max_clauses, len(residual))

    # The final residual is deliberately not consolidated again.
    representatives = sorted({rep for rep, _ in cumulative.values()})
    final_models = satisfying_models(residual, representatives)
    lifted: list[Model] = []
    for final_model in final_models:
        candidate = lift_model(final_model, cumulative)
        if verify(original, candidate):
            lifted.append(candidate)

    if lifted:
        status = "SAT"
        model = lifted[0]
    elif final_models:
        status = "INCONCLUSIVE"
        model = None
    elif unforced_merges:
        status = "INCONCLUSIVE"
        model = None
    else:
        status = "UNSAT"
        model = None

    return PipelineResult(
        mode=mode,
        status=status,
        model=model,
        steps=steps,
        forced_merges=forced_merges,
        unforced_merges=unforced_merges,
        bit_guesses=0,
        final_sat=bool(final_models),
        final_model_count=len(final_models),
        lifted_model_count=len(lifted),
        final_clauses=len(residual),
        final_variables=len(representatives),
        max_clauses=max_clauses,
        final_cnf=residual,
    )


def check_contract(
    nvars: int,
    clauses: Sequence[Clause],
    result: PipelineResult,
    original_models: Sequence[Model],
) -> None:
    if result.bit_guesses:
        raise AssertionError("pipeline guessed a Boolean bit")
    if result.status == "SAT":
        if result.model is None or not verify(clauses, result.model):
            raise AssertionError("returned model does not lift")
        if not original_models:
            raise AssertionError("false SAT")
    elif result.status == "UNSAT":
        if result.unforced_merges:
            raise AssertionError("UNSAT certified through unforced merges")
        if original_models:
            raise AssertionError("false UNSAT")
    elif result.status != "INCONCLUSIVE":
        raise AssertionError(("unknown status", result.status))
    if result.mode == "safe":
        expected = "SAT" if original_models else "UNSAT"
        if result.status != expected:
            raise AssertionError(("safe pipeline incomplete", expected, result.status))


def print_structured(name: str, nvars: int, clauses: Sequence[Clause]) -> None:
    original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
    print(f"{name}: original SAT={bool(original_models)}, models={len(original_models)}")
    for mode in ("safe", "aggressive"):
        result = symbolic_pipeline(nvars, clauses, mode)
        check_contract(nvars, clauses, result, original_models)
        print(
            f"  {mode}: status={result.status}, final SAT={result.final_sat}, "
            f"final models={result.final_model_count}, lifted={result.lifted_model_count}, "
            f"forced merges={result.forced_merges}, unforced merges={result.unforced_merges}, "
            f"final clauses={result.final_clauses}, final vars={result.final_variables}, "
            f"bit guesses={result.bit_guesses}"
        )


def random_tests(target: int = 200) -> None:
    rng = random.Random(20261228)
    stats = {
        "instances": 0,
        "original SAT": 0,
        "original UNSAT": 0,
        "safe SAT solved": 0,
        "safe UNSAT certified": 0,
        "aggressive SAT solved": 0,
        "aggressive inconclusive": 0,
        "aggressive UNSAT certified": 0,
        "SAT originals with final UNSAT": 0,
        "UNSAT originals with final SAT": 0,
        "final SAT with no liftable model": 0,
        "false UNSAT certificates": 0,
        "bit guesses": 0,
    }
    while stats["instances"] < target:
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
        stats["instances"] += 1
        stats["original SAT" if original_models else "original UNSAT"] += 1
        for mode in ("safe", "aggressive"):
            result = symbolic_pipeline(nvars, clauses, mode)
            check_contract(nvars, clauses, result, original_models)
            stats["bit guesses"] += result.bit_guesses
            if mode == "safe":
                if result.status == "SAT":
                    stats["safe SAT solved"] += 1
                elif result.status == "UNSAT":
                    stats["safe UNSAT certified"] += 1
            else:
                if result.status == "SAT":
                    stats["aggressive SAT solved"] += 1
                elif result.status == "INCONCLUSIVE":
                    stats["aggressive inconclusive"] += 1
                else:
                    stats["aggressive UNSAT certified"] += 1
                if original_models and not result.final_sat:
                    stats["SAT originals with final UNSAT"] += 1
                if not original_models and result.final_sat:
                    stats["UNSAT originals with final SAT"] += 1
                if result.final_sat and not result.lifted_model_count:
                    stats["final SAT with no liftable model"] += 1
                if result.status == "UNSAT" and original_models:
                    stats["false UNSAT certificates"] += 1

    print("random symbolic pipeline with exact final residual:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


def main() -> None:
    nvars, clauses = unique_counterexample()
    print_structured("unique-model exact-3CNF", nvars, clauses)
    parity = parity_triangle_counterexample()
    print_structured("odd parity triangle", max(variables(parity)), parity)
    random_tests()
    print("all symbolic pipeline contracts and final model lifts checked")


if __name__ == "__main__":
    main()
