"""Cross-check dual-endpoint worker metrics and per-event JSONL logs."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load_round(rounds):
    worker = json.loads((HERE / f"dual_r{rounds}_worker.json").read_text(encoding="utf-8"))
    attempt = json.loads((HERE / f"dual_r{rounds}_attempt.json").read_text(encoding="utf-8"))
    events = [
        json.loads(line)
        for line in (HERE / f"dual_r{rounds}_steps.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    eliminations = [event for event in events if event["event"] == "elimination"]
    probes = [event for event in events if event["event"] == "targeted_probe"]
    metrics = worker["carry_metrics"]
    assert len(eliminations) == metrics["eliminations"]
    assert len(probes) == metrics["targeted_probe_attempts"]
    assert worker["carry_metrics"]["probe_calls"] == 2 * len(probes)
    assert sum(event["raw_new"] for event in eliminations) == metrics["cumulative_generated_resolvents"]
    assert sum(event["raw_new"] > 7 for event in eliminations) == metrics["raw_steps_over_seven"]
    assert sum(event["surviving_new_after_cleanup"] > 7 for event in eliminations) == metrics["post_cleanup_steps_over_seven"]
    assert sum(event["cleanup_attempted_for_over_limit"] for event in eliminations) == metrics["cleanup_attempts_for_over_seven"]
    assert max(event["raw_new"] for event in eliminations) == metrics["max_raw_new"]
    assert not any(event["unsat"] for event in eliminations + probes)
    assert all(event["probe_calls"] == 2 for event in probes)
    assert all(event["occurrence_product"] > 8 for event in probes)
    outcomes = {}
    for event in probes:
        outcomes[event["outcome"]] = outcomes.get(event["outcome"], 0) + 1
    assert outcomes.get("no_effect", 0) == metrics["targeted_probe_no_effect"]
    assert outcomes.get("forced_value", 0) == metrics["targeted_probe_forced"]
    assert outcomes.get("common_forced_literals", 0) == metrics["targeted_probe_common"]
    assert outcomes.get("both_branches_contradictory", 0) == metrics["targeted_probe_unsat"]
    histogram = {int(k): v for k, v in metrics["input_clause_new_variable_histogram"].items()}
    assert sum(histogram.values()) == worker["clauses_streamed"]
    assert sum(k * v for k, v in histogram.items()) == worker["residual_steps"]
    assert worker["max_active_clauses"] < 7 * worker["nvars"]
    assert metrics["cumulative_generated_resolvents"] < 7 * worker["nvars"]
    assert worker["symbolic_d_bits"] == worker["symbolic_nonce_bits"] == 256
    assert worker["shared_d_between_rfc6979_and_ecdsa"]
    assert not worker["planted_d_pinned_in_cnf"]
    assert not worker["planted_nonce_pinned_in_cnf"]
    return worker, attempt, eliminations, probes, {
        "rounds": rounds,
        "status": worker["status"],
        "consistency_checks": "PASS",
        "variables": worker["nvars"],
        "clauses": worker["clauses"],
        "clauses_streamed": worker["clauses_streamed"],
        "input_fraction_percent": 100 * worker["clauses_streamed"] / worker["clauses"],
        "eliminations": len(eliminations),
        "targeted_attempts": len(probes),
        "branch_probe_calls": 2 * len(probes),
        "targeted_outcomes": outcomes,
        "active_clauses": worker["active_clauses"],
        "generated_clauses": metrics["cumulative_generated_resolvents"],
        "raw_steps_over_seven": metrics["raw_steps_over_seven"],
        "over_seven_cleanup_successes": metrics["cleanup_reduced_to_seven_or_less"],
        "max_raw_new": metrics["max_raw_new"],
        "strict_7N": 7 * worker["nvars"],
        "minimum_available_physical_memory_bytes": attempt["minimum_available_physical_memory_bytes"],
        "worker_reaped": attempt["worker_reaped"],
        "key_recovered": attempt["key_recovered"],
    }


def main():
    _w0, _a0, _e0, _p0, zero = load_round(0)
    worker, _attempt, eliminations, probes, full = load_round(64)
    baseline = json.loads(
        (ROOT / "recursive_carry_stream_20261231" / "carry_r64_worker.json")
        .read_text(encoding="utf-8")
    )
    old_events = [
        json.loads(line)
        for line in (ROOT / "recursive_carry_stream_20261231" / "carry_r64_steps.jsonl")
        .read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    old_same_elim = next(e for e in old_events if e["elimination"] == len(eliminations))
    old_same_clause = max(
        (e for e in old_events if e["clause_index"] <= worker["clauses_streamed"]),
        key=lambda e: e["clause_index"],
    )
    transition_fields = (
        "clause_index", "registered_gate_kind", "adder_role", "raw_new",
        "surviving_new_after_cleanup", "active_before", "active_after",
        "net_active_delta", "cumulative_generated_resolvents", "unsat",
    )
    compared_transitions = [
        all(old[field] == new[field] for field in transition_fields)
        for old, new in zip(old_events[:len(eliminations)], eliminations)
    ]
    transition_differences = [
        {
            "elimination": i + 1,
            "different_fields": [
                field for field in transition_fields
                if old_events[i][field] != eliminations[i][field]
            ],
            "no_target": {field: old_events[i][field] for field in transition_fields},
            "dual_targeted": {field: eliminations[i][field] for field in transition_fields},
        }
        for i, same in enumerate(compared_transitions) if not same
    ]
    assert len(compared_transitions) == len(eliminations)
    common = [event for event in probes if event["outcome"] == "common_forced_literals"]
    output = {
        "zero_round": zero,
        "full_round": full,
        "common_literal_events": common,
        "baseline_comparison": {
            "note": "Dual endpoint aliases and targeted probing changed together; this is not an ablation.",
            "no_target_final": {
                "nvars": baseline["nvars"],
                "clauses": baseline["clauses"],
                "solve_seconds": baseline["solve_seconds"],
                "clauses_streamed": baseline["clauses_streamed"],
                "eliminations": baseline["carry_metrics"]["eliminations"],
                "active_clauses": baseline["active_clauses"],
                "generated": baseline["carry_metrics"]["cumulative_generated_resolvents"],
            },
            "dual_targeted_final": {
                "nvars": worker["nvars"],
                "clauses": worker["clauses"],
                "solve_seconds": worker["solve_seconds"],
                "clauses_streamed": worker["clauses_streamed"],
                "eliminations": len(eliminations),
                "active_clauses": worker["active_clauses"],
                "generated": worker["carry_metrics"]["cumulative_generated_resolvents"],
            },
            "input_streamed_change_percent": 100 * (
                worker["clauses_streamed"] / baseline["clauses_streamed"] - 1
            ),
            "active_clause_change_percent": 100 * (
                worker["active_clauses"] / baseline["active_clauses"] - 1
            ),
            "matched_transition_metric_fields": list(transition_fields),
            "identical_transition_metrics_through_dual_endpoint": all(compared_transitions),
            "identical_transition_count": sum(compared_transitions),
            "first_different_transition": next(
                (i + 1 for i, same in enumerate(compared_transitions) if not same), None,
            ),
            "transition_differences": transition_differences,
            "no_target_at_same_elimination_count": old_same_elim,
            "no_target_latest_elimination_at_or_before_dual_clause_index": old_same_clause,
        },
        "bound_conclusion": "Observed-prefix accounting only; no seven-clause, completed 7N, or polynomial-time result.",
    }
    destination = HERE / "analysis.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
