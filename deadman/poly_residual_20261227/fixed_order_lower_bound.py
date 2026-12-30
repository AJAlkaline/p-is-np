"""An exponential fixed-order ROBDD lower bound with an O(k) verifier.

G_k = AND_{i=1..k} (x_i OR y_i OR z_i), on n=3k variables.

Bad order: all x variables, then all y variables, then all z variables.
After any x-prefix, let S be the indices whose x variable is false.  The
residual is AND_{i in S}(y_i OR z_i).  These 2^k residuals are pairwise
nonequivalent.  Every nonempty one needs a distinct nonterminal ROBDD node,
so every correct constructor for this fixed order needs at least 2^k-1
reachable nonterminals.

Good order: x_i,y_i,z_i consecutively.  The reachable ROBDD has 3k nodes.

This module reads the existing BDD implementation but modifies no prior file.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from pathlib import Path
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lab.rfc6979lab.bdd import BDDManager


def disjoint_triples(k: int) -> tuple[int, list[list[int]]]:
    if k < 1:
        raise ValueError("k must be positive")
    clauses = [
        [i, k + i, 2 * k + i]
        for i in range(1, k + 1)
    ]
    return 3 * k, clauses


def bad_order(k: int) -> tuple[int, ...]:
    # Numeric order is x_1,...,x_k,y_1,...,y_k,z_1,...,z_k.
    return tuple(range(3 * k))


def good_order(k: int) -> tuple[int, ...]:
    return tuple(
        var
        for i in range(k)
        for var in (i, k + i, 2 * k + i)
    )


def reachable_nodes(manager: BDDManager, root: int) -> int:
    seen: set[int] = set()
    pending = [root]
    while pending:
        edge = pending.pop()
        if edge in (0, 1):
            continue
        uid = abs(edge)
        if uid in seen:
            continue
        seen.add(uid)
        _level, low, high = manager._cofactors(edge)
        pending.extend((low, high))
    return len(seen)


def measure(k: int, order: tuple[int, ...]) -> tuple[int, int, float]:
    nvars, clauses = disjoint_triples(k)
    manager = BDDManager(order)
    started = time.perf_counter()
    roots = manager.from_cnf(nvars, clauses)
    root = 1
    for clause_root in roots:
        root = manager.and_(root, clause_root)
    elapsed = time.perf_counter() - started
    if root == 0:
        raise AssertionError("the all-positive formula must be satisfiable")
    return reachable_nodes(manager, root), manager.node_count, elapsed


def main() -> None:
    print(" k   n  bad_residual  2^k-1  good_residual  bad_allocated  seconds")
    for k in range(1, 13):
        bad, allocated, elapsed = measure(k, bad_order(k))
        good, _good_allocated, _good_seconds = measure(k, good_order(k))
        lower_bound = (1 << k) - 1
        if bad < lower_bound:
            raise AssertionError(("fixed-order lower bound failed", k, bad, lower_bound))
        if good != 3 * k:
            raise AssertionError(("unexpected grouped-order size", k, good))
        print(
            f"{k:2d} {3*k:3d} {bad:12d} {lower_bound:6d} "
            f"{good:13d} {allocated:13d} {elapsed:.4f}"
        )
    print("All rows: bad_residual >= 2^k-1; good_residual = 3k.")
    print("The same polynomial-size CNF and O(k) verifier are used in both columns.")


if __name__ == "__main__":
    main()
