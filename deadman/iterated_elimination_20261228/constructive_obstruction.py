"""Construct deterministic balanced SAT formulas and test every first elimination."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import Clause, incident_block, verify
from iterated_elimination_20261228.elimination_bounds import eliminate


def cyclic_formula(nvars: int, first: tuple[int, int], second: tuple[int, int]) -> tuple[Clause, ...] | None:
    clauses: list[Clause] = []
    for negative_shift, positive_shift in (first, second):
        for i in range(nvars):
            clause = (
                -(i + 1),
                -((i + negative_shift) % nvars + 1),
                (i + positive_shift) % nvars + 1,
            )
            if len({abs(literal) for literal in clause}) != 3:
                return None
            clauses.append(tuple(sorted(clause, key=lambda lit: (abs(lit), lit < 0))))
    third = nvars // 3
    for base in range(third):
        clauses.append((base + 1, base + third + 1, base + 2 * third + 1))
    for base in range(0, nvars, 3):
        clauses.append((base + 1, base + 2, base + 3))
    canonical = tuple(sorted(set(clauses), key=lambda clause: (len(clause), clause)))
    if len(canonical) != len(clauses):
        return None
    return canonical


def main() -> None:
    nvars = 12
    tested = 0
    for first_shift in range(1, nvars):
        for first_positive in range(1, nvars):
            for second_shift in range(1, nvars):
                for second_positive in range(1, nvars):
                    clauses = cyclic_formula(
                        nvars,
                        (first_shift, first_positive),
                        (second_shift, second_positive),
                    )
                    if clauses is None:
                        continue
                    tested += 1
                    assert len(clauses) == 32
                    assert verify(clauses, {var: True for var in range(1, nvars + 1)})
                    for var in range(1, nvars + 1):
                        block = incident_block(clauses, var)
                        assert len(block) == 8
                        assert sum(var in clause for clause in clauses) == 4
                        assert sum(-var in clause for clause in clauses) == 4
                    steps = [eliminate(clauses, var) for var in range(1, nvars + 1)]
                    minimum = min(step.new_clauses for step in steps)
                    if minimum <= 7:
                        continue
                    print(f"FOUND shifts={(first_shift, first_positive)}, "
                          f"{(second_shift, second_positive)}")
                    print(f"tested={tested}, min_new={minimum}, "
                          f"max_new={max(step.new_clauses for step in steps)}")
                    print(f"clauses={clauses}")
                    print(f"new_by_variable={[step.new_clauses for step in steps]}")
                    print(f"raw_pairs={[step.candidate_pairs for step in steps]}")
                    return
    raise AssertionError(f"no obstruction among {tested} cyclic formulas")


if __name__ == "__main__":
    main()
