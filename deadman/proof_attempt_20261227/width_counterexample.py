"""A polynomial-size 3SAT family with clique primal graphs and hidden table cost.

For n variables, include (x_i OR x_j OR x_k) for every i < j < k.
Every pair co-occurs, so the primal graph is K_n and every elimination order has
structural induced width n-1.  The formula is nevertheless trivially SAT and is
removed immediately by pure-literal preprocessing.

The family also exposes a separate accounting issue: the existing solver's
reported width/schedule_cost use input and post-projection relations, while its
and_many calls materialize conjunctions whose scopes can be much wider.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import lab.rfc6979lab.consolidation as C
from proof_attempt_20261227.prefix_oracle import ResidualPrefixOracle


def all_positive_triples(n: int) -> list[list[int]]:
    return [list(map(int, triple)) for triple in combinations(range(1, n + 1), 3)]


def assert_clique_primal(n: int, clauses: list[list[int]]) -> None:
    pairs = set()
    for clause in clauses:
        pairs.update(combinations(sorted(abs(lit) for lit in clause), 2))
    expected = set(combinations(range(1, n + 1), 2))
    if pairs != expected:
        raise AssertionError("primal graph is not K_n")


def measure(n: int) -> dict[str, int | float]:
    clauses = all_positive_triples(n)
    assert_clique_primal(n, clauses)
    original_and = C.and_relation
    observed = {"max_arity": 0, "loop_iterations": 0}

    def instrumented_and(a, b):
        # Match the fast exits before and_relation's enumeration loop.
        if not (a.is_false or b.is_false or a.is_true or b.is_true):
            arity = len(set(a.scope) | set(b.scope))
            observed["max_arity"] = max(observed["max_arity"], arity)
            observed["loop_iterations"] += 1 << arity
        return original_and(a, b)

    C.and_relation = instrumented_and
    try:
        started = time.perf_counter()
        # Explicit ascending order avoids conflating scheduler cost with residual cost.
        result = C.solve_cnf(n, clauses, order=tuple(range(n)), verify=False)
        elapsed = time.perf_counter() - started
    finally:
        C.and_relation = original_and

    if not result.sat or result.model is None:
        raise AssertionError("positive formula should be SAT")
    for clause in clauses:
        if not any((result.model[abs(lit) - 1] == (lit > 0)) for lit in clause):
            raise AssertionError("returned model does not satisfy input")
    if result.width != 3:
        raise AssertionError(("unexpected reported width", n, result.width))
    if any(result.step_widths):
        raise AssertionError(("expected zero post-projection widths", result.step_widths))
    if observed["max_arity"] != n:
        raise AssertionError(("missing full transient bucket", n, observed["max_arity"]))

    return {
        "n": n,
        "clauses": len(clauses),
        "reported_width": result.width,
        "schedule_cost": result.schedule_cost,
        "max_transient_arity": observed["max_arity"],
        "conjunction_loop_iterations": observed["loop_iterations"],
        "seconds": elapsed,
    }


def measure_bdd(n: int) -> dict[str, int | float]:
    clauses = all_positive_triples(n)
    started = time.perf_counter()
    oracle = ResidualPrefixOracle(n, clauses)
    model = oracle.witness()
    elapsed = time.perf_counter() - started
    if model is None or not all(model):
        raise AssertionError("the positive clique family should return the all-true model")
    return {
        "allocated": oracle.stats.allocated_nodes,
        "residual": oracle.stats.residual_nodes,
        "seconds": elapsed,
    }


def main() -> None:
    print("n clauses reported_width schedule_cost transient_arity conjunction_loops seconds")
    for n in range(4, 13):
        row = measure(n)
        print(
            f"{n:2d} {row['clauses']:7d} {row['reported_width']:14d} "
            f"{row['schedule_cost']:13d} {row['max_transient_arity']:15d} "
            f"{row['conjunction_loop_iterations']:17d} {row['seconds']:.4f}"
        )
    print("All rows: primal=K_n, SAT, reported width=3, but transient arity=n.")
    print("\nROBDD representation of the same family")
    print(" n allocated_nodes residual_nodes seconds")
    for n in range(4, 17):
        row = measure_bdd(n)
        print(f"{n:2d} {row['allocated']:14d} {row['residual']:14d} {row['seconds']:.4f}")


if __name__ == "__main__":
    main()
