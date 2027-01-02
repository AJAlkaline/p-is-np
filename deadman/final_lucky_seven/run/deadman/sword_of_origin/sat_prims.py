"""sat_prims: single home for the clause primitives shared by the solver stack.

Previously `canon_clause`/`_canonical_clause` existed in three modules and
`subsumption_reduce` in four (lucky_seven, clause_cleanup, xor_consolidation,
streaming's `_fast_subsumption`).  They are consolidated here:

- `canon_clause`        — canonical sorted clause tuple, None for tautologies
- `variables`           — variable set of a clause iterable
- `verify`              — model verification against clauses
- `simplify`            — restrict clauses by one literal assignment
- `subsumption_reduce`  — occurrence-indexed forward subsumption (one pass)
- `normalize`           — canonicalize + dedupe + subsumption reduce

All functions are semantics-preserving merges of the former duplicates.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from typing import Iterable, Sequence

Clause = tuple[int, ...]
Model = dict[int, bool]


def canon_clause(literals: Iterable[int]) -> Clause | None:
    lits = set(literals)
    if any(-lit in lits for lit in lits):
        return None
    return tuple(sorted(lits, key=lambda x: (abs(x), x < 0)))


def variables(clauses: Iterable[Clause]) -> set[int]:
    return {abs(lit) for clause in clauses for lit in clause}


def verify(clauses: Iterable[Clause], model: Model) -> bool:
    for clause in clauses:
        satisfied = False
        for lit in clause:
            var = abs(lit)
            if var not in model:
                return False
            if model[var] == (lit > 0):
                satisfied = True
                break
        if not satisfied:
            return False
    return True


def simplify(clauses: Iterable[Clause], var: int, value: bool) -> tuple[Clause, ...]:
    result: list[Clause] = []
    for clause in clauses:
        if any(abs(lit) == var and (lit > 0) == value for lit in clause):
            continue
        result.append(tuple(lit for lit in clause if abs(lit) != var))
    return tuple(result)


def subsumption_reduce(clauses: Iterable[Clause]) -> tuple[Clause, ...]:
    """Forward subsumption: drop every clause that has a kept subset clause.

    Occurrence-indexed merge of the former lucky_seven/clause_cleanup/
    xor_consolidation versions.  A clause C is subsumed iff some kept clause
    C' satisfies C' subseteq C; such a C' is nonempty and shares at least one
    literal with C, so scanning the union of C's literal occurrence lists
    (shortest first, only lengths < |C|) is complete.  This replaces the
    former 2**width subset-mask enumeration, which built millions of
    throwaway tuples on wide residuals.  Output is sorted by (width, clause)
    like all previous implementations.
    """
    ordered = sorted(set(clauses), key=lambda clause: (len(clause), clause))
    kept: list[Clause] = []
    seen: set[Clause] = set()
    occ: dict[int, list[int]] = {}
    for clause in ordered:
        width = len(clause)
        subsumed = clause in seen or () in seen
        if not subsumed and width:
            clause_set = set(clause)
            for literal in sorted(clause, key=lambda l: len(occ.get(l, ()))):
                for kid in occ.get(literal, ()):
                    other = kept[kid]
                    if len(other) < width and set(other) <= clause_set:
                        subsumed = True
                        break
                if subsumed:
                    break
        if subsumed:
            continue
        kid = len(kept)
        kept.append(clause)
        seen.add(clause)
        for literal in clause:
            occ.setdefault(literal, []).append(kid)
    return tuple(kept)


def normalize(clauses: Iterable[Sequence[int]]) -> tuple[Clause, ...]:
    canonical: list[Clause] = []
    seen: set[Clause] = set()
    for raw in clauses:
        clause = canon_clause(int(lit) for lit in raw)
        if clause is None or clause in seen:
            continue
        seen.add(clause)
        canonical.append(clause)
    return subsumption_reduce(canonical)
