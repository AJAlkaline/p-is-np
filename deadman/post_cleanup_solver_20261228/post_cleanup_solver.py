"""Full exact elimination with certified pre- and post-elimination cleanup."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from certified_preprocessor_20261228.certified_preprocessor import combined_reduce
from clause_parity_20261228.clause_parity import rup_reduce
from iterated_elimination_20261228.elimination_bounds import eliminate, lift_history
from local_block_rule_20261228.local_block_analysis import verify


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data = json.loads((root / "iterated_elimination_20261228" / "results.json").read_text())["regular_obstruction"]
    nvars = int(data["nvars"])
    original = tuple(tuple(clause) for clause in data["clauses"])
    residual = original
    remaining = list(range(1, nvars + 1))
    history = []
    records = []
    max_new = 0
    max_total = len(residual)
    max_width = 3
    while remaining:
        residual, pre_certificates = combined_reduce(residual, nvars)
        if any(len(clause) == 0 for clause in residual):
            result = {"status": "UNSAT", "records": records}
            break
        candidates = []
        for target in remaining:
            raw = eliminate(residual, target)
            cleaned, post_removed = rup_reduce(raw.after)
            new = len(set(cleaned) - set(residual))
            total = len(cleaned)
            width = max((len(clause) for clause in cleaned), default=0)
            if new <= 7 and total <= 7 * nvars:
                candidates.append({
                    "target": target, "raw": raw, "cleaned": cleaned,
                    "new": new, "total": total, "width": width,
                    "post_certificates": [{"clause": clause, "method": "RUP"} for clause in post_removed],
                    "fallback": False,
                })
        if not candidates:
            # Fixed-width proof search is a fallback only when RUP alone finds no candidate.
            for target in remaining:
                raw = eliminate(residual, target)
                cleaned, certificates = combined_reduce(raw.after, nvars)
                new = len(set(cleaned) - set(residual))
                total = len(cleaned)
                width = max((len(clause) for clause in cleaned), default=0)
                if new <= 7 and total <= 7 * nvars:
                    candidates.append({
                        "target": target, "raw": raw, "cleaned": cleaned,
                        "new": new, "total": total, "width": width,
                        "post_certificates": certificates, "fallback": True,
                    })
        if not candidates:
            result = {
                "status": "ABORTED", "reason": "no certified post-cleanup elimination meets bounds",
                "steps": len(history), "remaining": remaining, "records": records,
                "max_new": max_new, "max_total": max_total, "max_width": max_width,
            }
            break
        chosen = min(candidates, key=lambda item: (
            item["new"], item["total"], item["width"], item["target"]
        ))
        history.append(chosen["raw"])
        remaining.remove(chosen["target"])
        residual = chosen["cleaned"]
        max_new = max(max_new, chosen["new"])
        max_total = max(max_total, chosen["total"])
        max_width = max(max_width, chosen["width"])
        record = {
            "step": len(history),
            "target": chosen["target"],
            "raw_new": chosen["raw"].new_clauses,
            "new_after_cleanup": chosen["new"],
            "total_after": chosen["total"],
            "width_after": chosen["width"],
            "pre_certificates": pre_certificates,
            "post_certificates": chosen["post_certificates"],
            "fallback": chosen["fallback"],
        }
        records.append(record)
        print(f"step={record['step']}, target={record['target']}, raw_new={record['raw_new']}, "
              f"new={record['new_after_cleanup']}, total={record['total_after']}, "
              f"width={record['width_after']}, post_removals={len(record['post_certificates'])}",
              flush=True)
    else:
        assert not any(len(clause) == 0 for clause in residual)
        model = lift_history(history)
        assert model is not None and verify(original, model)
        result = {
            "status": "SAT", "steps": len(history), "records": records,
            "max_new": max_new, "max_total": max_total, "max_width": max_width,
            "verified_original_model": model,
        }
    destination = Path(__file__).with_name("results.json")
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"final status={result['status']}, steps={result.get('steps')}, "
          f"max_new={result.get('max_new')}, max_total={result.get('max_total')}", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
