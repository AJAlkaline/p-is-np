"""Analyze the over-7 local-block rule without modifying prior project files."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import random
from typing import Iterable, Sequence

Clause = tuple[int, ...]
CNF = tuple[Clause, ...]


def variables(clauses: Iterable[Clause]) -> set[int]:
    return {abs(lit) for clause in clauses for lit in clause}


def incident_block(clauses: Sequence[Clause], var: int) -> CNF:
    return tuple(clause for clause in clauses if var in clause or -var in clause)


def verify(clauses: Sequence[Clause], model: dict[int, bool]) -> bool:
    return all(any(model[abs(lit)] == (lit > 0) for lit in clause) for clause in clauses)


def brute_sat(clauses: Sequence[Clause]) -> bool:
    ordered = sorted(variables(clauses))
    for bits in product((False, True), repeat=len(ordered)):
        model = dict(zip(ordered, bits))
        if verify(clauses, model):
            return True
    return False


def simplify(clauses: Sequence[Clause], var: int, value: bool) -> CNF:
    result: list[Clause] = []
    for clause in clauses:
        if any(abs(lit) == var and (lit > 0) == value for lit in clause):
            continue
        reduced = tuple(lit for lit in clause if abs(lit) != var)
        result.append(reduced)
    return tuple(result)


def two_sat(clauses: Sequence[Clause]) -> bool:
    """Exact linear-size implication-graph decision for clauses of width <= 2."""
    if any(len(clause) > 2 for clause in clauses):
        raise ValueError("two_sat received a clause wider than two")
    if any(len(clause) == 0 for clause in clauses):
        return False
    ordered = sorted(variables(clauses))
    index = {var: i for i, var in enumerate(ordered)}
    size = 2 * len(ordered)
    graph: list[list[int]] = [[] for _ in range(size)]
    reverse: list[list[int]] = [[] for _ in range(size)]

    def node(lit: int) -> int:
        return 2 * index[abs(lit)] + int(lit < 0)

    def implication(source: int, target: int) -> None:
        graph[source].append(target)
        reverse[target].append(source)

    for clause in clauses:
        if len(clause) == 1:
            a = clause[0]
            implication(node(-a), node(a))
        else:
            a, b = clause
            implication(node(-a), node(b))
            implication(node(-b), node(a))

    visited = [False] * size
    finish: list[int] = []
    for start in range(size):
        if visited[start]:
            continue
        visited[start] = True
        stack = [(start, 0)]
        while stack:
            current, offset = stack[-1]
            if offset < len(graph[current]):
                nxt = graph[current][offset]
                stack[-1] = (current, offset + 1)
                if not visited[nxt]:
                    visited[nxt] = True
                    stack.append((nxt, 0))
            else:
                finish.append(current)
                stack.pop()

    component = [-1] * size
    label = 0
    for start in reversed(finish):
        if component[start] != -1:
            continue
        component[start] = label
        stack = [start]
        while stack:
            current = stack.pop()
            for nxt in reverse[current]:
                if component[nxt] == -1:
                    component[nxt] = label
                    stack.append(nxt)
        label += 1

    return all(component[2 * i] != component[2 * i + 1] for i in range(len(ordered)))


def centered_block_sides(clauses: Sequence[Clause], var: int) -> tuple[bool, bool]:
    """Return local viability for var=False and var=True, using exact 2SAT."""
    block = incident_block(clauses, var)
    if len(block) != len(clauses):
        raise ValueError("centered_block_sides requires only clauses incident to var")
    sides: list[bool] = []
    for value in (False, True):
        residual = simplify(block, var, value)
        if any(len(clause) > 2 for clause in residual):
            raise ValueError("fixing the center did not leave a 2CNF")
        sides.append(two_sat(residual))
    return sides[0], sides[1]


def centered_block_sat(clauses: Sequence[Clause], var: int) -> bool:
    false_side, true_side = centered_block_sides(clauses, var)
    return false_side or true_side


def exact_three_core() -> CNF:
    """All eight width-3 clauses on three variables; each excludes one model."""
    result = []
    for bits in product((False, True), repeat=3):
        result.append(tuple(
            var if not bit else -var
            for var, bit in zip((1, 2, 3), bits)
        ))
    return tuple(result)


def wide_neighborhood(m: int) -> CNF:
    """Eight clauses already have the maximum possible 17-variable neighborhood."""
    return tuple((1, 2 * i, 2 * i + 1) for i in range(1, m + 1))


def parity_triangle_counterexample() -> CNF:
    """Exact 3CNF: over-7 original-variable blocks are SAT, whole CNF is UNSAT.

    Each binary clause C is encoded by (C or w) and (C or not w), which is
    equivalent to C. The binary base says x!=y, y!=z, z!=x.
    """
    base = (
        (1, 2), (-1, -2),
        (2, 3), (-2, -3),
        (3, 1), (-3, -1),
    )
    result: list[Clause] = []
    fresh = 4
    for clause in base:
        result.append((*clause, fresh))
        result.append((*clause, -fresh))
        fresh += 1
    return tuple(result)


def self_test() -> None:
    core = exact_three_core()
    assert not brute_sat(core)
    assert all(brute_sat(core[:i] + core[i + 1:]) for i in range(8))
    print("exact-3 threshold: all 8 patterns UNSAT; every 7-clause subset SAT")

    rng = random.Random(20261228)
    for trial in range(200):
        other_count = rng.randint(1, 6)
        others = list(range(2, other_count + 2))
        clauses: list[Clause] = []
        for _ in range(rng.randint(0, 12)):
            neighbors = rng.sample(others, min(2, len(others)))
            while len(neighbors) < 2:
                neighbors.append(neighbors[0])
            signs = [rng.choice((False, True)) for _ in range(3)]
            clause = (
                1 if signs[0] else -1,
                neighbors[0] if signs[1] else -neighbors[0],
                neighbors[1] if signs[2] else -neighbors[1],
            )
            clauses.append(clause)
        expected = brute_sat(clauses)
        actual = centered_block_sat(clauses, 1)
        if actual != expected:
            raise AssertionError(("2SAT block mismatch", trial, expected, actual))
    print("centered <=3CNF check: 200 random blocks, two 2SAT calls match enumeration")

    wide = wide_neighborhood(8)
    wide_model = {var: var == 1 for var in variables(wide)}
    assert verify(wide, wide_model)
    assert len(wide) == 8 and len(variables(wide)) == 17
    assert centered_block_sat(wide, 1)
    print("wide trigger: 8 exact-3 clauses can span 17 variables and be SAT")

    counterexample = parity_triangle_counterexample()
    assert all(len(clause) == 3 and len({abs(x) for x in clause}) == 3
               for clause in counterexample)
    assert not brute_sat(counterexample)
    rows = []
    for var in (1, 2, 3):
        block = incident_block(counterexample, var)
        assert len(block) == 8
        assert brute_sat(block)
        assert centered_block_sat(block, var)
        rows.append((var, len(block), len(variables(block))))
    print("parity-triangle exact-3CNF: whole instance UNSAT")
    for var, count, width in rows:
        print(f"  variable {var}: {count} incident clauses, {width} block variables, block SAT")

    short = ((1,), (-1,))
    assert len(short) == 2 and not brute_sat(short)
    print("qualification: with shorter residual clauses, 2 clauses already suffice for UNSAT")


if __name__ == "__main__":
    self_test()
