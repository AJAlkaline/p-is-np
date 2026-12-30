"""Search for a counterexample to the certified post-cleanup solver."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import random
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import rup_reduce
from iterated_elimination_20261228.elimination_bounds import (
    eliminate,
    lift_history,
    planted_exact3,
)
from local_block_rule_20261228.local_block_analysis import Clause, verify


def rup_candidates(
    residual: tuple[Clause, ...], remaining: Sequence[int], nvars: int
) -> list[dict[str, object]]:
    candidates = []
    for target in remaining:
        raw = eliminate(residual, target)
        cleaned, removed = rup_reduce(raw.after)
        new = len(set(cleaned) - set(residual))
        total = len(cleaned)
        width = max((len(clause) for clause in cleaned), default=0)
        if new <= 7 and total <= 7 * nvars:
            candidates.append({
                "target": target, "raw": raw, "cleaned": cleaned,
                "new": new, "total": total, "width": width,
                "post_removals": len(removed),
            })
    return candidates


def solve(nvars: int, clauses: Sequence[Clause]) -> dict[str, object]:
    original = tuple(clauses)
    residual = original
    remaining = list(range(1, nvars + 1))
    history = []
    records = []
    max_new = 0
    max_total = len(original)
    max_width = max((len(clause) for clause in original), default=0)
    while remaining:
        residual, _initial_rup = rup_reduce(residual)
        candidates = rup_candidates(residual, remaining, nvars)
        used_fallback = False
        if not candidates:
            # Exact fixed-width fallback, matching the post-cleanup method's certificate rules.
            residual, _pre_certificates = combined_reduce(residual, nvars)
            candidates = rup_candidates(residual, remaining, nvars)
            used_fallback = True
        if not candidates:
            for target in remaining:
                raw = eliminate(residual, target)
                cleaned, _post_certificates = combined_reduce(raw.after, nvars)
                new = len(set(cleaned) - set(residual))
                total = len(cleaned)
                width = max((len(clause) for clause in cleaned), default=0)
                if new <= 7 and total <= 7 * nvars:
                    candidates.append({
                        "target": target, "raw": raw, "cleaned": cleaned,
                        "new": new, "total": total, "width": width,
                        "post_removals": len(raw.after) - len(cleaned),
                    })
        if not candidates:
            return {
                "status": "ABORTED",
                "reason": "no candidate after RUP and width-3 post-cleanup",
                "steps": len(history),
                "remaining": remaining,
                "residual": residual,
                "records": records,
                "max_new": max_new,
                "max_total": max_total,
                "max_width": max_width,
            }
        chosen = min(candidates, key=lambda item: (
            item["new"], item["total"], item["width"], item["target"]
        ))
        history.append(chosen["raw"])
        remaining.remove(chosen["target"])
        residual = chosen["cleaned"]
        max_new = max(max_new, int(chosen["new"]))
        max_total = max(max_total, int(chosen["total"]))
        max_width = max(max_width, int(chosen["width"]))
        records.append({
            "target": chosen["target"], "new": chosen["new"],
            "total": chosen["total"], "width": chosen["width"],
            "raw_new": chosen["raw"].new_clauses,
            "post_removals": chosen["post_removals"],
            "used_fallback": used_fallback,
        })
    if any(len(clause) == 0 for clause in residual):
        return {"status": "UNSAT", "records": records}
    model = lift_history(history)
    assert model is not None and verify(original, model)
    return {
        "status": "SAT", "steps": len(history), "records": records,
        "max_new": max_new, "max_total": max_total, "max_width": max_width,
        "model": model,
    }


def main() -> None:
    destination = Path(__file__).with_name("search_results.json")
    output: dict[str, object] = {"tested": [], "counterexample": None}
    for nvars, trials in ((20, 20), (30, 20), (40, 20)):
        rng = random.Random(20261228 + nvars)
        for trial in range(trials):
            clauses = planted_exact3(nvars, 3 * nvars, rng)
            assert verify(clauses, {var: True for var in range(1, nvars + 1)})
            result = solve(nvars, clauses)
            summary = {
                "nvars": nvars, "trial": trial, "status": result["status"],
                "steps": result.get("steps"), "max_new": result.get("max_new"),
                "max_total": result.get("max_total"),
            }
            output["tested"].append(summary)
            print(summary, flush=True)
            if result["status"] == "ABORTED":
                output["counterexample"] = {
                    "nvars": nvars, "trial": trial, "clauses": clauses,
                    "planted_model": "all True", "result": result,
                }
                destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
                print(f"COUNTEREXAMPLE at N={nvars}, trial={trial}, "
                      f"step={result['steps']}", flush=True)
                print(f"wrote {destination.name}", flush=True)
                return
            destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("no counterexample in tested corpus; this is not a completeness proof", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
