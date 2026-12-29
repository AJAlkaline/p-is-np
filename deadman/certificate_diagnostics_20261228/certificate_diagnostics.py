"""Diagnose no-relation aborts and test broader exact residual certificates."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations, product
import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import (
    Clause,
    incident_block,
    simplify,
    variables,
    verify,
)
from consolidation_validation_20261228.consolidation_validator import (
    Model,
    VariableMap,
    consolidation_map,
    lift_model,
    rewrite_cnf,
    satisfying_models,
)
from symbolic_consolidation_20261228.symbolic_pipeline import compose_mapping
from resolution_certificate_20261228.resolution_certificate import (
    ParityUnion,
    ResolutionClosure,
    canon_clause,
    relation_witnesses,
    resolution_closure,
    target_witness,
    verify_closure,
)
from resolution_scaling_20261228.resolution_scaling import make_corpus


@dataclass
class AbortState:
    case: int
    nvars: int
    original: tuple[Clause, ...]
    residual: tuple[Clause, ...]
    cumulative: VariableMap
    input_var: int
    boundary: int
    block: tuple[Clause, ...]
    block_vars: list[int]
    active: list[int]
    closure: ResolutionClosure


@dataclass(frozen=True)
class Definition:
    target: int
    left: int
    right: int
    table: tuple[bool, bool, bool, bool]
    certified: bool

    def evaluate(self, left: bool, right: bool) -> bool:
        return self.table[(int(left) << 1) | int(right)]


def capture_no_relation_states() -> list[AbortState]:
    """Replay nonlocal budget-800 runs and retain exactly the no-relation states."""
    states: list[AbortState] = []
    for case, (nvars, clauses, _models) in enumerate(make_corpus()):
        original = tuple(tuple(c) for c in clauses)
        residual = original
        cumulative: VariableMap = {var: (var, False) for var in range(1, nvars + 1)}
        for input_var in range(1, nvars + 1):
            if any(len(c) == 0 for c in residual) or not residual:
                break
            boundary, _ = cumulative[input_var]
            if boundary not in variables(residual):
                continue
            block = incident_block(residual, boundary)
            if len(block) <= 7:
                continue
            block_vars = sorted(variables(block))
            if not satisfying_models(block, block_vars):
                break
            closure = resolution_closure(residual, 800, nvars)
            assert verify_closure(closure)
            if closure.empty_index is not None:
                break
            active = sorted(variables(residual))
            pairs = sorted({
                (min(u, v), max(u, v))
                for u in block_vars for v in active if u != v
            })
            union = ParityUnion(active)
            certified_any = False
            for u, v in pairs:
                for opposite in (False, True):
                    if relation_witnesses(closure, u, v, opposite) is None:
                        continue
                    assert union.union(u, v, opposite)
                    certified_any = True
            if not certified_any:
                states.append(AbortState(
                    case, nvars, original, residual, cumulative, input_var,
                    boundary, block, block_vars, active, closure,
                ))
                break
            residual, step_mapping = rewrite_cnf(nvars, residual, union.mapping())
            cumulative = compose_mapping(cumulative, step_mapping)
            new_boundary, _ = cumulative[input_var]
            if len(incident_block(residual, new_boundary)) > 7:
                break
    assert len(states) == 59, len(states)
    return states


def forced_literals(models: Sequence[Model], ordered_vars: Sequence[int]) -> dict[int, bool]:
    return {
        var: models[0][var]
        for var in ordered_vars
        if all(model[var] == models[0][var] for model in models)
    }


def parity_relations(
    models: Sequence[Model], ordered_vars: Sequence[int]
) -> dict[tuple[int, int], bool]:
    relations: dict[tuple[int, int], bool] = {}
    for u, v in combinations(ordered_vars, 2):
        same = all(model[u] == model[v] for model in models)
        opposite = all(model[u] != model[v] for model in models)
        assert not (same and opposite)
        if same or opposite:
            relations[(u, v)] = opposite
    return relations


def definition_table(
    models: Sequence[Model], target: int, left: int, right: int
) -> tuple[bool, bool, bool, bool] | None:
    """Return a two-input definition if all residual models semantically entail it."""
    table: list[bool] = []
    for left_bit, right_bit in product((False, True), repeat=2):
        values = {
            model[target]
            for model in models
            if model[left] == left_bit and model[right] == right_bit
        }
        if len(values) > 1:
            return None
        # An impossible input pattern can be completed arbitrarily.
        table.append(next(iter(values), False))
    return tuple(table)  # type: ignore[return-value]


def essential_two_input(models: Sequence[Model], definition: Definition) -> bool:
    """Exclude definitions that are actually constant or unary on reachable inputs."""
    depends_left = depends_right = False
    for first in models:
        for second in models:
            if first[definition.target] == second[definition.target]:
                continue
            if (first[definition.right] == second[definition.right]
                    and first[definition.left] != second[definition.left]):
                depends_left = True
            if (first[definition.left] == second[definition.left]
                    and first[definition.right] != second[definition.right]):
                depends_right = True
    return depends_left and depends_right


def definition_clauses(definition: Definition) -> tuple[Clause, ...]:
    """Four clauses encoding target = table(left,right), including unreachable inputs."""
    result = []
    for left_bit, right_bit in product((False, True), repeat=2):
        target_bit = definition.evaluate(left_bit, right_bit)
        result.append(tuple(sorted((
            -definition.left if left_bit else definition.left,
            -definition.right if right_bit else definition.right,
            definition.target if target_bit else -definition.target,
        ), key=lambda lit: (abs(lit), lit < 0))))
    return tuple(result)


def certified_definition(
    closure: ResolutionClosure,
    models: Sequence[Model],
    target: int,
    left: int,
    right: int,
) -> Definition | None:
    table = definition_table(models, target, left, right)
    if table is None:
        return None
    candidate = Definition(target, left, right, table, False)
    if any(target_witness(closure, clause) is None for clause in definition_clauses(candidate)):
        return None
    return Definition(target, left, right, table, True)


def substitute_definition(
    clauses: Sequence[Clause], definition: Definition
) -> tuple[Clause, ...]:
    """Exactly replace target by its two-input table, converting each clause to CNF."""
    rewritten: set[Clause] = set()
    for clause in clauses:
        if definition.target not in {abs(lit) for lit in clause}:
            rewritten.add(clause)
            continue
        support = sorted(({abs(lit) for lit in clause} - {definition.target})
                         | {definition.left, definition.right})
        for bits in product((False, True), repeat=len(support)):
            model = dict(zip(support, bits))
            model[definition.target] = definition.evaluate(
                model[definition.left], model[definition.right]
            )
            if verify((clause,), model):
                continue
            blocking = tuple(
                -var if model[var] else var
                for var in sorted(support, key=lambda v: (v, False))
            )
            canonical = canon_clause(blocking)
            assert canonical is not None
            rewritten.add(canonical)
    # Subsumption is an equivalence-preserving CNF simplification.
    ordered = sorted(rewritten, key=lambda clause: (len(clause), clause))
    reduced: list[Clause] = []
    for clause in ordered:
        literals = set(clause)
        if any(set(existing) <= literals for existing in reduced):
            continue
        reduced = [existing for existing in reduced if not literals <= set(existing)]
        reduced.append(clause)
    return tuple(sorted(reduced, key=lambda clause: (len(clause), clause)))


def apply_forced(
    clauses: Sequence[Clause], forced: dict[int, bool]
) -> tuple[Clause, ...]:
    residual = tuple(clauses)
    for var, value in sorted(forced.items()):
        residual = simplify(residual, var, value)
    return residual


def clause_accounting(
    state: AbortState, rewritten: Sequence[Clause]
) -> tuple[int, int, bool, bool]:
    """Return new clauses, total clauses, and the two stipulated bounds."""
    new_clauses = len(set(rewritten) - set(state.residual))
    total_clauses = len(rewritten)
    return (
        new_clauses,
        total_clauses,
        new_clauses <= 7,
        total_clauses <= 7 * state.nvars,
    )


def recover_with_units(
    state: AbortState, rewritten: tuple[Clause, ...], forced: dict[int, bool]
) -> bool:
    """Check one-step recovery followed by an exact final-residual decision."""
    representatives = sorted({rep for rep, _ in state.cumulative.values()})
    remaining = [var for var in representatives if var not in forced]
    for model in satisfying_models(rewritten, remaining):
        current = dict(model)
        current.update(forced)
        if not verify(state.residual, current):
            continue
        original = lift_model(current, state.cumulative)
        if verify(state.original, original):
            return True
    return False


def recover_with_definition(
    state: AbortState, rewritten: tuple[Clause, ...], definition: Definition
) -> bool:
    representatives = sorted({rep for rep, _ in state.cumulative.values()})
    remaining = [var for var in representatives if var != definition.target]
    for model in satisfying_models(rewritten, remaining):
        current = dict(model)
        current[definition.target] = definition.evaluate(
            model[definition.left], model[definition.right]
        )
        if not verify(state.residual, current):
            continue
        original = lift_model(current, state.cumulative)
        if verify(state.original, original):
            return True
    return False


def eliminate_exact(clauses: Sequence[Clause], target: int) -> tuple[Clause, ...]:
    """Davis-Putnam existential elimination of one variable, with subsumption."""
    positive = [clause for clause in clauses if target in clause]
    negative = [clause for clause in clauses if -target in clause]
    rewritten: set[Clause] = {
        clause for clause in clauses
        if target not in {abs(lit) for lit in clause}
    }
    for left in positive:
        for right in negative:
            resolvent = canon_clause(
                tuple(lit for lit in left if lit != target)
                + tuple(lit for lit in right if lit != -target)
            )
            if resolvent is not None:
                rewritten.add(resolvent)
    ordered = sorted(rewritten, key=lambda clause: (len(clause), clause))
    reduced: list[Clause] = []
    for clause in ordered:
        literals = set(clause)
        if any(set(existing) <= literals for existing in reduced):
            continue
        reduced = [existing for existing in reduced if not literals <= set(existing)]
        reduced.append(clause)
    return tuple(sorted(reduced, key=lambda clause: (len(clause), clause)))


def recover_with_elimination(
    state: AbortState, rewritten: tuple[Clause, ...], target: int
) -> bool:
    representatives = sorted({rep for rep, _ in state.cumulative.values()})
    remaining = [var for var in representatives if var != target]
    for model in satisfying_models(rewritten, remaining):
        for value in (False, True):
            current = dict(model)
            current[target] = value
            if not verify(state.residual, current):
                continue
            original = lift_model(current, state.cumulative)
            if verify(state.original, original):
                return True
    return False


def elimination_exactly_equivalent(
    state: AbortState, rewritten: tuple[Clause, ...], target: int
) -> bool:
    representatives = sorted({rep for rep, _ in state.cumulative.values()})
    remaining = [var for var in representatives if var != target]
    old_models = satisfying_models(state.residual, representatives)
    new_models = satisfying_models(rewritten, remaining)
    projected = [
        {var: value for var, value in model.items() if var != target}
        for model in old_models
    ]
    if any(model not in new_models for model in projected):
        return False
    return all(
        any(verify(state.residual, {**model, target: value}) for value in (False, True))
        for model in new_models
    )


def best_elimination(state: AbortState) -> dict[str, object]:
    best_boundary: tuple[int, int, int] | None = None
    best_7n: tuple[int, int, int] | None = None
    boundary_recovery = nonboundary_recovery = elimination_7n_recovery = False
    nonboundary_7n_recovery = False
    for target in state.block_vars:
        rewritten = eliminate_exact(state.residual, target)
        new_clauses, total_clauses, within_new, within_total = clause_accounting(
            state, rewritten
        )
        if not within_new or not within_total:
            continue
        block_after = (
            0 if target == state.boundary
            else len(incident_block(rewritten, state.boundary))
        )
        recovered = recover_with_elimination(state, rewritten, target)
        assert recovered  # all captured states are SAT and elimination is equisatisfiable
        assert elimination_exactly_equivalent(state, rewritten, target)
        elimination_7n_recovery = True
        nonboundary_7n_recovery |= target != state.boundary
        best_7n = min(best_7n or (10**9, 10**9, target),
                      (new_clauses, total_clauses, target))
        if block_after <= 7:
            boundary_recovery = True
            nonboundary_recovery |= target != state.boundary
            best_boundary = min(best_boundary or (10**9, 10**9, target),
                                (new_clauses, total_clauses, target))
    return {
        "elimination_boundary_recovery": boundary_recovery,
        "elimination_nonboundary_recovery": nonboundary_recovery,
        "elimination_7n_recovery": elimination_7n_recovery,
        "elimination_nonboundary_7n_recovery": nonboundary_7n_recovery,
        "best_boundary_elimination": best_boundary,
        "best_7n_elimination": best_7n,
    }


def best_definition(
    state: AbortState, residual_models: Sequence[Model], certified_only: bool
) -> tuple[Definition | None, tuple[Clause, ...] | None, int | None]:
    best: tuple[int, int, Definition, tuple[Clause, ...]] | None = None
    # Keep the current boundary representative intact so the same cap is well-defined.
    for target in state.block_vars:
        if target == state.boundary:
            continue
        sources = [var for var in state.active if var != target]
        for left, right in combinations(sources, 2):
            table = definition_table(residual_models, target, left, right)
            if table is None:
                continue
            semantic = Definition(target, left, right, table, False)
            if not essential_two_input(residual_models, semantic):
                continue
            certified = certified_definition(
                state.closure, residual_models, target, left, right
            ) is not None
            if certified_only and not certified:
                continue
            definition = Definition(target, left, right, table, certified)
            rewritten = substitute_definition(state.residual, definition)
            block_after = len(incident_block(rewritten, state.boundary))
            key = (block_after, len(rewritten))
            if best is None or key < best[:2]:
                best = (block_after, len(rewritten), definition, rewritten)
    if best is None:
        return None, None, None
    block_after, _size, definition, rewritten = best
    # Every substituted assignment must lift exactly to a model of the prior residual.
    remaining = [var for var in state.active if var != definition.target]
    for model in satisfying_models(rewritten, remaining):
        lifted = dict(model)
        lifted[definition.target] = definition.evaluate(
            model[definition.left], model[definition.right]
        )
        assert verify(state.residual, lifted)
    return definition, rewritten, block_after


def diagnose(state: AbortState) -> dict[str, object]:
    residual_models = satisfying_models(state.residual, state.active)
    assert residual_models
    local_models = satisfying_models(state.block, state.block_vars)
    assert local_models

    pairs = sorted({
        (min(u, v), max(u, v))
        for u in state.block_vars for v in state.active if u != v
    })
    global_relations = parity_relations(residual_models, state.active)
    local_relations = parity_relations(local_models, state.block_vars)
    relevant_global = {pair: value for pair, value in global_relations.items() if pair in pairs}
    relevant_local = {pair: value for pair, value in local_relations.items() if pair in pairs}
    missed = {
        pair: value for pair, value in relevant_global.items()
        if relation_witnesses(state.closure, pair[0], pair[1], value) is None
    }
    global_forced = forced_literals(residual_models, state.active)
    local_forced = forced_literals(local_models, state.block_vars)
    closure_units = {
        abs(clause[0]): clause[0] > 0
        for clause in state.closure.clauses if len(clause) == 1
    }

    certified_unit_residual = apply_forced(state.residual, closure_units)
    global_unit_residual = apply_forced(state.residual, global_forced)
    local_unit_residual = apply_forced(state.residual, local_forced)
    certified_unit_cap = len(incident_block(certified_unit_residual, state.boundary))
    global_unit_cap = len(incident_block(global_unit_residual, state.boundary))
    local_unit_cap = len(incident_block(local_unit_residual, state.boundary))
    certified_unit_accounting = clause_accounting(state, certified_unit_residual)
    global_unit_accounting = clause_accounting(state, global_unit_residual)
    local_unit_accounting = clause_accounting(state, local_unit_residual)

    semantic_def, semantic_rewrite, semantic_cap = best_definition(
        state, residual_models, certified_only=False
    )
    certified_def, certified_rewrite, certified_cap = best_definition(
        state, residual_models, certified_only=True
    )
    semantic_definition_accounting = (
        clause_accounting(state, semantic_rewrite)
        if semantic_rewrite is not None else (0, 0, False, False)
    )
    certified_definition_accounting = (
        clause_accounting(state, certified_rewrite)
        if certified_rewrite is not None else (0, 0, False, False)
    )

    # A full residual model certifies that at least one aggressive merge preserves SAT,
    # but obtaining that model is already the search problem we are trying to avoid.
    model_mapping = consolidation_map(state.block_vars, residual_models[:1], "aggressive")
    model_merged, step_mapping = rewrite_cnf(state.nvars, state.residual, model_mapping)
    projected = {
        step_mapping[var][0]: residual_models[0][var] != step_mapping[var][1]
        for var in state.active
    }
    assert verify(model_merged, projected)
    active_mapping = {var: step_mapping[var] for var in state.active}
    assert verify(state.residual, lift_model(projected, active_mapping))
    model_merge_cap = len(incident_block(model_merged, state.boundary))
    model_merge_accounting = clause_accounting(state, model_merged)

    unit_model_verified = bool(closure_units) and recover_with_units(
        state, certified_unit_residual, closure_units
    )
    definition_model_verified = (
        certified_def is not None and certified_rewrite is not None
        and recover_with_definition(state, certified_rewrite, certified_def)
    )
    unit_boundary_recovery = unit_model_verified and certified_unit_cap <= 7
    definition_boundary_recovery = (
        definition_model_verified and certified_cap is not None and certified_cap <= 7
    )
    unit_7n_recovery = (
        unit_model_verified and certified_unit_accounting[2] and certified_unit_accounting[3]
    )
    definition_7n_recovery = (
        definition_model_verified and certified_definition_accounting[2]
        and certified_definition_accounting[3]
    )
    elimination = best_elimination(state)

    semantic_count = certified_count = 0
    for target in state.block_vars:
        if target == state.boundary:
            continue
        for left, right in combinations([v for v in state.active if v != target], 2):
            table = definition_table(residual_models, target, left, right)
            if table is None:
                continue
            candidate = Definition(target, left, right, table, False)
            if not essential_two_input(residual_models, candidate):
                continue
            semantic_count += 1
            certified_count += int(certified_definition(
                state.closure, residual_models, target, left, right
            ) is not None)

    return {
        "case": state.case,
        "input_var": state.input_var,
        "boundary": state.boundary,
        "active_vars": len(state.active),
        "residual_clauses": len(state.residual),
        "block_clauses": len(state.block),
        "block_vars": len(state.block_vars),
        "residual_models": len(residual_models),
        "local_models": len(local_models),
        "global_parity_pairs": len(relevant_global),
        "local_parity_pairs": len(relevant_local),
        "missed_semantic_parity_pairs": len(missed),
        "global_forced": len(global_forced),
        "local_forced": len(local_forced),
        "closure_units": len(closure_units),
        "certified_unit_cap": certified_unit_cap,
        "global_unit_cap": global_unit_cap,
        "local_unit_cap": local_unit_cap,
        "certified_units_meet_cap": certified_unit_cap <= 7,
        "global_units_meet_cap": global_unit_cap <= 7,
        "local_units_meet_cap": local_unit_cap <= 7,
        "certified_units_new_clauses": certified_unit_accounting[0],
        "certified_units_total_clauses": certified_unit_accounting[1],
        "certified_units_within_7_new": certified_unit_accounting[2],
        "certified_units_within_7n_total": certified_unit_accounting[3],
        "global_units_new_clauses": global_unit_accounting[0],
        "global_units_total_clauses": global_unit_accounting[1],
        "global_units_within_7_new": global_unit_accounting[2],
        "global_units_within_7n_total": global_unit_accounting[3],
        "local_units_new_clauses": local_unit_accounting[0],
        "local_units_total_clauses": local_unit_accounting[1],
        "local_units_within_7_new": local_unit_accounting[2],
        "local_units_within_7n_total": local_unit_accounting[3],
        "semantic_two_input_definitions": semantic_count,
        "certified_two_input_definitions": certified_count,
        "best_semantic_definition": semantic_def.__dict__ if semantic_def else None,
        "semantic_definition_cap": semantic_cap,
        "semantic_definition_new_clauses": semantic_definition_accounting[0] if semantic_def else None,
        "semantic_definition_total_clauses": semantic_definition_accounting[1] if semantic_def else None,
        "semantic_definition_within_7_new": semantic_definition_accounting[2] if semantic_def else False,
        "semantic_definition_within_7n_total": semantic_definition_accounting[3] if semantic_def else False,
        "best_certified_definition": certified_def.__dict__ if certified_def else None,
        "certified_definition_cap": certified_cap,
        "certified_definition_new_clauses": certified_definition_accounting[0] if certified_def else None,
        "certified_definition_total_clauses": certified_definition_accounting[1] if certified_def else None,
        "certified_definition_within_7_new": certified_definition_accounting[2] if certified_def else False,
        "certified_definition_within_7n_total": certified_definition_accounting[3] if certified_def else False,
        "model_guided_merge_cap": model_merge_cap,
        "model_guided_meets_cap": model_merge_cap <= 7,
        "model_guided_new_clauses": model_merge_accounting[0],
        "model_guided_total_clauses": model_merge_accounting[1],
        "model_guided_within_7_new": model_merge_accounting[2],
        "model_guided_within_7n_total": model_merge_accounting[3],
        "unit_model_verified": unit_model_verified,
        "definition_model_verified": definition_model_verified,
        "unit_boundary_recovery": unit_boundary_recovery,
        "definition_boundary_recovery": definition_boundary_recovery,
        "unit_7n_recovery": unit_7n_recovery,
        "definition_7n_recovery": definition_7n_recovery,
        "either_boundary_recovery": unit_boundary_recovery or definition_boundary_recovery,
        "either_7n_recovery": unit_7n_recovery or definition_7n_recovery,
        **elimination,
        "any_sound_boundary_recovery": (
            unit_boundary_recovery or definition_boundary_recovery
            or bool(elimination["elimination_boundary_recovery"])
        ),
        "any_sound_7n_recovery": (
            unit_7n_recovery or definition_7n_recovery
            or bool(elimination["elimination_7n_recovery"])
        ),
        "binary_closure_clauses": sum(len(c) == 2 for c in state.closure.clauses),
        "residual": state.residual,
    }


def main() -> None:
    states = capture_no_relation_states()
    rows = [diagnose(state) for state in states]
    summary = {
        "states": len(rows),
        "with_relevant_global_parity": sum(bool(r["global_parity_pairs"]) for r in rows),
        "with_relevant_local_parity": sum(bool(r["local_parity_pairs"]) for r in rows),
        "with_missed_semantic_parity": sum(bool(r["missed_semantic_parity_pairs"]) for r in rows),
        "total_missed_semantic_parity_pairs": sum(int(r["missed_semantic_parity_pairs"]) for r in rows),
        "with_global_forced": sum(bool(r["global_forced"]) for r in rows),
        "with_local_forced": sum(bool(r["local_forced"]) for r in rows),
        "with_closure_units": sum(bool(r["closure_units"]) for r in rows),
        "certified_units_meet_cap": sum(bool(r["certified_units_meet_cap"]) for r in rows),
        "global_units_meet_cap": sum(bool(r["global_units_meet_cap"]) for r in rows),
        "local_units_meet_cap": sum(bool(r["local_units_meet_cap"]) for r in rows),
        "certified_units_within_7_new": sum(bool(r["certified_units_within_7_new"]) for r in rows),
        "certified_units_within_7n_total": sum(bool(r["certified_units_within_7n_total"]) for r in rows),
        "global_units_within_7_new": sum(bool(r["global_units_within_7_new"]) for r in rows),
        "global_units_within_7n_total": sum(bool(r["global_units_within_7n_total"]) for r in rows),
        "local_units_within_7_new": sum(bool(r["local_units_within_7_new"]) for r in rows),
        "local_units_within_7n_total": sum(bool(r["local_units_within_7n_total"]) for r in rows),
        "with_semantic_two_input_definition": sum(bool(r["semantic_two_input_definitions"]) for r in rows),
        "with_certified_two_input_definition": sum(bool(r["certified_two_input_definitions"]) for r in rows),
        "semantic_definition_meets_cap": sum(
            r["semantic_definition_cap"] is not None and int(r["semantic_definition_cap"]) <= 7
            for r in rows
        ),
        "certified_definition_meets_cap": sum(
            r["certified_definition_cap"] is not None and int(r["certified_definition_cap"]) <= 7
            for r in rows
        ),
        "semantic_definition_within_7_new": sum(bool(r["semantic_definition_within_7_new"]) for r in rows),
        "semantic_definition_within_7n_total": sum(bool(r["semantic_definition_within_7n_total"]) for r in rows),
        "certified_definition_within_7_new": sum(bool(r["certified_definition_within_7_new"]) for r in rows),
        "certified_definition_within_7n_total": sum(bool(r["certified_definition_within_7n_total"]) for r in rows),
        "model_guided_meets_cap": sum(bool(r["model_guided_meets_cap"]) for r in rows),
        "model_guided_within_7_new": sum(bool(r["model_guided_within_7_new"]) for r in rows),
        "model_guided_within_7n_total": sum(bool(r["model_guided_within_7n_total"]) for r in rows),
        "unit_boundary_recovery": sum(bool(r["unit_boundary_recovery"]) for r in rows),
        "definition_boundary_recovery": sum(bool(r["definition_boundary_recovery"]) for r in rows),
        "either_boundary_recovery": sum(bool(r["either_boundary_recovery"]) for r in rows),
        "unit_7n_recovery": sum(bool(r["unit_7n_recovery"]) for r in rows),
        "definition_7n_recovery": sum(bool(r["definition_7n_recovery"]) for r in rows),
        "either_7n_recovery": sum(bool(r["either_7n_recovery"]) for r in rows),
        "elimination_boundary_recovery": sum(bool(r["elimination_boundary_recovery"]) for r in rows),
        "elimination_nonboundary_recovery": sum(bool(r["elimination_nonboundary_recovery"]) for r in rows),
        "elimination_7n_recovery": sum(bool(r["elimination_7n_recovery"]) for r in rows),
        "elimination_nonboundary_7n_recovery": sum(bool(r["elimination_nonboundary_7n_recovery"]) for r in rows),
        "max_best_elimination_new_clauses": max(
            int(r["best_7n_elimination"][0]) for r in rows
            if r["best_7n_elimination"] is not None
        ),
        "max_best_elimination_total_clauses": max(
            int(r["best_7n_elimination"][1]) for r in rows
            if r["best_7n_elimination"] is not None
        ),
        "any_sound_boundary_recovery": sum(bool(r["any_sound_boundary_recovery"]) for r in rows),
        "any_sound_7n_recovery": sum(bool(r["any_sound_7n_recovery"]) for r in rows),
        "unrecovered_boundary_cases": [int(r["case"]) for r in rows if not r["any_sound_boundary_recovery"]],
        "unrecovered_7n_cases": [int(r["case"]) for r in rows if not r["any_sound_7n_recovery"]],
        "with_binary_closure_clauses": sum(bool(r["binary_closure_clauses"]) for r in rows),
        "total_semantic_two_input_definitions": sum(int(r["semantic_two_input_definitions"]) for r in rows),
        "total_certified_two_input_definitions": sum(int(r["certified_two_input_definitions"]) for r in rows),
    }
    output = {"summary": summary, "cases": rows}
    destination = Path(__file__).with_name("diagnostics.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"captured no-relation states: {len(states)}")
    for key, value in summary.items():
        if key != "states":
            print(f"  {key}: {value}")
    print(f"wrote {destination.name}")
    print("all semantic classifications, definition substitutions, and model-guided lifts checked")


if __name__ == "__main__":
    main()
