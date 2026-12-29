"""Try wider resolution-cleanup caps and width iteration on the 7N counterexamples."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucky_seven as ls
from seven_n_counterexample import build_counterexample


def evaluate(n, target, fixed_budget=500, iterative_budget=100):
    clauses, _ = build_counterexample(n)
    limit = 7 * n
    raw = ls.eliminate(clauses, target)
    rup_cleaned, _ = ls.rup_reduce(raw.after)
    row = {
        "n": n,
        "target": target,
        "limit_7N": limit,
        "rup_total": len(rup_cleaned),
        "rup_new": len(set(rup_cleaned) - set(clauses)),
        "fixed_widths": {},
        "iterative": {},
    }
    for width in (3, 7, n):
        started = time.perf_counter()
        cleaned, certificates = ls.combined_reduce(raw.after, fixed_budget, width)
        row["fixed_widths"][str(width)] = {
            "total": len(cleaned),
            "new": len(set(cleaned) - set(clauses)),
            "certificates": len(certificates),
            "budget": fixed_budget,
            "seconds": round(time.perf_counter() - started, 3),
        }
    started = time.perf_counter()
    widths = []
    best = None
    hit_total = None
    hit_new_and_total = None
    for width in range(3, n + 1):
        cleaned, certificates = ls.combined_reduce(raw.after, iterative_budget, width)
        total = len(cleaned)
        new = len(set(cleaned) - set(clauses))
        widths.append({"width": width, "total": total, "new": new})
        if best is None or total < best[1] or (total == best[1] and width < best[0]):
            best = (width, total, new)
        if hit_new_and_total is None and total <= limit and new <= 7:
            hit_new_and_total = width
        if hit_total is None and total <= limit:
            hit_total = width
        if hit_new_and_total is not None:
            break
    row["iterative"] = {
        "budget": iterative_budget,
        "min_total": best[1],
        "best_width": best[0],
        "best_new": best[2],
        "first_width_total_le_limit": hit_total,
        "first_width_new_le_7_and_total_le_limit": hit_new_and_total,
        "widths_tested": len(widths),
        "seconds": round(time.perf_counter() - started, 3),
    }
    return row


def main():
    output = {"cases": []}
    for n, target in ((28, 19), (32, 13)):
        print(f"evaluating N={n} target={target} ...", flush=True)
        row = evaluate(n, target)
        output["cases"].append(row)
        print(json.dumps(row, indent=2), flush=True)
    destination = Path(__file__).with_name("width_variants_results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
