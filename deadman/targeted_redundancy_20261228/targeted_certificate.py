"""Targeted bounded-resolution certificate for the useful non-RUP redundant clause."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from clause_parity_20261228.clause_parity import rup_conflict, rup_reduce
from iterated_elimination_20261228.elimination_bounds import eliminate, iterated_rule
from local_block_rule_20261228.local_block_analysis import Clause
from resolution_certificate_20261228.resolution_certificate import (
    ResolutionClosure,
    resolution_closure,
    target_witness,
    verify_closure,
)


def proof_ancestors(closure: ResolutionClosure, index: int) -> set[int]:
    initial = len(closure.initial)
    seen: set[int] = set()

    def visit(current: int) -> None:
        if current in seen or current < initial:
            return
        seen.add(current)
        derivation = closure.derivations[current - initial]
        visit(derivation.left)
        visit(derivation.right)

    visit(index)
    return seen


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    source = root / "iterated_elimination_20261228" / "results.json"
    data = json.loads(source.read_text(encoding="utf-8"))["regular_obstruction"]
    nvars = int(data["nvars"])
    original: tuple[Clause, ...] = tuple(
        tuple(int(lit) for lit in clause) for clause in data["clauses"]
    )
    target: Clause = (-3, 4, 6)
    other: Clause = (3, 10, -11)
    rest = tuple(clause for clause in original if clause != target)
    assert len(rest) == len(original) - 1
    assert not rup_conflict(rest, [-lit for lit in target])
    print(f"target={target}; RUP certificate=false", flush=True)

    runs = []
    found = False
    for budget in (800, 3200):
        closure = resolution_closure(rest, budget, nvars)
        assert verify_closure(closure)
        witness = target_witness(closure, target)
        record = {
            "budget": budget,
            "derivations": len(closure.derivations),
            "budget_exhausted": closure.budget_exhausted,
            "witness": witness,
            "witness_clause": closure.clauses[witness] if witness is not None else None,
            "proof_derived_clauses": len(proof_ancestors(closure, witness)) if witness is not None else None,
        }
        runs.append(record)
        print(record, flush=True)
        if witness is not None:
            found = True
            break

    reduced = tuple(clause for clause in original if clause != target)
    reduced_after_rup, rup_removed = rup_reduce(reduced)
    output = {
        "target": target,
        "other_redundant_clause": other,
        "runs": runs,
        "certificate_found": found,
        "rup_removed_after_target": rup_removed,
        "remaining_after_target_and_rup": len(reduced_after_rup),
    }
    if found and len(reduced_after_rup) == 30:
        steps = [eliminate(reduced_after_rup, var) for var in range(1, nvars + 1)]
        run = iterated_rule(nvars, reduced_after_rup)
        output["first_elimination_new"] = [step.new_clauses for step in steps]
        output["minimum_first_new"] = min(step.new_clauses for step in steps)
        output["iterated_status"] = run.status
        output["iterated_steps"] = run.steps
        output["iterated_reason"] = run.reason
        print(f"certified 30-clause residual: min_new={output['minimum_first_new']}, "
              f"iterated={run.status}, steps={run.steps}", flush=True)
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
