"""Scale resolution budgets and test certified nonlocal residual relations."""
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
    variables,
    verify,
)
from consolidation_validation_20261228.consolidation_validator import (
    Model,
    VariableMap,
    lift_model,
    random_exact3,
    satisfying_models,
    rewrite_cnf,
)
from symbolic_consolidation_20261228.symbolic_pipeline import compose_mapping
from resolution_certificate_20261228.resolution_certificate import (
    ParityUnion,
    relation_witnesses,
    resolution_closure,
    resolution_rule,
    verify_closure,
)


@dataclass
class ScaledResult:
    status: str
    reason: str
    candidate: Model | None
    candidate_verifies: bool
    triggers: int
    merges: int
    relations: int
    nonlocal_relations: int
    derivations: int
    budget_exhausted_closures: int
    proof_failures: int
    max_block_after: int


def scaled_rule(
    nvars: int,
    clauses: Sequence[Clause],
    max_derived: int,
    nonlocal_relations: bool = True,
) -> ScaledResult:
    original = tuple(tuple(c) for c in clauses)
    residual = original
    cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
    triggers = merges = relations = nonlocal_count = derivations = 0
    exhausted = proof_failures = 0
    max_block_after = 0

    for input_var in range(1, nvars + 1):
        if any(len(c) == 0 for c in residual):
            return scaled_outcome("UNSAT", "empty residual clause", None, False, triggers,
                                  merges, relations, nonlocal_count, derivations,
                                  exhausted, proof_failures, max_block_after)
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
        if not satisfying_models(block, block_vars):
            return scaled_outcome("UNSAT", "exact local UNSAT", None, False, triggers,
                                  merges, relations, nonlocal_count, derivations,
                                  exhausted, proof_failures, max_block_after)

        closure = resolution_closure(residual, max_derived, nvars)
        derivations += len(closure.derivations)
        exhausted += int(closure.budget_exhausted)
        if not verify_closure(closure):
            proof_failures += 1
            return scaled_outcome("ABORTED", "proof verification failed", None, False,
                                  triggers, merges, relations, nonlocal_count, derivations,
                                  exhausted, proof_failures, max_block_after)
        if closure.empty_index is not None:
            return scaled_outcome("UNSAT", "full residual resolution refutation", None,
                                  False, triggers, merges, relations, nonlocal_count,
                                  derivations, exhausted, proof_failures, max_block_after)

        active = sorted(variables(residual))
        candidate_vars = active if nonlocal_relations else block_vars
        union = ParityUnion(candidate_vars)
        if nonlocal_relations:
            pairs = sorted({
                (min(u, v), max(u, v))
                for u in block_vars for v in active if u != v
            })
        else:
            pairs = [(u, v) for i, u in enumerate(block_vars) for v in block_vars[i + 1:]]
        certified_any = False
        for u, v in pairs:
            for opposite in (False, True):
                witnesses = relation_witnesses(closure, u, v, opposite)
                if witnesses is None:
                    continue
                if not union.union(u, v, opposite):
                    return scaled_outcome("UNSAT", "certified contradictory parity relations",
                                          None, False, triggers, merges, relations,
                                          nonlocal_count, derivations, exhausted,
                                          proof_failures, max_block_after)
                relations += 1
                nonlocal_count += int(u not in block_vars or v not in block_vars)
                certified_any = True
        if not certified_any:
            return scaled_outcome("ABORTED", "no certified relation", None, False,
                                  triggers, merges, relations, nonlocal_count, derivations,
                                  exhausted, proof_failures, max_block_after)

        residual, step_mapping = rewrite_cnf(nvars, residual, union.mapping())
        cumulative = compose_mapping(cumulative, step_mapping)
        merges += 1
        new_boundary, _ = cumulative[input_var]
        new_block = incident_block(residual, new_boundary)
        max_block_after = max(max_block_after, len(new_block))
        if len(new_block) > 7:
            return scaled_outcome("ABORTED", "clause cap failed after certified merge",
                                  None, False, triggers, merges, relations, nonlocal_count,
                                  derivations, exhausted, proof_failures, max_block_after)

    representatives = sorted({rep for rep, _ in cumulative.values()})
    final_models = satisfying_models(residual, representatives)
    if not final_models:
        return scaled_outcome("UNSAT", "exact final UNSAT", None, False, triggers,
                              merges, relations, nonlocal_count, derivations,
                              exhausted, proof_failures, max_block_after)
    candidate = lift_model(final_models[0], cumulative)
    verified = verify(original, candidate)
    return scaled_outcome("SAT" if verified else "ABORTED", "final residual model",
                          candidate, verified, triggers, merges, relations, nonlocal_count,
                          derivations, exhausted, proof_failures, max_block_after)


def scaled_outcome(
    status: str, reason: str, candidate: Model | None, verified: bool,
    triggers: int, merges: int, relations: int, nonlocal_count: int,
    derivations: int, exhausted: int, proof_failures: int, max_block: int,
) -> ScaledResult:
    return ScaledResult(
        status, reason, candidate, verified, triggers, merges, relations,
        nonlocal_count, derivations, exhausted, proof_failures, max_block
    )


def make_corpus() -> list[tuple[int, tuple[Clause, ...], list[Model]]]:
    rng = random.Random(20261228)
    corpus = []
    for _ in range(200):
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        models = satisfying_models(clauses, list(range(1, nvars + 1)))
        corpus.append((nvars, clauses, models))
    return corpus


def check(case: tuple[int, tuple[Clause, ...], list[Model]], result: ScaledResult) -> None:
    nvars, clauses, models = case
    if result.proof_failures:
        raise AssertionError("proof verification failure")
    if result.status == "SAT":
        if not models or not result.candidate_verifies or result.candidate is None:
            raise AssertionError("bad SAT result")
        if not verify(clauses, result.candidate):
            raise AssertionError("returned candidate fails original CNF")
    elif result.status == "UNSAT":
        if models:
            raise AssertionError("false UNSAT")
    elif result.status != "ABORTED":
        raise AssertionError("unknown status")


def main() -> None:
    corpus = make_corpus()
    baseline = [resolution_rule(nvars, clauses, max_derived=800)
                for nvars, clauses, _ in corpus]
    baseline_aborts = {i for i, result in enumerate(baseline) if result.status == "ABORTED"}
    print(
        f"baseline local-only 800: SAT={sum(r.status == 'SAT' for r in baseline)}, "
        f"UNSAT={sum(r.status == 'UNSAT' for r in baseline)}, "
        f"ABORTED={len(baseline_aborts)}"
    )

    latest_status: dict[int, str] = {i: r.status for i, r in enumerate(baseline)}
    for budget in (200, 800, 3200):
        aggregate = {
            "SAT": 0, "UNSAT": 0, "ABORTED": 0,
            "recovered baseline aborts": 0,
            "merges": 0, "relations": 0, "nonlocal relations": 0,
            "derivations": 0, "budget exhausted closures": 0,
            "no relation aborts": 0, "cap aborts": 0,
        }
        for i, case in enumerate(corpus):
            nvars, clauses, _ = case
            result = scaled_rule(nvars, clauses, budget, nonlocal_relations=True)
            check(case, result)
            aggregate[result.status] += 1
            if i in baseline_aborts and result.status != "ABORTED":
                aggregate["recovered baseline aborts"] += 1
            aggregate["merges"] += result.merges
            aggregate["relations"] += result.relations
            aggregate["nonlocal relations"] += result.nonlocal_relations
            aggregate["derivations"] += result.derivations
            aggregate["budget exhausted closures"] += result.budget_exhausted_closures
            aggregate["no relation aborts"] += int(result.reason == "no certified relation")
            aggregate["cap aborts"] += int(result.reason == "clause cap failed after certified merge")
            latest_status[i] = result.status
        print(f"nonlocal budget {budget}:")
        for key, value in aggregate.items():
            print(f"  {key}: {value}")

    remaining = [i for i, status in latest_status.items() if status == "ABORTED"]
    deep_recovered = 0
    deep_unsat = deep_sat = 0
    deep_derivations = 0
    for i in remaining:
        case = corpus[i]
        nvars, clauses, _ = case
        result = scaled_rule(nvars, clauses, 12800, nonlocal_relations=True)
        check(case, result)
        deep_derivations += result.derivations
        if result.status != "ABORTED":
            deep_recovered += 1
            deep_sat += int(result.status == "SAT")
            deep_unsat += int(result.status == "UNSAT")
    print(
        f"deep nonlocal budget 12800 on {len(remaining)} remaining aborts: "
        f"recovered={deep_recovered} (SAT={deep_sat}, UNSAT={deep_unsat}), "
        f"still aborted={len(remaining) - deep_recovered}, derivations={deep_derivations}"
    )
    print("all scaling proofs, verdicts, and lifted models checked")


if __name__ == "__main__":
    main()
