"""Store A: pseudo-Boolean / bounded-integer linear constraints.

Holds lifted adders ``sum 2^i (a_i + b_i - s_i) - 2^n q = 0``, McCormick
envelopes for AND gates, and parity rows lifted from Store B
(``sum_{j in S} x_j - 2*sigma = b``).

This module re-exports ``PBRow`` and ``PBConflict`` from ``carry_lift`` and
wraps the classic bound-propagation logic (``PBStore``) for engine
compatibility.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .carry_lift import PBConflict
from .carry_lift import PBRow

__all__ = [
    "PBConflict",
    "PBConstraint",
    "PBRow",
    "PBStore",
    "_ceil_div",
]


@dataclass(frozen=True)
class PBConstraint:
    coeffs: Tuple[Tuple[int, int], ...]  # ((var, coeff), ...)
    rhs: int
    eq: bool  # True: == rhs ; False: <= rhs

    def __str__(self) -> str:
        lhs = " + ".join(f"{c}*x{v}" for v, c in self.coeffs)
        return f"{lhs} {'==' if self.eq else '<='} {self.rhs}"


def _ceil_div(a: int, b: int) -> int:
    return -((-a) // b)


class PBStore:
    """Classic bound-propagation PB store (Store A).

    Wraps ``PBRow`` objects for the constraint model, but uses the
    traditional constraint-list + watch-list + fixpoint loop that
    ``engine.py`` and ``layered.py`` expect.
    """

    __slots__ = ("constraints", "domains", "watch")

    def __init__(self):
        self.constraints: List[PBConstraint] = []
        self.domains: Dict[int, Tuple[int, int]] = {}  # var -> (lo, hi)
        self.watch: Dict[int, List[int]] = {}  # var -> constraint indices

    def copy(self) -> "PBStore":
        s = PBStore()
        s.constraints = list(self.constraints)
        s.domains = dict(self.domains)
        s.watch = {v: list(ix) for v, ix in self.watch.items()}
        return s

    # -- domains ----------------------------------------------------------
    def declare(self, var: int, lo: int = 0, hi: int = 1) -> None:
        self.domains.setdefault(var, (lo, hi))

    def domain(self, var: int) -> Tuple[int, int]:
        return self.domains.get(var, (0, 1))

    def fix(self, var: int, val: int) -> bool:
        """Narrow var to val; return True if domain changed. Raise on empty."""
        lo, hi = self.domain(var)
        if val < lo or val > hi:
            raise PBConflict(f"x{var}={val} outside [{lo},{hi}]")
        if lo == hi:
            return False
        self.domains[var] = (val, val)
        return True

    # -- adding constraints ----------------------------------------------
    def add(self, coeffs: Dict[int, int], rhs: int, eq: bool = False) -> int:
        items = tuple(sorted((v, c) for v, c in coeffs.items() if c != 0))
        if not items:
            if (rhs != 0) if eq else (rhs < 0):
                raise PBConflict("trivially infeasible constraint")
            return -1
        c = PBConstraint(items, rhs, eq)
        idx = len(self.constraints)
        self.constraints.append(c)
        for v, _ in items:
            self.declare(v)
            self.watch.setdefault(v, []).append(idx)
        return idx

    def add_ge(self, coeffs: Dict[int, int], rhs: int) -> int:
        return self.add({v: -c for v, c in coeffs.items()}, -rhs, eq=False)

    def add_lifted_adder(self, a_vars, b_vars, s_vars, overflow_var) -> int:
        """A + B - S - 2^n q = 0 as a single PB equality (no carry vars)."""
        coeffs: Dict[int, int] = {}
        n = len(a_vars)
        for i in range(n):
            w = 1 << i
            coeffs[a_vars[i]] = coeffs.get(a_vars[i], 0) + w
            coeffs[b_vars[i]] = coeffs.get(b_vars[i], 0) + w
            coeffs[s_vars[i]] = coeffs.get(s_vars[i], 0) - w
        coeffs[overflow_var] = coeffs.get(overflow_var, 0) - (1 << n)
        return self.add(coeffs, 0, eq=True)

    def add_mccormick_and(self, a: int, b: int, z: int) -> None:
        """Convex hull of z = a*b over {0,1}^2."""
        self.add({z: 1, a: -1}, 0)          # z <= a
        self.add({z: 1, b: -1}, 0)          # z <= b
        self.add({a: 1, b: 1, z: -1}, 1)    # a + b - z <= 1

    def add_parity(self, vars_: List[int], rhs_bit: int, sigma: int) -> int:
        """sum_{j in S} x_j - 2*sigma = rhs_bit, sigma in [0, |S|//2]."""
        self.declare(sigma, 0, len(vars_) // 2)
        coeffs = {v: 1 for v in vars_}
        coeffs[sigma] = -2
        return self.add(coeffs, rhs_bit & 1, eq=True)

    # -- propagation ------------------------------------------------------
    def _propagate_le(self, c: PBConstraint, changed: set) -> None:
        """Propagate sum c_j x_j <= rhs via bounds."""
        min_lhs = 0
        for v, cj in c.coeffs:
            lo, hi = self.domain(v)
            min_lhs += cj * lo if cj > 0 else cj * hi
        slack = c.rhs - min_lhs
        if slack < 0:
            raise PBConflict(str(c))
        for v, cj in c.coeffs:
            lo, hi = self.domain(v)
            if lo == hi:
                continue
            if cj > 0:
                new_hi = lo + slack // cj
                if new_hi < hi:
                    self.domains[v] = (lo, new_hi)
                    changed.add(v)
            else:
                new_lo = hi - slack // (-cj)
                if new_lo > lo:
                    self.domains[v] = (new_lo, hi)
                    changed.add(v)

    def propagate(self, assignment: Dict[int, int]) -> List[Tuple[int, int]]:
        """Fixpoint bound propagation.

        Returns newly fixed 0/1 variables as (var, val).
        """
        for v, val in assignment.items():
            if v in self.domains:
                self.fix(v, val)
        pending = set(range(len(self.constraints)))
        newly: List[Tuple[int, int]] = []
        while pending:
            idx = pending.pop()
            c = self.constraints[idx]
            changed: set = set()
            self._propagate_le(c, changed)
            if c.eq:
                neg = PBConstraint(
                    tuple((v, -cj) for v, cj in c.coeffs), -c.rhs, False
                )
                self._propagate_le(neg, changed)
            if changed:
                pending.add(idx)
            for v in changed:
                lo, hi = self.domains[v]
                if lo == hi and v not in assignment:
                    newly.append((v, lo))
                for j in self.watch.get(v, ()):
                    pending.add(j)
        seen: Dict[int, int] = {}
        for v, val in newly:
            seen[v] = val
        return [(v, val) for v, val in seen.items() if self.domains[v][0] == self.domains[v][1]]

    def check(self, assignment: Dict[int, int]) -> bool:
        """Full feasibility check given all Boolean vars assigned."""
        try:
            self.propagate(assignment)
        except PBConflict:
            return False
        for c in self.constraints:
            lo_sum = hi_sum = 0
            for v, cj in c.coeffs:
                lo, hi = self.domain(v)
                lo_sum += cj * lo if cj > 0 else cj * hi
                hi_sum += cj * hi if cj > 0 else cj * lo
            if c.eq:
                if not (lo_sum <= c.rhs <= hi_sum):
                    return False
            elif lo_sum > c.rhs:
                return False
        return True
