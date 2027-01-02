"""Multilinear integer polynomials over Boolean variables.

Every variable ``y_j`` is assumed to live in ``{0, 1}``, so the reduction
``y_j**2 = y_j`` is applied automatically on multiplication.  A monomial is a
``frozenset`` of variable ids; the empty frozenset is the constant monomial.
"""
from __future__ import annotations

from typing import Dict, FrozenSet, Iterable, Mapping, Set

Monomial = FrozenSet[int]
ONE: Monomial = frozenset()


def _v2(c: int) -> int:
    """2-adic valuation of a non-zero integer."""
    return ((c & -c).bit_length() - 1)


class Poly:
    __slots__ = ("terms",)

    def __init__(self, terms: Mapping[Monomial, int] | None = None):
        self.terms: Dict[Monomial, int] = {
            m: c for m, c in (terms or {}).items() if c != 0
        }

    # -- constructors -----------------------------------------------------
    @classmethod
    def const(cls, c: int) -> "Poly":
        return cls({ONE: c})

    @classmethod
    def var(cls, i: int) -> "Poly":
        return cls({frozenset([i]): 1})

    @staticmethod
    def _coerce(o) -> "Poly":
        if isinstance(o, Poly):
            return o
        if isinstance(o, int):
            return Poly.const(o)
        raise TypeError(f"cannot coerce {o!r} to Poly")

    # -- arithmetic -------------------------------------------------------
    def __add__(self, o) -> "Poly":
        o = self._coerce(o)
        t = dict(self.terms)
        for m, c in o.terms.items():
            t[m] = t.get(m, 0) + c
        return Poly(t)

    __radd__ = __add__

    def __neg__(self) -> "Poly":
        return Poly({m: -c for m, c in self.terms.items()})

    def __sub__(self, o) -> "Poly":
        return self + (-self._coerce(o))

    def __rsub__(self, o) -> "Poly":
        return self._coerce(o) - self

    def __mul__(self, o) -> "Poly":
        if isinstance(o, int):
            return Poly({m: c * o for m, c in self.terms.items()})
        o = self._coerce(o)
        t: Dict[Monomial, int] = {}
        for m1, c1 in self.terms.items():
            for m2, c2 in o.terms.items():
                m = m1 | m2  # idempotence: y^2 = y
                t[m] = t.get(m, 0) + c1 * c2
        return Poly(t)

    __rmul__ = __mul__

    def __pow__(self, e: int) -> "Poly":
        out = Poly.const(1)
        for _ in range(e):
            out = out * self
        return out

    def __eq__(self, o) -> bool:
        return isinstance(o, Poly) and self.terms == o.terms

    def __hash__(self) -> int:
        return hash(frozenset(self.terms.items()))

    def __bool__(self) -> bool:
        return bool(self.terms)

    def __repr__(self) -> str:
        if not self.terms:
            return "0"
        parts = []
        for m in sorted(self.terms, key=lambda m: (len(m), sorted(m))):
            c = self.terms[m]
            mon = "*".join(f"y{j}" for j in sorted(m)) or "1"
            parts.append(f"{c}*{mon}" if mon != "1" else f"{c}")
        return " + ".join(parts)

    # -- queries ----------------------------------------------------------
    def variables(self) -> Set[int]:
        s: Set[int] = set()
        for m in self.terms:
            s |= m
        return s

    def degree(self) -> int:
        return max((len(m) for m in self.terms), default=0)

    def constant(self) -> int:
        return self.terms.get(ONE, 0)

    def is_zero(self) -> bool:
        return not self.terms

    def valuation2(self) -> int | None:
        """Minimum 2-adic valuation over all coefficients (None if zero)."""
        if not self.terms:
            return None
        return min(_v2(c) for c in self.terms.values())

    def shift_right(self, v: int) -> "Poly":
        """Exact division of every coefficient by 2**v."""
        return Poly({m: c >> v for m, c in self.terms.items()})

    def mod(self, M: int, centered: bool = False) -> "Poly":
        """Reduce coefficients modulo M (into [0, M) or [-M/2, M/2))."""
        t = {}
        for m, c in self.terms.items():
            c %= M
            if centered and c > M // 2:
                c -= M
            t[m] = c
        return Poly(t)

    # -- evaluation -------------------------------------------------------
    def substitute(self, assignment: Mapping[int, int]) -> "Poly":
        out: Dict[Monomial, int] = {}
        for m, c in self.terms.items():
            rest = []
            dead = False
            for v in m:
                a = assignment.get(v)
                if a is None:
                    rest.append(v)
                elif a == 0:
                    dead = True
                    break
            if dead:
                continue
            key = frozenset(rest)
            out[key] = out.get(key, 0) + c
        return Poly(out)

    def evaluate(self, assignment: Mapping[int, int]) -> int:
        total = 0
        for m, c in self.terms.items():
            prod = 1
            for v in m:
                if assignment[v] == 0:
                    prod = 0
                    break
            total += c * prod
        return total


def monomials_up_to(variables: Iterable[int], max_degree: int) -> list[Monomial]:
    """All multilinear monomials over ``variables`` with degree <= max_degree."""
    vs = sorted(set(variables))
    out: list[Monomial] = [ONE]
    frontier: list[tuple[int, ...]] = [()]
    for _ in range(min(max_degree, len(vs))):
        nxt = []
        for tup in frontier:
            start = vs.index(tup[-1]) + 1 if tup else 0
            for v in vs[start:]:
                nt = tup + (v,)
                nxt.append(nt)
                out.append(frozenset(nt))
        frontier = nxt
    return out
