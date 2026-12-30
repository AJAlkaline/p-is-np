"""Test whether defaulting ABORTED to UNSAT would be unsound on a SAT input."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause, verify
from post_cleanup_counterexample_20261228.counterexample_search import solve
from post_cleanup_counterexample_20261228.php_search import php_exact3


HOLE = 1
SHARED_PIGEONS = (1, 5)


def auxiliary_for_pair(hole: int, first: int, second: int) -> int:
    """Recover the fresh variable allocated by php_exact3 for one binary clause."""
    pairs = [(a, b) for a in range(1, 6) for b in range(a + 1, 6)]
    return 26 + (hole - 1) * len(pairs) + pairs.index((first, second))


def satisfying_witness(clauses: tuple[Clause, ...]) -> dict[int, bool]:
    """Use a shared-hole assignment, then solve each independent auxiliary gadget."""
    chosen_hole = {1: 1, 2: 2, 3: 3, 4: 4, 5: 1}
    model = {
        (pigeon - 1) * 4 + hole: chosen_hole[pigeon] == hole
        for pigeon in range(1, 6)
        for hole in range(1, 5)
    }
    for auxiliary in range(21, 66):
        gadget = tuple(
            clause for clause in clauses
            if any(abs(lit) == auxiliary for lit in clause)
        )
        if not gadget:
            model[auxiliary] = False
            continue
        for value in (False, True):
            model[auxiliary] = value
            if verify(gadget, model):
                break
        else:
            raise AssertionError(("auxiliary gadget has no value", auxiliary))
    assert verify(clauses, model)
    return model


def main() -> None:
    nvars, original = php_exact3(4)
    auxiliary = auxiliary_for_pair(HOLE, *SHARED_PIGEONS)
    clauses = tuple(
        clause for clause in original
        if all(abs(lit) != auxiliary for lit in clause)
    )
    assert len(original) - len(clauses) == 2
    model = satisfying_witness(clauses)
    print(
        f"SAT relaxation: pigeons {SHARED_PIGEONS} may share hole {HOLE}; "
        f"removed auxiliary {auxiliary}; vars={nvars}, clauses={len(clauses)}",
        flush=True,
    )
    print(f"explicit original-formula witness verified: {len(model)} variables", flush=True)
    result = solve(nvars, clauses)
    summary = {
        "nvars": nvars,
        "clauses": len(clauses),
        "ground_truth": "SAT",
        "removed_pair_constraint": {
            "hole": HOLE,
            "pigeons": SHARED_PIGEONS,
            "auxiliary": auxiliary,
        },
        "status": result["status"],
        "steps": result.get("steps"),
        "max_new": result.get("max_new"),
        "max_total": result.get("max_total"),
    }
    print(summary, flush=True)
    output = {
        "summary": summary,
        "relaxation_argument": (
            "Pigeons 1 and 5 share hole 1; pigeons 2, 3, and 4 use holes "
            "2, 3, and 4 respectively. Only the omitted pairwise constraint "
            "permitted this sharing, so every retained pairwise clause holds."
        ),
        "witness": model,
        "witness_verifies_original_relaxed_3cnf": verify(clauses, model),
        "clauses": clauses,
        "result": result,
    }
    destination = Path(__file__).with_name("sat_abort.json" if result["status"] == "ABORTED" else "sat_relaxation_result.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    if result["status"] == "ABORTED":
        print("FALSE UNSAT COUNTEREXAMPLE: a verified-SAT input aborts", flush=True)
    else:
        print("This relaxation did not abort; no completeness claim is made", flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
