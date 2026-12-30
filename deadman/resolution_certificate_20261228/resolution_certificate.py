"""Bounded resolution certificates for model-free symbolic residual merging."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations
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
    lift_model,
    random_exact3,
    satisfying_models,
    unique_counterexample,
    rewrite_cnf,
)
from symbolic_consolidation_20261228.symbolic_pipeline import compose_mapping


@dataclass(frozen=True)
class Derivation:
    clause: Clause
    left: int
    right: int
    pivot: int


@dataclass
class ResolutionClosure:
    initial: tuple[Clause, ...]
    clauses: list[Clause]
    derivations: list[Derivation]
    empty_index: int | None
    budget_exhausted: bool


def canon_clause(clause: Sequence[int]) -> Clause | None:
    literals = set(clause)
    if any(-lit in literals for lit in literals):
        return None
    return tuple(sorted(literals, key=lambda x: (abs(x), x < 0)))


def resolve_at(left: Clause, right: Clause, pivot: int) -> Clause | None:
    if pivot not in left or -pivot not in right:
        raise AssertionError("invalid resolution pivot")
    return canon_clause(tuple(lit for lit in left if lit != pivot) +
                        tuple(lit for lit in right if lit != -pivot))


def resolution_closure(
    clauses: Sequence[Clause], max_derived: int, max_width: int
) -> ResolutionClosure:
    initial_list: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = canon_clause(raw)
        if clause is not None and clause not in seen:
            seen.add(clause)
            initial_list.append(clause)
    initial = tuple(initial_list)
    all_clauses = list(initial)
    derivations: list[Derivation] = []
    empty_index = next((i for i, c in enumerate(all_clauses) if not c), None)
    exhausted = False
    i = 0
    while i < len(all_clauses) and empty_index is None and not exhausted:
        left = all_clauses[i]
        for j in range(i):
            right = all_clauses[j]
            for pivot in left:
                if -pivot not in right:
                    continue
                resolvent = resolve_at(left, right, pivot)
                if resolvent is None or resolvent in seen or len(resolvent) > max_width:
                    continue
                # Subsumption by an already available stronger clause is redundant.
                new_literals = set(resolvent)
                if any(set(existing) <= new_literals for existing in all_clauses):
                    continue
                index = len(all_clauses)
                all_clauses.append(resolvent)
                seen.add(resolvent)
                derivations.append(Derivation(resolvent, i, j, pivot))
                if not resolvent:
                    empty_index = index
                    break
                if len(derivations) >= max_derived:
                    exhausted = True
                    break
            if empty_index is not None or exhausted:
                break
        i += 1
    return ResolutionClosure(initial, all_clauses, derivations, empty_index, exhausted)


def verify_closure(closure: ResolutionClosure) -> bool:
    available = list(closure.initial)
    for derivation in closure.derivations:
        if derivation.left >= len(available) or derivation.right >= len(available):
            return False
        expected = resolve_at(
            available[derivation.left], available[derivation.right], derivation.pivot
        )
        if expected != derivation.clause:
            return False
        if len(available) >= len(closure.clauses) or closure.clauses[len(available)] != expected:
            return False
        available.append(expected)
    return available == closure.clauses


def target_witness(closure: ResolutionClosure, target: Clause) -> int | None:
    target_literals = set(target)
    for index, clause in enumerate(closure.clauses):
        if set(clause) <= target_literals:
            return index
    return None


def relation_witnesses(
    closure: ResolutionClosure, u: int, v: int, opposite: bool
) -> tuple[int, int] | None:
    targets = ((u, v), (-u, -v)) if opposite else ((-u, v), (u, -v))
    first = target_witness(closure, canon_clause(targets[0]) or ())
    second = target_witness(closure, canon_clause(targets[1]) or ())
    if first is None or second is None:
        return None
    return first, second


class ParityUnion:
    def __init__(self, ordered_vars: Sequence[int]) -> None:
        self.parent = {v: v for v in ordered_vars}
        self.parity = {v: False for v in ordered_vars}

    def find(self, var: int) -> tuple[int, bool]:
        parent = self.parent[var]
        if parent == var:
            return var, False
        root, parent_parity = self.find(parent)
        self.parity[var] = self.parity[var] != parent_parity
        self.parent[var] = root
        return root, self.parity[var]

    def union(self, u: int, v: int, opposite: bool) -> bool:
        ru, pu = self.find(u)
        rv, pv = self.find(v)
        if ru == rv:
            return (pu != pv) == opposite
        self.parent[ru] = rv
        self.parity[ru] = (pu != pv) != opposite
        return True

    def mapping(self) -> VariableMap:
        return {var: self.find(var) for var in self.parent}


@dataclass
class CertifiedResolutionResult:
    status: str
    reason: str
    candidate: Model | None
    candidate_verifies: bool
    triggers: int
    merges: int
    certified_relations: int
    resolution_clauses: int
    proof_verification_failures: int
    max_block_after: int
    bit_guesses: int


def resolution_rule(
    nvars: int,
    clauses: Sequence[Clause],
    max_derived: int = 800,
    max_width: int | None = None,
) -> CertifiedResolutionResult:
    original = tuple(tuple(c) for c in clauses)
    residual = original
    cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
    max_width = max_width or nvars
    triggers = merges = relations = resolution_clauses = failures = 0
    max_block_after = 0

    for input_var in range(1, nvars + 1):
        if any(len(c) == 0 for c in residual):
            return outcome("UNSAT", "empty residual clause", None, False, triggers, merges,
                           relations, resolution_clauses, failures, max_block_after)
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
            return outcome("UNSAT", "exact local UNSAT", None, False, triggers, merges,
                           relations, resolution_clauses, failures, max_block_after)

        closure = resolution_closure(residual, max_derived, max_width)
        resolution_clauses += len(closure.derivations)
        if not verify_closure(closure):
            failures += 1
            return outcome("ABORTED", "resolution proof verification failed", None, False,
                           triggers, merges, relations, resolution_clauses, failures, max_block_after)
        if closure.empty_index is not None:
            return outcome("UNSAT", "bounded resolution refutation of full residual", None,
                           False, triggers, merges, relations, resolution_clauses,
                           failures, max_block_after)

        union = ParityUnion(block_vars)
        certified_any = False
        for u, v in combinations(block_vars, 2):
            for opposite in (False, True):
                witnesses = relation_witnesses(closure, u, v, opposite)
                if witnesses is None:
                    continue
                # Both target clauses are present or derived in the verified closure.
                if not union.union(u, v, opposite):
                    return outcome("UNSAT", "certified contradictory equivalence relations",
                                   None, False, triggers, merges, relations,
                                   resolution_clauses, failures, max_block_after)
                relations += 1
                certified_any = True
        if not certified_any:
            return outcome("ABORTED", "no resolution-certified merge; seven-clause cap unmet",
                           None, False, triggers, merges, relations, resolution_clauses,
                           failures, max_block_after)

        local_mapping = union.mapping()
        residual, step_mapping = rewrite_cnf(nvars, residual, local_mapping)
        cumulative = compose_mapping(cumulative, step_mapping)
        merges += 1
        new_boundary, _ = cumulative[input_var]
        new_block = incident_block(residual, new_boundary)
        max_block_after = max(max_block_after, len(new_block))
        if len(new_block) > 7:
            return outcome("ABORTED", "certified merges did not meet seven-clause cap",
                           None, False, triggers, merges, relations, resolution_clauses,
                           failures, max_block_after)

    representatives = sorted({rep for rep, _ in cumulative.values()})
    final_models = satisfying_models(residual, representatives)
    if not final_models:
        return outcome("UNSAT", "exact final UNSAT after certified equivalences", None,
                       False, triggers, merges, relations, resolution_clauses,
                       failures, max_block_after)
    candidate = lift_model(final_models[0], cumulative)
    verified = verify(original, candidate)
    return outcome("SAT" if verified else "ABORTED", "final residual model", candidate,
                   verified, triggers, merges, relations, resolution_clauses,
                   failures, max_block_after)


def outcome(
    status: str, reason: str, candidate: Model | None, verified: bool,
    triggers: int, merges: int, relations: int, resolution_clauses: int,
    failures: int, max_block: int,
) -> CertifiedResolutionResult:
    return CertifiedResolutionResult(
        status, reason, candidate, verified, triggers, merges, relations,
        resolution_clauses, failures, max_block, 0
    )


def print_structured(name: str, nvars: int, clauses: Sequence[Clause]) -> None:
    models = satisfying_models(clauses, list(range(1, nvars + 1)))
    result = resolution_rule(nvars, clauses)
    print(f"{name}: original SAT={bool(models)}, models={len(models)}")
    print(
        f"  resolution rule={result.status}; reason={result.reason}; "
        f"triggers={result.triggers}; merges={result.merges}; relations={result.certified_relations}; "
        f"derived={result.resolution_clauses}; proof failures={result.proof_verification_failures}; "
        f"max block={result.max_block_after}; verifies={result.candidate_verifies}"
    )


def random_tests(target: int = 200) -> None:
    rng = random.Random(20261228)
    stats = {
        "instances": 0,
        "original SAT": 0,
        "original UNSAT": 0,
        "SAT returned": 0,
        "UNSAT returned": 0,
        "ABORTED": 0,
        "false SAT": 0,
        "false UNSAT": 0,
        "bad lifted candidate": 0,
        "certified relations": 0,
        "certified merges": 0,
        "resolution derivations": 0,
        "proof verification failures": 0,
        "runs with certified merges": 0,
        "merged runs meeting clause cap": 0,
        "abort: no certified merge": 0,
        "abort: clause cap after merge": 0,
        "SAT originals aborted": 0,
        "UNSAT originals aborted": 0,
        "bit guesses": 0,
    }
    while stats["instances"] < target:
        nvars = rng.randint(4, 7)
        clauses = random_exact3(nvars, rng.randint(8, 16), rng)
        models = satisfying_models(clauses, list(range(1, nvars + 1)))
        result = resolution_rule(nvars, clauses)
        stats["instances"] += 1
        stats["original SAT" if models else "original UNSAT"] += 1
        stats["certified relations"] += result.certified_relations
        stats["certified merges"] += result.merges
        stats["resolution derivations"] += result.resolution_clauses
        stats["proof verification failures"] += result.proof_verification_failures
        stats["bit guesses"] += result.bit_guesses
        stats["runs with certified merges"] += int(result.merges > 0)
        stats["merged runs meeting clause cap"] += int(
            result.merges > 0 and result.max_block_after <= 7
        )
        if result.status == "SAT":
            stats["SAT returned"] += 1
            if not models:
                stats["false SAT"] += 1
            if not result.candidate_verifies:
                stats["bad lifted candidate"] += 1
        elif result.status == "UNSAT":
            stats["UNSAT returned"] += 1
            if models:
                stats["false UNSAT"] += 1
        elif result.status == "ABORTED":
            stats["ABORTED"] += 1
            stats["SAT originals aborted" if models else "UNSAT originals aborted"] += 1
            if "no resolution-certified merge" in result.reason:
                stats["abort: no certified merge"] += 1
            elif "seven-clause cap" in result.reason:
                stats["abort: clause cap after merge"] += 1
        else:
            raise AssertionError("unknown status")
    print("bounded-resolution certificate random tests:")
    for key, value in stats.items():
        print(f"  {key}: {value}")


def parity_union_self_test() -> None:
    union = ParityUnion((1, 2, 3))
    if not union.union(1, 2, False) or not union.union(2, 3, True):
        raise AssertionError("valid parity unions rejected")
    _, p1 = union.find(1)
    _, p3 = union.find(3)
    if (p1 != p3) is not True:
        raise AssertionError("transitive parity is wrong")
    if union.union(1, 3, False):
        raise AssertionError("contradictory parity union accepted")


def main() -> None:
    parity_union_self_test()
    nvars, clauses = unique_counterexample()
    print_structured("unique-model exact-3CNF", nvars, clauses)
    parity = parity_triangle_counterexample()
    print_structured("odd parity triangle", max(variables(parity)), parity)
    random_tests()
    print("bounded resolution certificate run complete")


if __name__ == "__main__":
    main()
