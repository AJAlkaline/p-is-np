"""Construct an exact prefix oracle from a CNF through a residual ROBDD.

This closes the *existence/implementation* gap in prefix-oracle descent, but not
its polynomial-time gap.  Building the ROBDD can take exponential time and space.
No existing repository file is modified by this module.

Prefixes are bit strings in the ROBDD variable order, not necessarily numeric
variable order.  After construction, dec(prefix) is a graph walk.  A nonzero
residual node means that some completion satisfies the original CNF.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from pathlib import Path
import random
import sys
from typing import Iterable, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lab.rfc6979lab.bdd import BDDManager


Clause = tuple[int, ...]


def _satisfies(clauses: Sequence[Clause], model: Sequence[bool]) -> bool:
    for clause in clauses:
        if not any((model[abs(lit) - 1] == (lit > 0)) for lit in clause):
            return False
    return True


@dataclass(frozen=True)
class BuildStats:
    allocated_nodes: int
    residual_nodes: int
    root: int


class ResidualPrefixOracle:
    """An exact but potentially exponential-space prefix-decision oracle."""

    def __init__(
        self,
        nvars: int,
        clauses: Iterable[Sequence[int]],
        order: Sequence[int] | None = None,
    ) -> None:
        self.nvars = int(nvars)
        self.clauses: tuple[Clause, ...] = tuple(
            tuple(int(lit) for lit in clause) for clause in clauses
        )
        self.order = tuple(range(self.nvars)) if order is None else tuple(order)
        if len(set(self.order)) != self.nvars or set(self.order) != set(range(self.nvars)):
            raise ValueError("order must contain every zero-based variable exactly once")
        for clause in self.clauses:
            for lit in clause:
                if lit == 0 or not 1 <= abs(lit) <= self.nvars:
                    raise ValueError(f"literal {lit} is outside the CNF")

        self.manager = BDDManager(self.order)
        roots = self.manager.from_cnf(self.nvars, self.clauses)
        root = 1
        for clause_root in roots:
            root = self.manager.and_(root, clause_root)
        self.root = root
        self._cache: dict[tuple[bool, ...], bool] = {}
        self.stats = BuildStats(
            allocated_nodes=self.manager.node_count,
            residual_nodes=self._reachable_nodes(root),
            root=root,
        )

    def _reachable_nodes(self, root: int) -> int:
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
            _level, low, high = self.manager._cofactors(edge)
            pending.extend((low, high))
        return len(seen)

    def _residual(self, prefix: tuple[bool, ...]) -> int:
        """Follow prefix levels; skipped levels are existentially irrelevant."""
        edge = self.root
        level_wanted = 0
        while edge not in (0, 1) and level_wanted < len(prefix):
            level, low, high = self.manager._cofactors(edge)
            if level < level_wanted:
                raise RuntimeError("ROBDD order violation")
            if level > level_wanted:
                # The relation does not depend on the intervening prefix bits.
                level_wanted = level
                continue
            edge = high if prefix[level_wanted] else low
            level_wanted += 1
        return edge

    def dec(self, prefix: Sequence[bool]) -> bool:
        """Return whether this ordered prefix has a satisfying completion."""
        key = tuple(prefix)
        if len(key) > self.nvars or any(type(bit) is not bool for bit in key):
            raise ValueError("prefix must be a Boolean sequence of length <= nvars")
        if key in self._cache:
            return self._cache[key]
        answer = self._residual(key) != 0
        self._cache[key] = answer
        return answer

    def witness(self) -> tuple[bool, ...] | None:
        """Use one true-child decision per level after the root SAT query."""
        if not self.dec(()):
            return None
        prefix: list[bool] = []
        for _ in range(self.nvars):
            if self.dec((*prefix, True)):
                prefix.append(True)
            else:
                # Correctness of dec on the live prefix makes the false child live.
                prefix.append(False)
        by_order = tuple(prefix)
        model = [False] * self.nvars
        for level, bit in enumerate(by_order):
            model[self.order[level]] = bit
        result = tuple(model)
        if not _satisfies(self.clauses, result):
            raise RuntimeError("internal error: residual descent returned a bad model")
        return result


def brute_prefix_answer(
    nvars: int,
    clauses: Sequence[Clause],
    order: Sequence[int],
    prefix: Sequence[bool],
) -> bool:
    for suffix in product((False, True), repeat=nvars - len(prefix)):
        ordered = tuple(prefix) + suffix
        model = [False] * nvars
        for level, bit in enumerate(ordered):
            model[order[level]] = bit
        if _satisfies(clauses, model):
            return True
    return False


def self_test(trials: int = 100, seed: int = 20261227) -> None:
    rng = random.Random(seed)
    for trial in range(trials):
        nvars = rng.randint(1, 6)
        clauses: list[Clause] = []
        for _ in range(rng.randint(0, 12)):
            width = rng.randint(0, min(3, nvars))
            variables = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(
                var if rng.choice((False, True)) else -var for var in variables
            ))
        order = list(range(nvars))
        rng.shuffle(order)
        oracle = ResidualPrefixOracle(nvars, clauses, order)
        model = oracle.witness()
        expected_sat = brute_prefix_answer(nvars, clauses, order, ())
        if (model is not None) != expected_sat:
            raise AssertionError(("wrong SAT verdict", trial, clauses, order))
        if model is not None and not _satisfies(clauses, model):
            raise AssertionError(("bad model", trial, model))
        for prefix_length in range(nvars + 1):
            for prefix in product((False, True), repeat=prefix_length):
                got = oracle.dec(prefix)
                expected = brute_prefix_answer(nvars, clauses, order, prefix)
                if got != expected:
                    raise AssertionError(( "bad prefix answer", trial, prefix, got, expected))
    print(f"prefix-oracle self-test: {trials} random CNFs, all prefixes checked")


if __name__ == "__main__":
    self_test()
