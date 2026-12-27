"""Check exact residual counting after BDD construction, without editing prior code."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
from pathlib import Path
import random
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lab.rfc6979lab.bdd import BDDManager, _norm_edge


Clause = tuple[int, ...]


def verify(clauses: Sequence[Clause], model: Sequence[bool]) -> bool:
    return all(
        any(model[abs(lit) - 1] == (lit > 0) for lit in clause)
        for clause in clauses
    )


class BDDResidualCounter:
    """Count satisfying completions of every prefix of an already-built ROBDD."""

    def __init__(self, nvars: int, clauses: Sequence[Clause], order: Sequence[int]) -> None:
        self.nvars = nvars
        self.clauses = clauses
        self.order = tuple(order)
        self.manager = BDDManager(self.order)
        roots = self.manager.from_cnf(nvars, clauses)
        self.root = 1
        for clause_root in roots:
            self.root = self.manager.and_(self.root, clause_root)
        self._count_cache: dict[tuple[int, int], int] = {}

    def _residual(self, prefix: Sequence[bool]) -> int:
        edge = self.root
        wanted = 0
        while _norm_edge(edge) not in (0, 1) and wanted < len(prefix):
            level, low, high = self.manager._cofactors(edge)
            if level < wanted:
                raise RuntimeError("BDD order violation")
            if level > wanted:
                wanted = level
                continue
            edge = high if prefix[wanted] else low
            wanted += 1
        return edge

    def _count(self, edge: int, level: int) -> int:
        edge = _norm_edge(edge)
        if edge == 0:
            return 0
        if edge == 1:
            return 1 << (self.nvars - level)
        key = (edge, level)
        cached = self._count_cache.get(key)
        if cached is not None:
            return cached
        node_level, low, high = self.manager._cofactors(edge)
        if node_level < level:
            raise RuntimeError("BDD residual level moved backwards")
        # Variables skipped before this node are completely unconstrained.
        skipped = node_level - level
        result = (1 << skipped) * (
            self._count(low, node_level + 1)
            + self._count(high, node_level + 1)
        )
        self._count_cache[key] = result
        return result

    def count(self, prefix: Sequence[bool] = ()) -> int:
        return self._count(self._residual(prefix), len(prefix))

    def brute_count(self, prefix: Sequence[bool]) -> int:
        total = 0
        for suffix in product((False, True), repeat=self.nvars - len(prefix)):
            ordered = tuple(prefix) + suffix
            model = [False] * self.nvars
            for level, bit in enumerate(ordered):
                model[self.order[level]] = bit
            total += verify(self.clauses, model)
        return total

    def count_guided_witness(self) -> tuple[bool, ...] | None:
        if self.count() == 0:
            return None
        prefix: tuple[bool, ...] = ()
        for _ in range(self.nvars):
            true_count = self.count(prefix + (True,))
            # A live parent with no true child must have a live false child.
            prefix = prefix + ((True,) if true_count > 0 else (False,))
        model = [False] * self.nvars
        for level, bit in enumerate(prefix):
            model[self.order[level]] = bit
        result = tuple(model)
        if not verify(self.clauses, result):
            raise RuntimeError("count-guided descent returned a bad model")
        return result


def self_test(trials: int = 100, seed: int = 20261227) -> None:
    rng = random.Random(seed)
    sat_instances = 0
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
        counter = BDDResidualCounter(nvars, clauses, order)
        root_count = counter.count()
        falsifying = sum(
            not verify(clauses, model)
            for model in product((False, True), repeat=nvars)
        )
        if root_count + falsifying != 1 << nvars:
            raise AssertionError("SAT/falsification counts do not partition assignments")
        for length in range(nvars + 1):
            for prefix in product((False, True), repeat=length):
                count = counter.count(prefix)
                expected = counter.brute_count(prefix)
                if count != expected:
                    raise AssertionError(("bad residual count", trial, prefix, count, expected))
                if (count > 0) != (expected > 0):
                    raise AssertionError("count viability mismatch")
                if length < nvars:
                    children = counter.count(prefix + (False,)) + counter.count(prefix + (True,))
                    if children != count:
                        raise AssertionError(("child count partition failed", trial, prefix))
        witness = counter.count_guided_witness()
        if (witness is not None) != (root_count > 0):
            raise AssertionError("count-guided SAT verdict mismatch")
        if witness is not None:
            sat_instances += 1
    print(
        f"BDD residual counting: {trials} random CNFs; every prefix count, "
        "child partition, negation duality, and guided witness checked"
    )
    print(f"Verified count-guided models on {sat_instances} satisfiable instances")


if __name__ == "__main__":
    self_test()
