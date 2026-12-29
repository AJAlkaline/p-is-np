"""Test iterated 7-new/7N exact elimination and search for schedule obstructions."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations, product
import json
from pathlib import Path
import random
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import (
    Clause,
    centered_block_sat,
    incident_block,
    variables,
    verify,
)
from consolidation_validation_20261228.consolidation_validator import (
    Model,
    random_exact3,
    satisfying_models,
)
from resolution_certificate_20261228.resolution_certificate import canon_clause
from resolution_scaling_20261228.resolution_scaling import make_corpus


@dataclass
class Elimination:
    before: tuple[Clause, ...]
    after: tuple[Clause, ...]
    target: int
    positive: int
    negative: int
    candidate_pairs: int
    nontautological_resolvents: int
    unique_resolvents: int
    new_clauses: int
    deleted_clauses: int
    total_after: int
    max_width_after: int


@dataclass
class RunResult:
    status: str
    reason: str
    steps: int
    max_new: int
    max_total: int
    max_width: int
    candidate_pairs: int
    model: Model | None
    history: list[Elimination]


def eliminate(clauses: Sequence[Clause], target: int) -> Elimination:
    """Exact existential variable elimination with explicit growth measurements."""
    before = tuple(clauses)
    positive = [clause for clause in before if target in clause]
    negative = [clause for clause in before if -target in clause]
    rest = {
        clause for clause in before
        if target not in {abs(lit) for lit in clause}
    }
    nontautological = 0
    resolvents: set[Clause] = set()
    for left in positive:
        for right in negative:
            resolvent = canon_clause(
                tuple(lit for lit in left if lit != target)
                + tuple(lit for lit in right if lit != -target)
            )
            if resolvent is not None:
                nontautological += 1
                resolvents.add(resolvent)
    rewritten = rest | resolvents
    ordered = sorted(rewritten, key=lambda clause: (len(clause), clause))
    reduced: list[Clause] = []
    for clause in ordered:
        literals = set(clause)
        if any(set(existing) <= literals for existing in reduced):
            continue
        reduced = [existing for existing in reduced if not literals <= set(existing)]
        reduced.append(clause)
    after = tuple(sorted(reduced, key=lambda clause: (len(clause), clause)))
    return Elimination(
        before=before,
        after=after,
        target=target,
        positive=len(positive),
        negative=len(negative),
        candidate_pairs=len(positive) * len(negative),
        nontautological_resolvents=nontautological,
        unique_resolvents=len(resolvents),
        new_clauses=len(set(after) - set(before)),
        deleted_clauses=len(set(before) - set(after)),
        total_after=len(after),
        max_width_after=max((len(clause) for clause in after), default=0),
    )


def lift_history(history: Sequence[Elimination]) -> Model | None:
    """Reconstruct an assignment in reverse elimination order."""
    model: Model = {}
    for step in reversed(history):
        other_vars = variables(step.before) - {step.target}
        assert other_vars <= set(model), (step.target, other_vars - set(model))
        chosen: bool | None = None
        for value in (False, True):
            candidate = {**model, step.target: value}
            if verify(step.before, candidate):
                chosen = value
                break
        if chosen is None:
            raise AssertionError(("exact elimination lifting failed", step.target))
        model[step.target] = chosen
    return model


def iterated_rule(nvars: int, clauses: Sequence[Clause]) -> RunResult:
    """Greedily choose the least-new exact elimination that meets both bounds."""
    original = tuple(tuple(clause) for clause in clauses)
    residual = original
    remaining = list(range(1, nvars + 1))
    history: list[Elimination] = []
    candidate_pairs = 0
    max_new = 0
    max_total = len(residual)
    max_width = max((len(clause) for clause in residual), default=0)
    if len(residual) > 7 * nvars:
        return RunResult("ABORTED", "initial 7N bound failed", 0, 0, len(residual),
                         max_width, 0, None, history)

    while remaining:
        if any(len(clause) == 0 for clause in residual):
            model = None if len(history) < nvars else lift_history(history)
            return RunResult("UNSAT", "empty clause after exact elimination", len(history),
                             max_new, max_total, max_width, candidate_pairs, model, history)
        candidates: list[Elimination] = []
        for target in remaining:
            step = eliminate(residual, target)
            candidate_pairs += step.candidate_pairs
            if step.new_clauses <= 7 and step.total_after <= 7 * nvars:
                candidates.append(step)
        if not candidates:
            return RunResult("ABORTED", "no elimination meets 7-new/7N-total",
                             len(history), max_new, max_total, max_width,
                             candidate_pairs, None, history)
        step = min(candidates, key=lambda item: (
            item.new_clauses, item.total_after, item.max_width_after, item.target
        ))
        history.append(step)
        remaining.remove(step.target)
        residual = step.after
        max_new = max(max_new, step.new_clauses)
        max_total = max(max_total, step.total_after)
        max_width = max(max_width, step.max_width_after)

    if any(len(clause) == 0 for clause in residual):
        return RunResult("UNSAT", "exact empty residual refutation", len(history),
                         max_new, max_total, max_width, candidate_pairs, None, history)
    assert not residual
    model = lift_history(history)
    assert model is not None and verify(original, model)
    return RunResult("SAT", "exact empty residual and lifted model", len(history),
                     max_new, max_total, max_width, candidate_pairs, model, history)


def explicit_wide_elimination() -> tuple[int, tuple[Clause, ...]]:
    """Four positive and four negative exact-3 clauses give sixteen resolvents."""
    clauses: list[Clause] = []
    variable = 2
    positive_support: list[tuple[int, int]] = []
    negative_support: list[tuple[int, int]] = []
    for _ in range(4):
        positive_support.append((variable, variable + 1))
        variable += 2
    for _ in range(4):
        negative_support.append((variable, variable + 1))
        variable += 2
    for left, right in positive_support:
        clauses.append((1, left, right))
    for left, right in negative_support:
        clauses.append((-1, left, right))
    return variable - 1, tuple(clauses)


def regular_balanced_formula(
    nvars: int, rng: random.Random, max_backtracks: int = 200000
) -> tuple[Clause, ...] | None:
    """Random exact-3CNF with four positive and four negative occurrences per variable.

    Every generated clause contains a positive literal, so all-True is a planted model.
    Randomized backtracking avoids repeated variables and duplicate clauses.
    """
    assert nvars % 3 == 0
    required = {literal: 4 for var in range(1, nvars + 1) for literal in (var, -var)}
    total = sum(required.values())
    clause_count = total // 3
    clauses: list[Clause] = []
    seen: set[Clause] = set()
    backtracks = 0

    def search() -> bool:
        nonlocal backtracks
        if len(clauses) == clause_count:
            return not any(required.values())
        pool = [literal for literal, count in required.items() for _ in range(count)]
        attempts = 0
        while attempts < 100 and backtracks < max_backtracks:
            attempts += 1
            selected = rng.sample(pool, 3)
            if len({abs(literal) for literal in selected}) != 3:
                continue
            if not any(literal > 0 for literal in selected):
                continue
            clause = tuple(sorted(selected, key=lambda lit: (abs(lit), lit < 0)))
            if clause in seen:
                continue
            for literal in selected:
                required[literal] -= 1
            clauses.append(clause)
            seen.add(clause)
            if search():
                return True
            seen.remove(clause)
            clauses.pop()
            for literal in selected:
                required[literal] += 1
            backtracks += 1
        return False

    return tuple(clauses) if search() else None


def find_regular_obstruction() -> tuple[int, tuple[Clause, ...], list[Elimination]]:
    """Find a SAT instance where every first exact elimination emits more than seven."""
    for seed in range(20261228, 20262228):
        formula = regular_balanced_formula(12, random.Random(seed))
        if formula is None:
            continue
        steps = [eliminate(formula, var) for var in range(1, 13)]
        if min(step.new_clauses for step in steps) <= 7:
            continue
        assert all(step.positive == 4 and step.negative == 4 for step in steps)
        assert verify(formula, {var: True for var in range(1, 13)})
        assert all(len(incident_block(formula, var)) == 8 for var in range(1, 13))
        assert all(centered_block_sat(incident_block(formula, var), var)
                   for var in range(1, 13))
        return seed, formula, steps
    raise AssertionError("no regular first-step obstruction found in seed range")


def check_small_corpus() -> dict[str, object]:
    counts = {"SAT": 0, "UNSAT": 0, "ABORTED": 0}
    max_new = max_total = max_width = 0
    aborts: list[int] = []
    for index, (nvars, clauses, models) in enumerate(make_corpus()):
        result = iterated_rule(nvars, clauses)
        counts[result.status] += 1
        if result.status == "ABORTED":
            aborts.append(index)
        elif result.status == "SAT":
            assert models and result.model is not None and verify(clauses, result.model)
        else:
            assert not models
        max_new = max(max_new, result.max_new)
        max_total = max(max_total, result.max_total)
        max_width = max(max_width, result.max_width)
    return {
        **counts,
        "aborts": aborts,
        "max_new": max_new,
        "max_total": max_total,
        "max_width": max_width,
    }


def planted_exact3(nvars: int, count: int, rng: random.Random) -> tuple[Clause, ...]:
    pool = [
        tuple(var if sign else -var for var, sign in zip(vertices, signs))
        for vertices in combinations(range(1, nvars + 1), 3)
        for signs in product((False, True), repeat=3)
        if any(signs)  # all-True is a planted model
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


def check_planted_scaling() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for nvars in (10, 20, 30, 40):
        rng = random.Random(20261228 + nvars)
        statuses = {"SAT": 0, "ABORTED": 0}
        max_new = max_total = max_width = 0
        abort_steps: list[int] = []
        for _ in range(20):
            clauses = planted_exact3(nvars, 3 * nvars, rng)
            assert verify(clauses, {var: True for var in range(1, nvars + 1)})
            result = iterated_rule(nvars, clauses)
            assert result.status in statuses
            statuses[result.status] += 1
            if result.status == "SAT":
                assert result.model is not None and verify(clauses, result.model)
            else:
                abort_steps.append(result.steps)
            max_new = max(max_new, result.max_new)
            max_total = max(max_total, result.max_total)
            max_width = max(max_width, result.max_width)
        rows.append({
            "nvars": nvars,
            "instances": 20,
            "clauses": 3 * nvars,
            **statuses,
            "abort_steps": abort_steps,
            "max_new": max_new,
            "max_total": max_total,
            "max_width": max_width,
        })
    return rows


def main() -> None:
    wide_n, wide = explicit_wide_elimination()
    wide_step = eliminate(wide, 1)
    assert wide_n == 17 and len(wide) == 8
    assert wide_step.new_clauses == 16 and wide_step.unique_resolvents == 16
    assert wide_step.max_width_after == 4
    assert centered_block_sat(wide, 1)

    seed, regular, regular_steps = find_regular_obstruction()
    regular_run = iterated_rule(12, regular)
    assert regular_run.status == "ABORTED" and regular_run.steps == 0

    small = check_small_corpus()
    planted = check_planted_scaling()
    output = {
        "explicit_wide": {
            "nvars": wide_n,
            "clauses": wide,
            "new_clauses": wide_step.new_clauses,
            "total_after": wide_step.total_after,
            "width_after": wide_step.max_width_after,
        },
        "regular_obstruction": {
            "seed": seed,
            "nvars": 12,
            "clauses": regular,
            "planted_model": "all True",
            "minimum_first_step_new": min(step.new_clauses for step in regular_steps),
            "maximum_first_step_new": max(step.new_clauses for step in regular_steps),
            "first_step_details": [
                {
                    "target": step.target,
                    "new": step.new_clauses,
                    "raw_pairs": step.candidate_pairs,
                    "unique_resolvents": step.unique_resolvents,
                    "total_after": step.total_after,
                }
                for step in regular_steps
            ],
        },
        "small_corpus": small,
        "planted_scaling": planted,
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("explicit over-7 locally SAT elimination:")
    print(f"  variables={wide_n}, clauses={len(wide)}, new={wide_step.new_clauses}, "
          f"total_after={wide_step.total_after}, width_after={wide_step.max_width_after}")
    print(f"regular obstruction seed={seed}: every variable has 8 incident clauses; "
          f"minimum first-step new={min(step.new_clauses for step in regular_steps)}, "
          f"maximum={max(step.new_clauses for step in regular_steps)}")
    print("small deterministic corpus:")
    for key, value in small.items():
        print(f"  {key}: {value}")
    print("planted exact-3 scaling:")
    for row in planted:
        print(f"  {row}")
    print(f"wrote {destination.name}")
    print("all returned verdicts, elimination lifts, and counterexample properties checked")


if __name__ == "__main__":
    main()
