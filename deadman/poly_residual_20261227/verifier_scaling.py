"""Measure the verifier-guided Shannon compiler on the lower-bound family."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from poly_residual_20261227.fixed_order_lower_bound import (
    bad_order,
    disjoint_triples,
    good_order,
)
from poly_residual_20261227.verifier_guided import (
    CompilationBudgetExceeded,
    CompilationLimits,
    VerifierShannonCompiler,
    compile_with_order_fallback,
)


def compile_one(k: int, order: tuple[int, ...]):
    nvars, clauses = disjoint_triples(k)
    return VerifierShannonCompiler(
        nvars,
        clauses,
        order,
        CompilationLimits(10_000_000, 1_000_000, 10_000_000),
    ).compile()


def main() -> None:
    print(" k  bad_states  bad_verifier_calls  bad_nodes  good_states  good_calls  good_nodes")
    for k in range(1, 9):
        bad = compile_one(k, bad_order(k))
        good = compile_one(k, good_order(k))
        if bad.stats.states < (1 << k):
            raise AssertionError(("missing distinct x-prefix states", k, bad.stats.states))
        print(
            f"{k:2d} {bad.stats.states:11d} {bad.stats.verifier_calls:18d} "
            f"{bad.stats.nodes:10d} {good.stats.states:12d} "
            f"{good.stats.verifier_calls:11d} {good.stats.nodes:10d}"
        )

    nvars, clauses = disjoint_triples(10)
    try:
        VerifierShannonCompiler(
            nvars,
            clauses,
            bad_order(10),
            CompilationLimits(1_000, 1_000, 1_000),
        ).compile()
    except CompilationBudgetExceeded as error:
        print(f"Polynomially capped k=10 run: explicit abort ({error}).")
    else:
        raise AssertionError("the deliberately small budget should have been exceeded")

    fallback = compile_with_order_fallback(
        nvars,
        clauses,
        CompilationLimits(1_000, 1_000, 1_000),
    )
    if fallback.order != good_order(10) or fallback.stats.nodes != 30:
        raise AssertionError("adaptive fallback did not recover the grouped order")
    print(
        "Adaptive fallback: bad order exhausted its budget; grouped order "
        f"compiled exactly with {fallback.stats.nodes} nodes."
    )


if __name__ == "__main__":
    main()
