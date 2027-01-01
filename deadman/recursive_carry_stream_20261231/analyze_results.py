"""Cross-check worker aggregates against exact per-elimination JSONL records."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def summarize(rounds):
    worker = json.loads((HERE / f"carry_r{rounds}_worker.json").read_text(encoding="utf-8"))
    attempt = json.loads((HERE / f"carry_r{rounds}_attempt.json").read_text(encoding="utf-8"))
    records = [
        json.loads(line)
        for line in (HERE / f"carry_r{rounds}_steps.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    metrics = worker["carry_metrics"]
    assert len(records) == metrics["eliminations"]
    assert sum(r["raw_new"] for r in records) == metrics["cumulative_generated_resolvents"]
    assert sum(r["raw_new"] > 7 for r in records) == metrics["raw_steps_over_seven"]
    assert sum(r["surviving_new_after_cleanup"] > 7 for r in records) == metrics["post_cleanup_steps_over_seven"]
    assert sum(r["cleanup_attempted_for_over_limit"] for r in records) == metrics["cleanup_attempts_for_over_seven"]
    assert max(r["raw_new"] for r in records) == metrics["max_raw_new"]
    assert max(r["surviving_new_after_cleanup"] for r in records) == metrics["max_surviving_new_after_cleanup"]
    assert not any(r["unsat"] for r in records)
    histogram = {int(k): v for k, v in metrics["input_clause_new_variable_histogram"].items()}
    assert sum(histogram.values()) == worker["clauses_streamed"]
    assert sum(k * v for k, v in histogram.items()) == worker["residual_steps"]
    assert worker["clauses_streamed"] <= worker["clauses"]
    assert worker["max_active_clauses"] < 7 * worker["nvars"]
    assert metrics["cumulative_generated_resolvents"] < 7 * worker["nvars"]
    top = sorted(records, key=lambda r: r["raw_new"], reverse=True)[:5]
    return {
        "rounds": rounds,
        "status": worker["status"],
        "consistency_checks": "PASS",
        "step_records": len(records),
        "steps_raw_at_most_seven": sum(r["raw_new"] <= 7 for r in records),
        "steps_surviving_at_most_seven": sum(r["surviving_new_after_cleanup"] <= 7 for r in records),
        "over_seven_cleanup_successes": metrics["cleanup_reduced_to_seven_or_less"],
        "input_clauses_streamed": worker["clauses_streamed"],
        "input_fraction_percent": 100 * worker["clauses_streamed"] / worker["clauses"],
        "active_clauses": worker["active_clauses"],
        "active_cap_7N_minus_1": 7 * worker["nvars"] - 1,
        "generated_resolvents": metrics["cumulative_generated_resolvents"],
        "total_admitted_clause_work": metrics["total_admitted_clause_work"],
        "new_variable_introduction_identity": (
            f"{worker['residual_steps']} = "
            + " + ".join(f"{k}*{v}" for k, v in sorted(histogram.items()))
        ),
        "largest_steps": [
            {
                "elimination": r["elimination"],
                "clause_index": r["clause_index"],
                "var": r["var"],
                "gate": r["registered_gate_kind"],
                "role": r["adder_role"],
                "raw_new": r["raw_new"],
                "surviving_new": r["surviving_new_after_cleanup"],
                "active_after": r["active_after"],
            }
            for r in top
        ],
        "minimum_available_physical_memory_bytes": attempt["minimum_available_physical_memory_bytes"],
        "worker_reaped": attempt["worker_reaped"],
        "key_recovered": attempt["key_recovered"],
    }


def main():
    zero = summarize(0)
    full = summarize(64)
    baseline = json.loads(
        (ROOT / "affine_stream_reuse_20261231" / "stream_affine_r64_backward_worker.json")
        .read_text(encoding="utf-8")
    )
    new = json.loads((HERE / "carry_r64_worker.json").read_text(encoding="utf-8"))
    comparison = {
        "baseline_final": {
            "solve_seconds": baseline["solve_seconds"],
            "clauses_streamed": baseline["clauses_streamed"],
            "active_clauses": baseline["active_clauses"],
            "history_eliminations": baseline["history_eliminations"],
        },
        "carry_final": {
            "solve_seconds": new["solve_seconds"],
            "clauses_streamed": new["clauses_streamed"],
            "active_clauses": new["active_clauses"],
            "history_eliminations": new["history_eliminations"],
        },
        "input_streamed_change_percent": 100 * (
            new["clauses_streamed"] / baseline["clauses_streamed"] - 1
        ),
        "active_clause_change_percent": 100 * (
            new["active_clauses"] / baseline["active_clauses"] - 1
        ),
        "isolation_caveat": "Lazy functional projection and over-seven cleanup changed together; no ablation isolates them. Adder probing made zero calls.",
    }
    output = {
        "zero_round": zero,
        "full_round": full,
        "baseline_comparison": comparison,
        "bound_conclusion": "Observed-prefix resource checks only; no asymptotic or completed-circuit bound.",
    }
    destination = HERE / "analysis.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
