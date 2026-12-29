"""Check clause parity, arbitrary affine relations, and redundancy on the obstruction."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from collections import defaultdict
import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause, simplify, verify
from consolidation_validation_20261228.consolidation_validator import Model, satisfying_models
from iterated_elimination_20261228.elimination_bounds import eliminate, iterated_rule, lift_history
from resolution_certificate_20261228.resolution_certificate import (
    resolution_closure,
    target_witness,
    verify_closure,
)


def assignment_mask(model: Model, nvars: int) -> int:
    return sum(int(model[var]) << (var - 1) for var in range(1, nvars + 1))


def gf2_rank(rows: Sequence[int]) -> int:
    basis: dict[int, int] = {}
    for original in rows:
        row = original
        while row:
            pivot = row.bit_length() - 1
            if pivot in basis:
                row ^= basis[pivot]
            else:
                basis[pivot] = row
                break
    return len(basis)


def affine_relations(models: Sequence[Model], nvars: int) -> list[dict[str, object]]:
    """Find every affine equation satisfied by all models, regardless of arity."""
    augmented = [assignment_mask(model, nvars) | (1 << nvars) for model in models]
    relations = []
    for coefficients in range(1, 1 << (nvars + 1)):
        if all((row & coefficients).bit_count() % 2 == 0 for row in augmented):
            support = [var for var in range(1, nvars + 1) if coefficients & (1 << (var - 1))]
            relations.append({
                "support": support,
                "constant_zero_form": bool(coefficients & (1 << nvars)),
                "arity": len(support),
            })
    return relations


def parity_gadgets(clauses: Sequence[Clause]) -> list[dict[str, object]]:
    """Recognize four exact-3 clauses encoding parity on the same three variables."""
    groups: dict[tuple[int, ...], list[Clause]] = defaultdict(list)
    for clause in clauses:
        ordered = tuple(sorted(abs(lit) for lit in clause))
        if len(ordered) == 3:
            groups[ordered].append(clause)
    gadgets = []
    for ordered, group in sorted(groups.items()):
        if len(group) != 4:
            continue
        excluded = []
        for clause in group:
            values = tuple(
                any(lit == -var for lit in clause)
                for var in ordered
            )
            excluded.append(values)
        parities = {sum(values) % 2 for values in excluded}
        if len(set(excluded)) == 4 and len(parities) == 1:
            gadgets.append({
                "variables": ordered,
                "excluded_assignments": excluded,
                "excluded_parity": next(iter(parities)),
            })
    return gadgets


def clause_satisfied(clause: Clause, assignment: int) -> bool:
    return any(bool(assignment & (1 << (abs(lit) - 1))) == (lit > 0) for lit in clause)


def redundancy_reduction(
    clauses: Sequence[Clause], nvars: int
) -> tuple[tuple[Clause, ...], list[Clause], list[int]]:
    """Remove one exactly redundant clause at a time and recheck the remainder."""
    residual = tuple(clauses)
    removed: list[Clause] = []
    model_counts: list[int] = []
    while residual:
        bad = []
        for assignment in range(1 << nvars):
            mask = 0
            for index, clause in enumerate(residual):
                if not clause_satisfied(clause, assignment):
                    mask |= 1 << index
            bad.append(mask)
        full_models = sum(mask == 0 for mask in bad)
        model_counts.append(full_models)
        redundant_index = next(
            (index for index in range(len(residual)) if (1 << index) not in bad),
            None,
        )
        if redundant_index is None:
            break
        removed.append(residual[redundant_index])
        residual = residual[:redundant_index] + residual[redundant_index + 1:]
    return residual, removed, model_counts


def rup_conflict(clauses: Sequence[Clause], assumptions: Sequence[int]) -> bool:
    """Exact unit-propagation refutation check for a RUP certificate."""
    residual = tuple(clauses)
    assignment: dict[int, bool] = {}
    queue = list(assumptions)
    while queue:
        literal = queue.pop()
        var = abs(literal)
        value = literal > 0
        if var in assignment:
            if assignment[var] != value:
                return True
            continue
        assignment[var] = value
        residual = simplify(residual, var, value)
        if any(len(clause) == 0 for clause in residual):
            return True
        queue.extend(clause[0] for clause in residual if len(clause) == 1)
    return False


def rup_reduce(clauses: Sequence[Clause]) -> tuple[tuple[Clause, ...], list[Clause]]:
    """Remove clauses certified redundant by reverse unit propagation."""
    residual = tuple(clauses)
    removed: list[Clause] = []
    changed = True
    while changed:
        changed = False
        for index, clause in enumerate(residual):
            rest = residual[:index] + residual[index + 1:]
            if rup_conflict(rest, [-lit for lit in clause]):
                removed.append(clause)
                residual = rest
                changed = True
                break
    return residual, removed


def iterated_rup_rule(nvars: int, clauses: Sequence[Clause]) -> dict[str, object]:
    """Iterate polynomial RUP consolidation followed by bounded safe elimination."""
    original = tuple(clauses)
    residual = original
    remaining = list(range(1, nvars + 1))
    history = []
    removed_total = 0
    max_new = 0
    max_total = len(residual)
    max_width = max((len(clause) for clause in residual), default=0)
    while remaining:
        residual, removed = rup_reduce(residual)
        removed_total += len(removed)
        if any(len(clause) == 0 for clause in residual):
            return {"status": "UNSAT", "steps": len(history), "removed": removed_total}
        candidates = []
        for target in remaining:
            step = eliminate(residual, target)
            if step.new_clauses <= 7 and step.total_after <= 7 * nvars:
                candidates.append(step)
        if not candidates:
            return {
                "status": "ABORTED", "steps": len(history), "removed": removed_total,
                "max_new": max_new, "max_total": max_total, "max_width": max_width,
            }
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
        return {"status": "UNSAT", "steps": len(history), "removed": removed_total}
    model = lift_history(history)
    assert model is not None and verify(original, model)
    return {
        "status": "SAT", "steps": len(history), "removed": removed_total,
        "max_new": max_new, "max_total": max_total, "max_width": max_width,
        "model": model,
    }


def resolution_reduce(
    clauses: Sequence[Clause], nvars: int, budget: int
) -> tuple[tuple[Clause, ...], list[dict[str, object]]]:
    """Remove clauses with bounded resolution proofs from the other clauses."""
    residual = tuple(clauses)
    certificates: list[dict[str, object]] = []
    changed = True
    while changed:
        changed = False
        for index, clause in enumerate(residual):
            rest = residual[:index] + residual[index + 1:]
            closure = resolution_closure(rest, budget, nvars)
            assert verify_closure(closure)
            witness = target_witness(closure, clause)
            if witness is None:
                continue
            certificates.append({
                "clause": clause,
                "witness": witness,
                "derivations": len(closure.derivations),
                "budget_exhausted": closure.budget_exhausted,
            })
            residual = rest
            changed = True
            break
    return residual, certificates


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    prior_path = root / "iterated_elimination_20261228" / "results.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8"))
    obstruction = prior["regular_obstruction"]
    nvars = int(obstruction["nvars"])
    original = tuple(tuple(int(lit) for lit in clause) for clause in obstruction["clauses"])
    models = satisfying_models(original, list(range(1, nvars + 1)))
    augmented = [assignment_mask(model, nvars) | (1 << nvars) for model in models]
    rank = gf2_rank(augmented)
    relations = affine_relations(models, nvars)
    gadgets = parity_gadgets(original)

    reduced, removed, model_counts = redundancy_reduction(original, nvars)
    reduced_models = satisfying_models(reduced, list(range(1, nvars + 1)))
    assert {
        tuple(model[var] for var in range(1, nvars + 1)) for model in models
    } == {
        tuple(model[var] for var in range(1, nvars + 1)) for model in reduced_models
    }
    rup_reduced, rup_removed = rup_reduce(original)
    rup_models = satisfying_models(rup_reduced, list(range(1, nvars + 1)))
    assert {
        tuple(model[var] for var in range(1, nvars + 1)) for model in models
    } == {
        tuple(model[var] for var in range(1, nvars + 1)) for model in rup_models
    }
    rup_run = iterated_rup_rule(nvars, original)
    resolution_runs: dict[str, object] = {}
    for budget in (800, 3200):
        certified_reduced, certificates = resolution_reduce(original, nvars, budget)
        certified_models = satisfying_models(certified_reduced, list(range(1, nvars + 1)))
        assert {
            tuple(model[var] for var in range(1, nvars + 1)) for model in models
        } == {
            tuple(model[var] for var in range(1, nvars + 1)) for model in certified_models
        }
        eliminations = [eliminate(certified_reduced, var) for var in range(1, nvars + 1)]
        run = iterated_rule(nvars, certified_reduced)
        if run.status == "SAT":
            assert run.model is not None and verify(original, run.model)
        resolution_runs[str(budget)] = {
            "certificates": certificates,
            "remaining_clauses": len(certified_reduced),
            "reduced_clauses": certified_reduced,
            "first_elimination_new": [step.new_clauses for step in eliminations],
            "minimum_new": min(step.new_clauses for step in eliminations),
            "iterated_status": run.status,
            "iterated_reason": run.reason,
            "iterated_steps": run.steps,
            "iterated_max_new": run.max_new,
            "iterated_max_total": run.max_total,
            "iterated_max_width": run.max_width,
        }

    original_eliminations = [eliminate(original, var) for var in range(1, nvars + 1)]
    reduced_eliminations = [eliminate(reduced, var) for var in range(1, nvars + 1)]
    rup_eliminations = [eliminate(rup_reduced, var) for var in range(1, nvars + 1)]
    output = {
        "nvars": nvars,
        "model_count": len(models),
        "augmented_affine_rank": rank,
        "full_affine_rank": nvars + 1,
        "affine_relations": relations,
        "syntactic_three_variable_parity_gadgets": gadgets,
        "redundant_clauses_removed": removed,
        "reduction_model_counts": model_counts,
        "reduced_clause_count": len(reduced),
        "reduced_clauses": reduced,
        "rup_redundant_clauses_removed": rup_removed,
        "rup_reduced_clause_count": len(rup_reduced),
        "rup_reduced_clauses": rup_reduced,
        "rup_iterated_run": rup_run,
        "resolution_redundancy_runs": resolution_runs,
        "original_first_elimination_new": [step.new_clauses for step in original_eliminations],
        "reduced_first_elimination_new": [step.new_clauses for step in reduced_eliminations],
        "rup_first_elimination_new": [step.new_clauses for step in rup_eliminations],
        "original_minimum_new": min(step.new_clauses for step in original_eliminations),
        "reduced_minimum_new": min(step.new_clauses for step in reduced_eliminations),
        "rup_minimum_new": min(step.new_clauses for step in rup_eliminations),
    }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"models={len(models)}, augmented affine rank={rank}/{nvars + 1}")
    print(f"nontrivial affine relations of any arity: {len(relations)}")
    print(f"syntactic three-variable parity gadgets: {len(gadgets)}")
    print(f"exactly redundant clauses removed: {len(removed)}; "
          f"remaining clauses={len(reduced)}")
    print(f"original safe-elimination new counts: {output['original_first_elimination_new']}")
    print(f"reduced safe-elimination new counts: {output['reduced_first_elimination_new']}")
    print(f"RUP-certified clauses removed: {len(rup_removed)}; remaining={len(rup_reduced)}")
    print(f"RUP-reduced safe-elimination new counts: {output['rup_first_elimination_new']}")
    print(f"minimum first-step new before={output['original_minimum_new']}, "
          f"after={output['reduced_minimum_new']}, after_RUP={output['rup_minimum_new']}")
    print(f"iterated RUP plus safe elimination: {rup_run}")
    for budget, run in resolution_runs.items():
        print(f"resolution redundancy budget={budget}: removed={len(run['certificates'])}, "
              f"remaining={run['remaining_clauses']}, min_new={run['minimum_new']}, "
              f"iterated={run['iterated_status']}, steps={run['iterated_steps']}")
    print(f"wrote {destination.name}")
    print("affine space, redundancy, model preservation, and elimination counts checked")


if __name__ == "__main__":
    main()
