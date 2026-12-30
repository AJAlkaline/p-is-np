"""Test model-free functional definitions on the exact-elimination obstruction."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations, product
import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause, verify
from consolidation_validation_20261228.consolidation_validator import Model, satisfying_models
from resolution_certificate_20261228.resolution_certificate import (
    ResolutionClosure,
    canon_clause,
    resolution_closure,
    target_witness,
    verify_closure,
)


@dataclass(frozen=True)
class FunctionDefinition:
    target: int
    sources: tuple[int, ...]
    table: tuple[bool, ...]
    witnesses: tuple[int, ...]

    def index(self, model: Model) -> int:
        index = 0
        for var in self.sources:
            index = (index << 1) | int(model[var])
        return index

    def evaluate(self, model: Model) -> bool:
        return self.table[self.index(model)]

    def as_json(self) -> dict[str, object]:
        return {
            "target": self.target,
            "sources": self.sources,
            "table": self.table,
            "witnesses": self.witnesses,
        }


def source_blocking(sources: tuple[int, ...], bits: tuple[bool, ...]) -> tuple[int, ...]:
    return tuple(-var if bit else var for var, bit in zip(sources, bits))


def discover_definition(
    closure: ResolutionClosure, target: int, sources: tuple[int, ...]
) -> FunctionDefinition | None:
    """Discover a definition solely from certified resolution clauses."""
    table: list[bool] = []
    witnesses: list[int] = []
    for bits in product((False, True), repeat=len(sources)):
        blocking = source_blocking(sources, bits)
        positive = canon_clause(blocking + (target,)) or ()
        negative = canon_clause(blocking + (-target,)) or ()
        positive_witness = target_witness(closure, positive)
        negative_witness = target_witness(closure, negative)
        if positive_witness is None and negative_witness is None:
            return None
        # If both are present, this source pattern is impossible; either completion works.
        value = positive_witness is not None
        witness = positive_witness if positive_witness is not None else negative_witness
        assert witness is not None
        table.append(value)
        witnesses.append(witness)
    return FunctionDefinition(target, sources, tuple(table), tuple(witnesses))


def semantic_definition(
    models: Sequence[Model], target: int, sources: tuple[int, ...]
) -> tuple[bool, ...] | None:
    """Exhaustive diagnostic: does a semantic functional dependency exist?"""
    values: list[set[bool]] = [set() for _ in range(1 << len(sources))]
    for model in models:
        index = 0
        for var in sources:
            index = (index << 1) | int(model[var])
        values[index].add(model[target])
        if len(values[index]) > 1:
            return None
    return tuple(next(iter(bucket), False) for bucket in values)


def substitute_definition(
    clauses: Sequence[Clause], definition: FunctionDefinition
) -> tuple[Clause, ...]:
    """Exactly replace target by its table and convert every affected clause to CNF."""
    rewritten: set[Clause] = set()
    source_set = set(definition.sources)
    for clause in clauses:
        if definition.target not in {abs(lit) for lit in clause}:
            rewritten.add(clause)
            continue
        support = sorted(({abs(lit) for lit in clause} - {definition.target}) | source_set)
        for bits in product((False, True), repeat=len(support)):
            model = dict(zip(support, bits))
            model[definition.target] = definition.evaluate(model)
            if verify((clause,), model):
                continue
            blocking = tuple(-var if model[var] else var for var in support)
            canonical = canon_clause(blocking)
            assert canonical is not None
            rewritten.add(canonical)
    ordered = sorted(rewritten, key=lambda clause: (len(clause), clause))
    reduced: list[Clause] = []
    for clause in ordered:
        literals = set(clause)
        if any(set(existing) <= literals for existing in reduced):
            continue
        reduced = [existing for existing in reduced if not literals <= set(existing)]
        reduced.append(clause)
    return tuple(sorted(reduced, key=lambda clause: (len(clause), clause)))


def verify_substitution(
    original: tuple[Clause, ...],
    rewritten: tuple[Clause, ...],
    definition: FunctionDefinition,
    original_models: Sequence[Model],
) -> None:
    remaining = [var for var in range(1, max(max(abs(lit) for c in original for lit in c), definition.target) + 1)
                 if var != definition.target]
    rewritten_models = satisfying_models(rewritten, remaining)
    projected = [
        {var: value for var, value in model.items() if var != definition.target}
        for model in original_models
    ]
    assert all(model in rewritten_models for model in projected)
    for model in rewritten_models:
        lifted = dict(model)
        lifted[definition.target] = definition.evaluate(model)
        assert verify(original, lifted)


def measure_definitions(
    closure: ResolutionClosure,
    original: tuple[Clause, ...],
    models: Sequence[Model],
    nvars: int,
    arity: int,
) -> dict[str, object]:
    certified_count = qualifying_count = 0
    best_key: tuple[int, int, int, int, tuple[int, ...]] | None = None
    best_definition: FunctionDefinition | None = None
    best_residual: tuple[Clause, ...] | None = None
    for target in range(1, nvars + 1):
        for sources in combinations([var for var in range(1, nvars + 1) if var != target], arity):
            definition = discover_definition(closure, target, sources)
            if definition is None:
                continue
            certified_count += 1
            assert all(model[target] == definition.evaluate(model) for model in models)
            rewritten = substitute_definition(original, definition)
            new = len(set(rewritten) - set(original))
            total = len(rewritten)
            width = max((len(clause) for clause in rewritten), default=0)
            qualifying = new <= 7 and total <= 7 * nvars
            qualifying_count += int(qualifying)
            key = (new, total, width, target, sources)
            if best_key is None or key < best_key:
                best_key = key
                best_definition = definition
                best_residual = rewritten
    if best_definition is not None and best_residual is not None:
        verify_substitution(original, best_residual, best_definition, models)
    return {
        "arity": arity,
        "certified_definitions": certified_count,
        "qualifying_definitions": qualifying_count,
        "best_new": best_key[0] if best_key else None,
        "best_total": best_key[1] if best_key else None,
        "best_width": best_key[2] if best_key else None,
        "best_definition": best_definition.as_json() if best_definition else None,
        "best_residual": best_residual,
        "best_within_7_new": best_key[0] <= 7 if best_key else False,
        "best_within_7N": best_key[1] <= 7 * nvars if best_key else False,
        "best_exhaustively_verified": best_definition is not None,
    }


def measure_semantic_definitions(
    original: tuple[Clause, ...], models: Sequence[Model], nvars: int, arity: int
) -> dict[str, object]:
    """Measure every semantic dependency, independent of certificate availability."""
    count = qualifying_count = 0
    best_key: tuple[int, int, int, int, tuple[int, ...]] | None = None
    best_definition: FunctionDefinition | None = None
    best_residual: tuple[Clause, ...] | None = None
    for target in range(1, nvars + 1):
        for sources in combinations([var for var in range(1, nvars + 1) if var != target], arity):
            table = semantic_definition(models, target, sources)
            if table is None:
                continue
            count += 1
            definition = FunctionDefinition(target, sources, table, ())
            rewritten = substitute_definition(original, definition)
            new = len(set(rewritten) - set(original))
            total = len(rewritten)
            width = max((len(clause) for clause in rewritten), default=0)
            qualifying_count += int(new <= 7 and total <= 7 * nvars)
            key = (new, total, width, target, sources)
            if best_key is None or key < best_key:
                best_key = key
                best_definition = definition
                best_residual = rewritten
    if best_definition is not None and best_residual is not None:
        verify_substitution(original, best_residual, best_definition, models)
    return {
        "definitions": count,
        "qualifying_definitions": qualifying_count,
        "best_new": best_key[0] if best_key else None,
        "best_total": best_key[1] if best_key else None,
        "best_width": best_key[2] if best_key else None,
        "best_definition": best_definition.as_json() if best_definition else None,
        "best_residual": best_residual,
        "best_exhaustively_verified": best_definition is not None,
    }


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    source = root / "iterated_elimination_20261228" / "results.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    obstruction = data["regular_obstruction"]
    nvars = int(obstruction["nvars"])
    original = tuple(tuple(int(lit) for lit in clause) for clause in obstruction["clauses"])
    ordered_vars = list(range(1, nvars + 1))
    models = satisfying_models(original, ordered_vars)
    assert models and verify(original, {var: True for var in ordered_vars})

    semantic: dict[str, object] = {}
    for arity in (2, 3):
        semantic[str(arity)] = measure_semantic_definitions(
            original, models, nvars, arity
        )

    forced = {
        var: models[0][var] for var in ordered_vars
        if all(model[var] == models[0][var] for model in models)
    }

    runs: list[dict[str, object]] = []
    for budget in (800, 3200):
        closure = resolution_closure(original, budget, nvars)
        assert verify_closure(closure)
        run: dict[str, object] = {
            "budget": budget,
            "derivations": len(closure.derivations),
            "clauses_in_closure": len(closure.clauses),
            "budget_exhausted": closure.budget_exhausted,
            "empty_clause": closure.empty_index is not None,
            "certified_units": [clause[0] for clause in closure.clauses if len(clause) == 1],
        }
        for arity in (2, 3):
            run[f"arity_{arity}"] = measure_definitions(
                closure, original, models, nvars, arity
            )
        runs.append(run)
        # If there is no semantic dependency, no larger proof budget can create one.
        if all(int(semantic[str(arity)]["definitions"]) == 0 for arity in (2, 3)):
            break

    output = {
        "source_counterexample": str(source),
        "nvars": nvars,
        "original_clauses": len(original),
        "original_model_count": len(models),
        "semantic_forced_variables": forced,
        "semantic_definitions": semantic,
        "resolution_runs": runs,
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"obstruction models: {len(models)}; forced variables: {len(forced)}")
    for arity in (2, 3):
        semantic_run = semantic[str(arity)]
        print(f"semantic arity-{arity} definitions: {semantic_run['definitions']}, "
              f"qualifying={semantic_run['qualifying_definitions']}, "
              f"best_new={semantic_run['best_new']}, best_total={semantic_run['best_total']}")
    for run in runs:
        print(f"resolution budget {run['budget']}: derivations={run['derivations']}, "
              f"exhausted={run['budget_exhausted']}, units={len(run['certified_units'])}")
        for arity in (2, 3):
            result = run[f"arity_{arity}"]
            print(f"  arity {arity}: certified={result['certified_definitions']}, "
                  f"qualifying={result['qualifying_definitions']}, "
                  f"best_new={result['best_new']}, best_total={result['best_total']}")
    print(f"wrote {destination.name}")
    print("all discovered definitions and best substitutions checked exhaustively")


if __name__ == "__main__":
    main()
