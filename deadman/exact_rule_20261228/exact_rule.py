"""Literal implementation of the user's over-7 exact-local-test consolidation rule."""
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
from symbolic_consolidation_20261228.symbolic_pipeline import compose_mapping


@dataclass
class RuleResult:
    rule_status: str
    reason: str
    candidate_model: Model | None
    candidate_model_verifies: bool
    triggers: int
    local_unsat_triggers: int
    consolidations: int
    unforced_merges: int
    bit_guesses: int
    max_block_after: int
    residual_clauses: int
    residual_variables: int
    final_cnf: tuple[Clause, ...]


def exact_rule(
    nvars: int,
    clauses: Sequence[Clause],
    order: Sequence[int] | None = None,
) -> RuleResult:
    """Apply exactly: over-7 -> exact local test -> UNSAT or merge down to 7.

    The merge operator is the previously defined parity-class symbolic merge
    using one exact local model. No Boolean value is guessed. Raw rule verdicts
    are returned for subsequent comparison with exhaustive original ground truth.
    """
    original = tuple(tuple(c) for c in clauses)
    residual = original
    variable_order = tuple(order or range(1, nvars + 1))
    cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
    triggers = 0
    local_unsat_triggers = 0
    consolidations = 0
    unforced_merges = 0
    max_block_after = 0
    reason = "final residual"

    for input_var in variable_order:
        if any(len(c) == 0 for c in residual):
            reason = "empty residual clause"
            return make_result(
                "UNSAT", reason, None, False, triggers, local_unsat_triggers,
                consolidations, unforced_merges, max_block_after, residual, cumulative
            )
        if not residual:
            break
        boundary, _ = cumulative[input_var]
        if boundary not in variables(residual):
            continue
        block = incident_block(residual, boundary)
        if len(block) <= 7:
            max_block_after = max(max_block_after, len(block))
            continue

        triggers += 1
        block_vars = sorted(variables(block))
        local_models = satisfying_models(block, block_vars)  # exact test-only oracle
        if not local_models:
            local_unsat_triggers += 1
            reason = f"exact local UNSAT at input variable {input_var}"
            return make_result(
                "UNSAT", reason, None, False, triggers, local_unsat_triggers,
                consolidations, unforced_merges, max_block_after, residual, cumulative
            )

        local_mapping = consolidation_map(block_vars, local_models, "aggressive")
        residual, step_mapping = rewrite_cnf(nvars, residual, local_mapping)
        cumulative = compose_mapping(cumulative, step_mapping)
        consolidations += 1
        unforced_merges += len(block_vars) - len({local_mapping[v][0] for v in block_vars})

        new_boundary, _ = cumulative[input_var]
        new_block = incident_block(residual, new_boundary)
        max_block_after = max(max_block_after, len(new_block))
        if len(new_block) > 7:
            reason = (
                f"consolidation failed at input variable {input_var}: "
                f"{len(new_block)} clauses remain"
            )
            return make_result(
                "ABORTED", reason, None, False, triggers, local_unsat_triggers,
                consolidations, unforced_merges, max_block_after, residual, cumulative
            )

    representatives = sorted({rep for rep, _ in cumulative.values()})
    final_models = satisfying_models(residual, representatives)
    if not final_models:
        reason = "final residual UNSAT without a final-exception rule"
        return make_result(
            "UNSAT", reason, None, False, triggers, local_unsat_triggers,
            consolidations, unforced_merges, max_block_after, residual, cumulative
        )

    candidate = lift_model(final_models[0], cumulative)
    verified = verify(original, candidate)
    return make_result(
        "SAT", reason, candidate, verified, triggers, local_unsat_triggers,
        consolidations, unforced_merges, max_block_after, residual, cumulative
    )


def make_result(
    status: str,
    reason: str,
    candidate: Model | None,
    verified: bool,
    triggers: int,
    local_unsat_triggers: int,
    consolidations: int,
    unforced_merges: int,
    max_block_after: int,
    residual: Sequence[Clause],
    cumulative: VariableMap,
) -> RuleResult:
    return RuleResult(
        rule_status=status,
        reason=reason,
        candidate_model=candidate,
        candidate_model_verifies=verified,
        triggers=triggers,
        local_unsat_triggers=local_unsat_triggers,
        consolidations=consolidations,
        unforced_merges=unforced_merges,
        bit_guesses=0,
        max_block_after=max_block_after,
        residual_clauses=len(residual),
        residual_variables=len({rep for rep, _ in cumulative.values()}),
        final_cnf=tuple(residual),
    )


def print_structured(name: str, nvars: int, clauses: Sequence[Clause]) -> None:
    original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
    result = exact_rule(nvars, clauses)
    print(f"{name}: original SAT={bool(original_models)}, models={len(original_models)}")
    print(
        f"  rule={result.rule_status}; reason={result.reason}; "
        f"triggers={result.triggers}; consolidations={result.consolidations}; "
        f"unforced merges={result.unforced_merges}; max block after={result.max_block_after}; "
        f"candidate verifies={result.candidate_model_verifies}; bit guesses={result.bit_guesses}"
    )


def random_tests(target: int = 200) -> None:
    rng = random.Random(20261228)
    stats = {
        "instances": 0,
        "original SAT": 0,
        "original UNSAT": 0,
        "rule SAT": 0,
        "rule UNSAT": 0,
        "rule ABORTED": 0,
        "false UNSAT": 0,
        "false SAT": 0,
        "SAT with bad lifted candidate": 0,
        "local UNSAT terminations": 0,
        "false UNSAT at local trigger": 0,
        "false UNSAT at final residual": 0,
        "all post-consolidation blocks within 7": 0,
        "bit guesses": 0,
    }
    while stats["instances"] < target:
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
        result = exact_rule(nvars, clauses)
        stats["instances"] += 1
        stats["original SAT" if original_models else "original UNSAT"] += 1
        stats[f"rule {result.rule_status}"] += 1
        stats["local UNSAT terminations"] += result.local_unsat_triggers
        stats["bit guesses"] += result.bit_guesses
        stats["all post-consolidation blocks within 7"] += int(
            result.rule_status != "ABORTED" and result.max_block_after <= 7
        )
        if original_models and result.rule_status == "UNSAT":
            stats["false UNSAT"] += 1
            if result.local_unsat_triggers:
                stats["false UNSAT at local trigger"] += 1
            else:
                stats["false UNSAT at final residual"] += 1
        if not original_models and result.rule_status == "SAT":
            stats["false SAT"] += 1
        if result.rule_status == "SAT" and not result.candidate_model_verifies:
            stats["SAT with bad lifted candidate"] += 1
        if result.rule_status == "SAT" and result.candidate_model is not None:
            if not verify(clauses, result.candidate_model):
                raise AssertionError("internal candidate verification mismatch")

    print("literal exact-rule random tests:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


def main() -> None:
    nvars, clauses = unique_counterexample()
    print_structured("unique-model exact-3CNF", nvars, clauses)
    parity = parity_triangle_counterexample()
    print_structured("odd parity triangle", max(variables(parity)), parity)
    random_tests()
    print("literal rule run complete; all SAT candidates independently rechecked")


if __name__ == "__main__":
    main()
