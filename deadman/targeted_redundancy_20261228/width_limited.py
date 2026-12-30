"""Try width-limited proofs for the targeted redundant clause."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from resolution_certificate_20261228.resolution_certificate import (
    resolution_closure,
    target_witness,
    verify_closure,
)
from targeted_redundancy_20261228.targeted_certificate import proof_ancestors


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    data = json.loads((root / "iterated_elimination_20261228" / "results.json").read_text())["regular_obstruction"]
    original = tuple(tuple(clause) for clause in data["clauses"])
    target = (-3, 4, 6)
    rest = tuple(clause for clause in original if clause != target)
    results = []
    for width, budget in ((3, 20000), (4, 12800)):
        closure = resolution_closure(rest, budget, width)
        assert verify_closure(closure)
        witness = target_witness(closure, target)
        record = {
            "width": width,
            "budget": budget,
            "derivations": len(closure.derivations),
            "exhausted": closure.budget_exhausted,
            "witness": witness,
            "witness_clause": closure.clauses[witness] if witness is not None else None,
            "proof_derived_clauses": len(proof_ancestors(closure, witness)) if witness is not None else None,
        }
        results.append(record)
        print(record, flush=True)
        if witness is not None:
            break
    destination = Path(__file__).with_name("width_results.json")
    destination.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
