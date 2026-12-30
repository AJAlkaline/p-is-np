"""Test global-model-certified symbolic merging under the exact over-7 rule."""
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
class CertifiedResult:
    status: str
    reason: str
    candidate_model: Model | None
    candidate_verifies: bool
    triggers: int
    certified_merges: int
    certificate_checks: int
    max_block_after: int
    residual_clauses: int
    bit_guesses: int


def transport_model(model: Model, step_mapping: VariableMap) -> Model:
    """Transport an explicit current-residual model through a parity merge."""
    transported: Model = {}
    for var, (representative, negated) in step_mapping.items():
        value = model[var] != negated
        if representative in transported and transported[representative] != value:
            raise AssertionError("inconsistent model transport through merge")
        transported[representative] = value
    return transported


def certified_rule(
    nvars: int,
    clauses: Sequence[Clause],
    initial_model: Model | None,
    order: Sequence[int] | None = None,
) -> CertifiedResult:
    """Apply over-7 merging only with a full-current-residual model certificate.

    initial_model is a test-only external certificate when SAT is known. If no
    certificate is available, an over-7 locally SAT block returns INCONCLUSIVE.
    Local UNSAT and exact final UNSAT remain sound because every performed merge
    preserves and transports an explicit global model.
    """
    original = tuple(tuple(c) for c in clauses)
    residual = original
    variable_order = tuple(order or range(1, nvars + 1))
    cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
    current_model = dict(initial_model) if initial_model is not None else None
    if current_model is not None and not verify(original, current_model):
        raise ValueError("initial global extendibility certificate is invalid")
    triggers = 0
    certified_merges = 0
    certificate_checks = 0
    max_block_after = 0

    for input_var in variable_order:
        if any(len(c) == 0 for c in residual):
            if current_model is not None:
                raise AssertionError("certified model survived into an empty clause")
            return result("UNSAT", "empty residual clause", None, False, triggers,
                          certified_merges, certificate_checks, max_block_after, residual)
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
        local_models = satisfying_models(block, block_vars)
        if not local_models:
            if current_model is not None:
                raise AssertionError("a global current-residual model must restrict locally")
            return result("UNSAT", f"exact local UNSAT at input {input_var}", None, False,
                          triggers, certified_merges, certificate_checks, max_block_after, residual)
        if current_model is None:
            return result(
                "INCONCLUSIVE",
                f"no global extendibility certificate at input {input_var}",
                None, False, triggers, certified_merges, certificate_checks,
                max_block_after, residual,
            )

        certificate_checks += 1
        if not verify(residual, current_model):
            raise AssertionError("current global model certificate became invalid")
        local_certificate = {var: current_model[var] for var in block_vars}
        if not verify(block, local_certificate):
            raise AssertionError("global certificate does not restrict to local model")
        local_mapping = consolidation_map(block_vars, [local_certificate], "aggressive")
        residual, step_mapping = rewrite_cnf(nvars, residual, local_mapping)
        cumulative = compose_mapping(cumulative, step_mapping)
        current_model = transport_model(current_model, step_mapping)
        certified_merges += 1
        certificate_checks += 1
        if not verify(residual, current_model):
            raise AssertionError("transported model does not satisfy merged residual")

        new_boundary, _ = cumulative[input_var]
        new_block = incident_block(residual, new_boundary)
        max_block_after = max(max_block_after, len(new_block))
        if len(new_block) > 7:
            return result("ABORTED", f"seven-clause cap failed at input {input_var}",
                          None, False, triggers, certified_merges, certificate_checks,
                          max_block_after, residual)

    if current_model is not None:
        certificate_checks += 1
        if not verify(residual, current_model):
            raise AssertionError("final residual certificate failed")
        candidate = lift_model(current_model, cumulative)
        verified = verify(original, candidate)
        return result("SAT" if verified else "INCONCLUSIVE", "lifted certified model",
                      candidate, verified, triggers, certified_merges, certificate_checks,
                      max_block_after, residual)

    # No merges can have occurred without a model certificate.
    representatives = sorted({rep for rep, _ in cumulative.values()})
    final_models = satisfying_models(residual, representatives)
    if final_models:
        return result("INCONCLUSIVE", "final SAT but no supplied initial certificate",
                      None, False, triggers, certified_merges, certificate_checks,
                      max_block_after, residual)
    return result("UNSAT", "exact final UNSAT without any uncertified merge",
                  None, False, triggers, certified_merges, certificate_checks,
                  max_block_after, residual)


def result(
    status: str,
    reason: str,
    candidate: Model | None,
    verified: bool,
    triggers: int,
    merges: int,
    checks: int,
    max_block: int,
    residual: Sequence[Clause],
) -> CertifiedResult:
    return CertifiedResult(
        status=status,
        reason=reason,
        candidate_model=candidate,
        candidate_verifies=verified,
        triggers=triggers,
        certified_merges=merges,
        certificate_checks=checks,
        max_block_after=max_block,
        residual_clauses=len(residual),
        bit_guesses=0,
    )


def print_structured(name: str, nvars: int, clauses: Sequence[Clause]) -> None:
    models = satisfying_models(clauses, list(range(1, nvars + 1)))
    initial = models[0] if models else None
    outcome = certified_rule(nvars, clauses, initial)
    print(f"{name}: original SAT={bool(models)}, models={len(models)}")
    print(
        f"  certified rule={outcome.status}; reason={outcome.reason}; "
        f"triggers={outcome.triggers}; merges={outcome.certified_merges}; "
        f"checks={outcome.certificate_checks}; max block={outcome.max_block_after}; "
        f"residual clauses={outcome.residual_clauses}; verifies={outcome.candidate_verifies}; "
        f"bit guesses={outcome.bit_guesses}"
    )


def random_tests(target: int = 200) -> None:
    rng = random.Random(20261228)
    stats = {
        "instances": 0,
        "original SAT": 0,
        "original UNSAT": 0,
        "SAT returned and verified": 0,
        "UNSAT returned": 0,
        "INCONCLUSIVE": 0,
        "ABORTED": 0,
        "false SAT": 0,
        "false UNSAT": 0,
        "certified merges": 0,
        "certificate checks": 0,
        "all post-merge blocks within 7": 0,
        "bit guesses": 0,
    }
    while stats["instances"] < target:
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        models = satisfying_models(clauses, list(range(1, nvars + 1)))
        initial = models[0] if models else None
        outcome = certified_rule(nvars, clauses, initial)
        stats["instances"] += 1
        stats["original SAT" if models else "original UNSAT"] += 1
        stats["certified merges"] += outcome.certified_merges
        stats["certificate checks"] += outcome.certificate_checks
        stats["bit guesses"] += outcome.bit_guesses
        stats["all post-merge blocks within 7"] += int(
            outcome.status != "ABORTED" and outcome.max_block_after <= 7
        )
        if outcome.status == "SAT":
            if not outcome.candidate_verifies:
                raise AssertionError("unverified SAT certificate")
            stats["SAT returned and verified"] += 1
            if not models:
                stats["false SAT"] += 1
        elif outcome.status == "UNSAT":
            stats["UNSAT returned"] += 1
            if models:
                stats["false UNSAT"] += 1
        elif outcome.status in ("INCONCLUSIVE", "ABORTED"):
            stats[outcome.status] += 1
        else:
            raise AssertionError("unknown status")

    print("model-certified exact-rule random tests:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


def main() -> None:
    nvars, clauses = unique_counterexample()
    print_structured("unique-model exact-3CNF", nvars, clauses)
    parity = parity_triangle_counterexample()
    print_structured("odd parity triangle", max(variables(parity)), parity)
    random_tests()
    print("all certified merge transports and returned verdicts checked")


if __name__ == "__main__":
    main()
