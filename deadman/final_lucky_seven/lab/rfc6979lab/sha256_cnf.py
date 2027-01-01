"""Minimal CNF base-class stub for streaming.py integration tests.

Mirrors the folding semantics the real rfc6979lab CNF relies on so the
two-pass CountingCNF/StreamingCNF build produces identical variable ids.
Only the pieces streaming.py touches are provided: var, notl, add_clause,
AND, XOR (MinimalGates supplies XOR3/OR/MUX/MAJ on top).
"""
from __future__ import annotations


class CNF:
    def __init__(self) -> None:
        self.n = 1
        self.clauses: list[list[int]] = []

    def var(self) -> int:
        self.n += 1
        return self.n

    def notl(self, lit: int) -> int:
        return -lit

    def add_clause(self, lits) -> None:
        self.clauses.append(list(lits))

    def AND(self, a, b):
        if a == 0 or b == 0:
            return 0
        if a == 1:
            return b
        if b == 1:
            return a
        if a == b:
            return a
        if a == -b:
            return 0
        o = self.var()
        self.add_clause([self.notl(a), self.notl(b), o])
        self.add_clause([a, -o])
        self.add_clause([b, -o])
        return o

    def XOR(self, a, b):
        if a == b:
            return 0
        if a == -b:
            return 1
        if a == 0:
            return b
        if a == 1:
            return self.notl(b)
        if b == 0:
            return a
        if b == 1:
            return self.notl(a)
        o = self.var()
        self.add_clause([-a, -b, -o])
        self.add_clause([a, b, -o])
        self.add_clause([a, -b, o])
        self.add_clause([-a, b, o])
        return o
