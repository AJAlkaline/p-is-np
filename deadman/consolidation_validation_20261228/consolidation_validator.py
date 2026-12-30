"""Validate SAT preservation and model lifting after local variable consolidation."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations, product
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


Model = dict[int, bool]
# original variable -> (representative, is_negated_relative_to_representative)
VariableMap = dict[int, tuple[int, bool]]


@dataclass
class Validation:
    mode: str
    original_sat: bool
    original_model_count: int
    local_clause_count: int
    local_model_count: int
    merges: int
    clauses_after: int
    merged_sat: bool
    merged_model_count: int
    sat_status_preserved: bool
    every_merged_model_lifts: bool
    semantic_valid: bool
    within_7: bool
    valid_bounded_consolidation: bool
    merged_cnf: tuple[Clause, ...]


def satisfying_models(clauses: Sequence[Clause], ordered_vars: Sequence[int]) -> list[Model]:
    result = []
    for bits in product((False, True), repeat=len(ordered_vars)):
        model = dict(zip(ordered_vars, bits))
        if verify(clauses, model):
            result.append(model)
    return result


def consolidation_map(
    block_vars: Sequence[int],
    local_models: Sequence[Model],
    mode: str,
) -> VariableMap:
    """Construct parity-aware equivalence classes from local models.

    safe: signatures over all local models, hence equivalences entailed by block.
    aggressive: signs from one local model, which need not be globally valid.
    """
    if not local_models:
        raise ValueError("a consolidation map requires a satisfiable local block")
    if mode not in ("safe", "aggressive"):
        raise ValueError("unknown consolidation mode")
    selected = local_models[:1] if mode == "aggressive" else local_models
    signatures = {
        var: tuple(model[var] for model in selected)
        for var in block_vars
    }
    groups: dict[tuple[bool, ...], list[int]] = {}
    for var in block_vars:
        signature = signatures[var]
        complement = tuple(not bit for bit in signature)
        key = min(signature, complement)
        groups.setdefault(key, []).append(var)

    mapping: VariableMap = {}
    for group in groups.values():
        representative = min(group)
        representative_signature = signatures[representative]
        for var in group:
            mapping[var] = (representative, signatures[var] != representative_signature)
    return mapping


def rewrite_cnf(
    nvars: int,
    clauses: Sequence[Clause],
    local_mapping: VariableMap,
) -> tuple[tuple[Clause, ...], VariableMap]:
    mapping: VariableMap = {
        var: local_mapping.get(var, (var, False))
        for var in range(1, nvars + 1)
    }
    rewritten: set[Clause] = set()
    for clause in clauses:
        mapped: set[int] = set()
        tautology = False
        for lit in clause:
            representative, negated = mapping[abs(lit)]
            mapped_lit = representative if ((lit > 0) != negated) else -representative
            if -mapped_lit in mapped:
                tautology = True
                break
            mapped.add(mapped_lit)
        if not tautology:
            rewritten.add(tuple(sorted(mapped, key=lambda x: (abs(x), x < 0))))
    return tuple(sorted(rewritten, key=lambda c: (len(c), c))), mapping


def lift_model(model: Model, mapping: VariableMap) -> Model:
    return {
        var: model[representative] != negated
        for var, (representative, negated) in mapping.items()
    }


def validate_consolidation(
    nvars: int,
    clauses: Sequence[Clause],
    boundary_var: int,
    mode: str,
    original_models: Sequence[Model] | None = None,
) -> Validation:
    block = incident_block(clauses, boundary_var)
    block_vars = sorted(variables(block))
    local_models = satisfying_models(block, block_vars)
    if not local_models:
        # Local UNSAT already implies global UNSAT; there is no SAT residual to lift.
        merged = ((1,), (-1,))
        original_models = list(original_models) if original_models is not None else satisfying_models(
            clauses, list(range(1, nvars + 1))
        )
        return Validation(
            mode=mode,
            original_sat=bool(original_models),
            original_model_count=len(original_models),
            local_clause_count=len(block),
            local_model_count=0,
            merges=0,
            clauses_after=len(merged),
            merged_sat=False,
            merged_model_count=0,
            sat_status_preserved=not original_models,
            every_merged_model_lifts=True,
            semantic_valid=not original_models,
            within_7=True,
            valid_bounded_consolidation=not original_models,
            merged_cnf=merged,
        )

    local_mapping = consolidation_map(block_vars, local_models, mode)
    merged, mapping = rewrite_cnf(nvars, clauses, local_mapping)
    merged_vars = sorted({representative for representative, _ in mapping.values()})
    merged_models = satisfying_models(merged, merged_vars)
    if original_models is None:
        original_models = satisfying_models(clauses, list(range(1, nvars + 1)))

    every_lift = all(verify(clauses, lift_model(model, mapping)) for model in merged_models)
    status_preserved = bool(original_models) == bool(merged_models)
    semantic_valid = status_preserved and every_lift
    within_7 = len(merged) <= 7
    return Validation(
        mode=mode,
        original_sat=bool(original_models),
        original_model_count=len(original_models),
        local_clause_count=len(block),
        local_model_count=len(local_models),
        merges=nvars - len(merged_vars),
        clauses_after=len(merged),
        merged_sat=bool(merged_models),
        merged_model_count=len(merged_models),
        sat_status_preserved=status_preserved,
        every_merged_model_lifts=every_lift,
        semantic_valid=semantic_valid,
        within_7=within_7,
        valid_bounded_consolidation=semantic_valid and within_7,
        merged_cnf=merged,
    )


def random_exact3(nvars: int, count: int, rng: random.Random) -> tuple[Clause, ...]:
    pool = [
        tuple(var if sign else -var for var, sign in zip(vertices, signs))
        for vertices in combinations(range(1, nvars + 1), 3)
        for signs in product((False, True), repeat=3)
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


def unique_counterexample() -> tuple[int, tuple[Clause, ...]]:
    return 6, (
        (-1, -5, -6), (2, -3, -5), (-3, 4, -6), (3, -4, 5),
        (3, 4, 5), (-1, 5, 6), (1, 2, 5), (1, 3, -5),
        (1, -3, 6), (2, -3, 5), (2, 4, -5), (-2, 3, 4),
        (1, 4, -5), (-2, -5, 6), (-4, 5, 6), (-1, 2, 6),
        (1, 4, 6), (3, 4, -6), (1, -2, -6),
    )


def print_case(name: str, nvars: int, clauses: Sequence[Clause], var: int) -> None:
    original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
    print(f"{name}: original SAT={bool(original_models)}, models={len(original_models)}")
    for mode in ("safe", "aggressive"):
        result = validate_consolidation(nvars, clauses, var, mode, original_models)
        if mode == "safe" and not result.semantic_valid:
            raise AssertionError("safe local equivalence merging lost validity")
        print(
            f"  {mode}: local clauses={result.local_clause_count}, "
            f"local models={result.local_model_count}, merges={result.merges}, "
            f"clauses after={result.clauses_after}, merged SAT={result.merged_sat}, "
            f"all models lift={result.every_merged_model_lifts}, "
            f"valid bounded={result.valid_bounded_consolidation}"
        )


def random_tests(target: int = 200) -> None:
    rng = random.Random(20261228)
    stats = {
        "attempts": 0,
        "original SAT": 0,
        "original UNSAT": 0,
        "safe merges": 0,
        "safe within 7": 0,
        "safe valid bounded": 0,
        "aggressive merges": 0,
        "aggressive within 7": 0,
        "aggressive semantic valid": 0,
        "aggressive valid bounded": 0,
        "aggressive lost all SAT models": 0,
        "aggressive introduced SAT on UNSAT": 0,
        "aggressive bad model lifting": 0,
    }
    first_failure: tuple[int, tuple[Clause, ...], int, Validation] | None = None
    trials = 0
    while stats["attempts"] < target and trials < 10000:
        trials += 1
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        original_models = satisfying_models(clauses, list(range(1, nvars + 1)))
        over = [
            var for var in range(1, nvars + 1)
            if len(incident_block(clauses, var)) > 7
        ]
        if not over:
            continue
        var = over[0]
        block = incident_block(clauses, var)
        if not satisfying_models(block, sorted(variables(block))):
            continue
        stats["attempts"] += 1
        stats["original SAT" if original_models else "original UNSAT"] += 1

        safe = validate_consolidation(nvars, clauses, var, "safe", original_models)
        aggressive = validate_consolidation(nvars, clauses, var, "aggressive", original_models)
        if not safe.semantic_valid:
            raise AssertionError("safe local equivalence merging failed")
        stats["safe merges"] += int(safe.merges > 0)
        stats["safe within 7"] += int(safe.within_7)
        stats["safe valid bounded"] += int(safe.valid_bounded_consolidation)
        stats["aggressive merges"] += int(aggressive.merges > 0)
        stats["aggressive within 7"] += int(aggressive.within_7)
        stats["aggressive semantic valid"] += int(aggressive.semantic_valid)
        stats["aggressive valid bounded"] += int(aggressive.valid_bounded_consolidation)
        if original_models and not aggressive.merged_sat:
            stats["aggressive lost all SAT models"] += 1
        if not original_models and aggressive.merged_sat:
            stats["aggressive introduced SAT on UNSAT"] += 1
        if not aggressive.every_merged_model_lifts:
            stats["aggressive bad model lifting"] += 1
        if first_failure is None and not aggressive.semantic_valid:
            first_failure = (nvars, clauses, var, aggressive)

    if stats["attempts"] != target:
        raise AssertionError("could not generate enough over-7 satisfiable local blocks")
    print("random over-7 blocks with satisfiable local neighborhoods:")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    if first_failure is not None:
        nvars, clauses, var, result = first_failure
        print("first aggressive semantic failure:")
        print(f"  variables={nvars}, boundary={var}, original SAT={result.original_sat}")
        print(f"  CNF={clauses}")
        print(f"  merged SAT={result.merged_sat}, clauses after={result.clauses_after}")
    else:
        print("no aggressive semantic failure in random sample")


def main() -> None:
    nvars, clauses = unique_counterexample()
    print_case("unique-model exact-3CNF", nvars, clauses, 1)

    parity = parity_triangle_counterexample()
    print_case("odd parity triangle", max(variables(parity)), parity, 1)

    random_tests()
    print("all safe-merge certificates and aggressive outcomes checked exhaustively")


if __name__ == "__main__":
    main()
