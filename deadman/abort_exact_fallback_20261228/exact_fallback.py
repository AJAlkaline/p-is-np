"""Replay saved abort paths, then decide the residual by exhaustive exact fallback."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import rup_reduce
from iterated_elimination_20261228.elimination_bounds import Elimination, eliminate
from local_block_rule_20261228.local_block_analysis import Clause, variables, verify

ROOT = Path(__file__).resolve().parent.parent


def qualifies(
    cleaned: Sequence[Clause], before: Sequence[Clause], nvars: int
) -> bool:
    return len(set(cleaned) - set(before)) <= 7 and len(cleaned) <= 7 * nvars


def replay_abort(
    nvars: int, original: tuple[Clause, ...], result: dict[str, object]
) -> tuple[tuple[Clause, ...], list[int], list[Elimination]]:
    """Reconstruct the exact elimination history without repeating candidate search."""
    residual = original
    remaining = list(range(1, nvars + 1))
    history: list[Elimination] = []
    records = result["records"]
    assert isinstance(records, list)
    for record in records:
        residual, _ = rup_reduce(residual)
        if record["used_fallback"]:
            residual, _ = combined_reduce(residual, nvars)
        target = int(record["target"])
        raw = eliminate(residual, target)
        cleaned, _ = rup_reduce(raw.after)
        if not qualifies(cleaned, residual, nvars):
            cleaned, _ = combined_reduce(raw.after, nvars)
        assert qualifies(cleaned, residual, nvars)
        assert raw.new_clauses == record["raw_new"]
        assert len(set(cleaned) - set(residual)) == record["new"]
        assert len(cleaned) == record["total"]
        assert max((len(clause) for clause in cleaned), default=0) == record["width"]
        assert len(raw.after) - len(cleaned) == record["post_removals"]
        history.append(raw)
        remaining.remove(target)
        residual = cleaned

    # An abort invokes RUP and then combined preprocessing before reporting its state.
    residual, _ = rup_reduce(residual)
    residual, _ = combined_reduce(residual, nvars)
    saved_residual = {tuple(clause) for clause in result["residual"]}
    assert set(residual) == saved_residual
    assert remaining == [int(var) for var in result["remaining"]]
    return residual, remaining, history


def exact_abort_fallback(
    nvars: int,
    original: tuple[Clause, ...],
    residual: tuple[Clause, ...],
    remaining: list[int],
    history: list[Elimination],
) -> dict[str, object]:
    """Exactly decide the abort residual; SAT assignments are lifted to the input."""
    ordered = sorted(variables(residual))
    assert set(ordered) <= set(remaining)
    base = {var: False for var in remaining}
    assignments_tested = 0
    for bits in product((False, True), repeat=len(ordered)):
        assignments_tested += 1
        candidate = {**base, **dict(zip(ordered, bits))}
        if not verify(residual, candidate):
            continue
        # Seed reverse lifting with every still-remaining variable. Variables
        # absent from the residual are unconstrained there and default to False.
        model = dict(candidate)
        for step in reversed(history):
            other_vars = variables(step.before) - {step.target}
            assert other_vars <= set(model), (step.target, other_vars - set(model))
            for value in (False, True):
                extended = {**model, step.target: value}
                if verify(step.before, extended):
                    model[step.target] = value
                    break
            else:
                raise AssertionError(("lifting failed", step.target))
        assert set(model) == set(range(1, nvars + 1))
        assert verify(original, model)
        return {
            "status": "SAT",
            "residual_variables": len(ordered),
            "assignments_tested": assignments_tested,
            "worst_case_residual_assignments": 1 << len(ordered),
            "lifted_original_model_verified": True,
            "model": model,
        }
    return {
        "status": "UNSAT",
        "residual_variables": len(ordered),
        "assignments_tested": assignments_tested,
        "worst_case_residual_assignments": 1 << len(ordered),
        "exhaustive_residual_refutation": True,
    }


def main() -> None:
    cases = (
        (
            "original_pigeonhole",
            ROOT / "post_cleanup_counterexample_20261228" / "counterexample.json",
            "UNSAT",
        ),
        (
            "sat_relaxation",
            ROOT / "abort_default_unsat_20261228" / "sat_abort.json",
            "SAT",
        ),
    )
    output = []
    for name, path, expected in cases:
        data = json.loads(path.read_text(encoding="utf-8"))
        nvars = int(data["summary"]["nvars"])
        original = tuple(tuple(int(lit) for lit in clause) for clause in data["clauses"])
        result = data["result"]
        assert result["status"] == "ABORTED"
        residual, remaining, history = replay_abort(nvars, original, result)
        print(
            f"{name}: replayed {len(history)} steps; residual vars="
            f"{len(variables(residual))}, clauses={len(residual)}",
            flush=True,
        )
        fallback = exact_abort_fallback(nvars, original, residual, remaining, history)
        assert fallback["status"] == expected
        row = {
            "case": name,
            "source": str(path),
            "expected_ground_truth": expected,
            **fallback,
        }
        output.append(row)
        print({
            key: value for key, value in row.items()
            if key not in {"model", "source"}
        }, flush=True)

    destination = Path(__file__).with_name("fallback_results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}", flush=True)
    print("Exact fallback is sound; exhaustive residual enumeration is worst-case exponential.")


if __name__ == "__main__":
    main()
