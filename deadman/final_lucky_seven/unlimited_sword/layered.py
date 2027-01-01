"""Layered recursive lifter (incremental, O(sum of gate sizes)).

Advance the whole circuit one 2-adic lift at a time.  Precision level
``k = 0, 1, 2, ...`` is one matrix layer: the mod-2 Jacobian rows of every
gate whose residual currently sits at valuation ``k`` are assembled into a
single F_2 system and solved at once, forced bits are fixed, and the
frontier is recomputed.

Two things make this linear rather than quadratic in circuit depth:

* **Targeted substitution.**  Each gate's residual is kept as a mutable
  term map.  Fixing a bit ``y_j = b`` only visits the monomials that contain
  ``y_j`` (``O(1)`` for a linear adder term, since each variable appears
  once), instead of rebuilding the whole polynomial.  The 2-adic valuation
  is re-derived from just the touched terms.

* **Level buckets.**  Equations are indexed by their current valuation, so
  the lifter pops the lowest non-empty layer directly instead of scanning
  every gate to find the frontier.

Non-affine residuals in few variables are handed to the injected local
resolver (Coppersmith shift rows); everything else flows through the shared
F_2 store.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from .gf2 import GF2Conflict, GF2System
from .poly import ONE, Monomial, Poly


class LiftConflict(Exception):
    pass


def _v2(c: int) -> int:
    return (c & -c).bit_length() - 1


class _Eq:
    """A gate congruence ``sum coeff*monomial == 0 (mod 2**mod_exp)`` with an
    incrementally maintained residual and 2-adic valuation.

    ``vcount[v]`` counts live terms whose coefficient has 2-adic valuation
    ``v``; ``level = min(vcount)`` is kept current without ever rescanning
    all terms, so a single-bit substitution costs only the number of
    monomials that contain that bit."""

    __slots__ = ("idx", "mod_exp", "tag", "terms", "level", "tbv", "vindex")

    def __init__(self, idx: int, poly: Poly, mod_exp: int, tag: str):
        self.idx = idx
        self.mod_exp = mod_exp
        self.tag = tag
        self.terms: Dict[Monomial, int] = {}
        # terms bucketed by 2-adic valuation of their coefficient
        self.tbv: Dict[int, Dict[Monomial, int]] = {}
        # var -> set of live monomials containing it (so a substitution visits
        # only the affected monomials, never the whole polynomial)
        self.vindex: Dict[int, Set[Monomial]] = {}
        self.level: Optional[int] = None  # maintained incrementally by _add_term
        for m, c in poly.terms.items():
            if c:
                self._add_term(m, c)

    def clone(self) -> "_Eq":
        e = _Eq.__new__(_Eq)
        e.idx, e.mod_exp, e.tag = self.idx, self.mod_exp, self.tag
        e.terms = dict(self.terms)
        e.tbv = {v: dict(d) for v, d in self.tbv.items()}
        e.vindex = {j: set(ms) for j, ms in self.vindex.items()}
        e.level = self.level
        return e

    def _add_term(self, m: Monomial, c: int) -> None:
        self.terms[m] = c
        v = _v2(c)
        b = self.tbv.get(v)
        if b is None:
            self.tbv[v] = {m: c}
        else:
            b[m] = c
        if self.level is None or v < self.level:
            self.level = v  # min can only drop on insertion
        for j in m:
            s = self.vindex.get(j)
            if s is None:
                self.vindex[j] = {m}
            else:
                s.add(m)

    def _del_term(self, m: Monomial) -> int:
        c = self.terms.pop(m)
        v = _v2(c)
        b = self.tbv[v]
        del b[m]
        if not b:
            del self.tbv[v]
        for j in m:
            s = self.vindex[j]
            s.discard(m)
            if not s:
                del self.vindex[j]
        return c

    def _refresh_level(self) -> None:
        """Re-establish ``level`` as min valuation after deletions.

        ``level`` only ever needs raising here (insertions lower it directly),
        and it rises monotonically for a Hensel ladder, so scanning upward from
        the stale value costs O(1) amortized across the whole lift."""
        if not self.tbv:
            self.level = None
            return
        v = self.level
        if v in self.tbv:
            return
        # scan upward first (the common, monotone case); fall back to min()
        hi = self.mod_exp
        while v <= hi:
            if v in self.tbv:
                self.level = v
                return
            v += 1
        self.level = min(self.tbv)

    def assign(self, var: int, val: int) -> None:
        """Substitute ``y_var = val`` touching only monomials that contain it."""
        affected = self.vindex.get(var)
        if not affected:
            return
        for m in list(affected):
            c = self._del_term(m)
            if val == 0:
                continue
            key = m - {var}  # idempotence already applied; just drop the var
            old = self.terms.get(key, 0)
            if old:
                self._del_term(key)
            nc = old + c
            if nc:
                self._add_term(key, nc)
        self._refresh_level()

    # -- views used when a layer fires ---------------------------------
    def is_dead(self) -> bool:
        return self.level is None or self.level >= self.mod_exp

    def affine_row(self) -> Tuple[Optional[Tuple[int, int]], bool]:
        """mod-2 row of residual>>level, using ONLY the terms whose coefficient
        valuation equals ``level`` (higher-valuation terms vanish mod 2).

        Returns (row | None, is_constant).  ``row`` is None when the active
        monomials are not all degree <= 1 (a non-linear layer)."""
        active = self.tbv[self.level]
        mask = 0
        rhs = 0
        has_var = False
        for m in active:  # coefficients are all odd after >>level, so mod 2 == 1
            d = len(m)
            if d == 0:
                rhs ^= 1
            elif d == 1:
                has_var = True
                (j,) = tuple(m)
                mask ^= 1 << j
            else:
                return None, False  # non-affine this layer
        if not has_var:
            return None, True
        return (mask, rhs), False

    def step_poly(self) -> "Poly":
        """Full residual divided by 2**level (for the local non-linear resolver;
        only built for small gates)."""
        v = self.level
        return Poly({m: (c >> v) for m, c in self.terms.items()})


@dataclass
class LayerReport:
    level: int
    gate_rows: int
    forced: List[Tuple[int, int]]
    coppersmith_rows: int = 0


class LayeredLifter:
    def __init__(
        self,
        equations: List[Tuple[Poly, int, str]],
        gf2: GF2System,
        *,
        resolver: Optional[Callable[[Poly, int], Optional[List[Tuple[int, int]]]]] = None,
        on_assign: Optional[Callable[[int, int], None]] = None,
        _share=None,
    ):
        self.gf2 = gf2
        self.resolver = resolver
        self.on_assign = on_assign
        self.layers: List[LayerReport] = []
        if _share is not None:
            self.assignment, self.eqs, self.watch, self.buckets, self._top = _share
            return
        self.assignment: Dict[int, int] = {}
        self.eqs: List[_Eq] = []
        self.watch: Dict[int, List[int]] = {}
        for i, (poly, mexp, tag) in enumerate(equations):
            e = _Eq(i, poly, mexp, tag)
            self.eqs.append(e)
            for v in poly.variables():
                self.watch.setdefault(v, []).append(i)
        self._top = max((e.mod_exp for e in self.eqs), default=0)
        self.buckets: Dict[int, Set[int]] = {}
        for e in self.eqs:
            self._bucket_add(e)

    def copy(self, gf2: GF2System) -> "LayeredLifter":
        eqs = [e.clone() for e in self.eqs]
        buckets = {lvl: set(s) for lvl, s in self.buckets.items()}
        share = (dict(self.assignment), eqs, self.watch, buckets, self._top)
        return LayeredLifter(
            [], gf2, resolver=self.resolver, on_assign=self.on_assign, _share=share
        )

    # ------------------------------------------------------------------
    def _bucket_add(self, e: _Eq) -> None:
        if not e.is_dead():
            self.buckets.setdefault(e.level, set()).add(e.idx)

    def _bucket_del(self, e: _Eq, level: Optional[int]) -> None:
        if level is not None and level in self.buckets:
            self.buckets[level].discard(e.idx)
            if not self.buckets[level]:
                del self.buckets[level]

    # ------------------------------------------------------------------
    def assign(self, var: int, val: int) -> None:
        cur = self.assignment.get(var)
        if cur is not None:
            if cur != val:
                raise LiftConflict(f"x{var}: {cur} vs {val}")
            return
        self.assignment[var] = val
        if self.on_assign:
            self.on_assign(var, val)
        for i in self.watch.get(var, ()):
            e = self.eqs[i]
            old = e.level
            before_dead = e.is_dead()
            e.assign(var, val)
            if e.level != old:
                if not before_dead:
                    self._bucket_del(e, old)
                self._bucket_add(e)

    def _absorb_gf2_units(self) -> bool:
        changed = False
        for v, b in self.gf2.drain_units():
            if v not in self.assignment:
                self.assign(v, b)
                changed = True
        return changed

    def _push_rows(self, rows: List[Tuple[int, int]]) -> bool:
        changed = False
        for mask, rhs in rows:
            if self.gf2.implies(mask, rhs):
                continue
            try:
                units = self.gf2.add_row(mask, rhs)
            except GF2Conflict:
                raise LiftConflict("F2 inconsistency during lift")
            changed = True
            for v, b in units:
                self.assign(v, b)
        return changed

    # ------------------------------------------------------------------
    def max_mod_exp(self) -> int:
        return self._top

    def _lowest_level(self) -> Optional[int]:
        return min(self.buckets) if self.buckets else None

    def lift(self, max_level: Optional[int] = None) -> bool:
        """Advance the lift ladder to fixpoint, lowest layer first."""
        top = self._top if max_level is None else max_level
        any_change = False
        while self._absorb_gf2_units():
            any_change = True
        while True:
            level = self._lowest_level()
            if level is None or level >= top:
                return any_change
            idxs = [i for i in self.buckets[level] if not self.eqs[i].is_dead()]
            rows: List[Tuple[int, int]] = []
            nonaffine: List[_Eq] = []
            gate_rows = 0
            for i in idxs:
                e = self.eqs[i]
                row, is_const = e.affine_row()
                if is_const:
                    raise LiftConflict(f"{e.tag}: constant residual != 0")
                gate_rows += 1
                if row is not None:
                    rows.append(row)
                else:
                    nonaffine.append(e)
            # Resolve non-affine residuals from the SAME snapshot, before any
            # push mutates them, then commit all rows together.
            copp = self._resolve_nonaffine(nonaffine)
            report = LayerReport(level, gate_rows, [], len(copp))
            fired = False
            n_before = len(self.assignment)
            if (rows or copp) and self._push_rows(rows + copp):
                fired = True
            while self._absorb_gf2_units():
                fired = True
            if fired:
                report.forced = [("count", len(self.assignment) - n_before)]
                self.layers.append(report)
                any_change = True
            else:
                return any_change

    def _resolve_nonaffine(self, eqs: List[_Eq]) -> List[Tuple[int, int]]:
        if not self.resolver:
            return []
        out: List[Tuple[int, int]] = []
        for e in eqs:
            step = e.step_poly()
            r = e.mod_exp - e.level
            rows = self.resolver(step, r)
            if rows:
                out.extend(rows)
        return out
