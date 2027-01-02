"""Store A + Store B: the Gemini-notes hybrid engine, as code.

Mirrors the architecture described in the Gemini notes:
  Store A (PB): lifted Z/2^n adder equalities + McCormick AND envelopes.
  Store B (GF(2)): incremental RREF over F_2 for XOR parities.

Two sound, polynomial engines that feed each other:
  1. ``Gf2Engine``  -- incremental Gaussian elimination (RREF) over GF(2)
      for XOR / XOR3 gate parities.  Parity consequences propagate through
      unassigned intermediates (x^y=o1, y^z=o2 => o1^o2=x^z).
  2. ``PBRow``      -- one lifted Z/2^n adder equality per maximal
      full-adder chain, propagated by interval-slack forcing.  Instead of n
      coupled quadratic carry equations with n-1 carry variables, a chain is
      summed with positional weights 2^i into ONE linear equality:

          sum_i 2^i (a_i + b_i - s_i) + c_0 - 2^k c_k = 0

      Internal carries cancel algebraically when chained.  Interval-slack
      propagation on this single row forces bits from the most significant
      end.  No carry variables, no branching.

Both engines are exported at module level for direct use by ``pb.py`` and
``gf2.py`` (which wrap them for engine compatibility).  The ``CarryLift``
class is the joint fixpoint propagator — the two engines feed each other
in a tight loop until no new assignment is derived.

Typical use::

    lift = CarryLift()
    lift.add_xor_gate(out, a, b)
    lift.add_lifted_adder(a_vars, b_vars, s_vars, q_var)
    contra, forced = lift.propagate(assignments)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .poly import Monomial, Poly


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _v2(c: int) -> int:
    """2-adic valuation of a non-zero integer."""
    return (c & -c).bit_length() - 1


def bits_of(mask: int):
    """Yield variable indices from a bitmask, least-significant first."""
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


def bits_of_list(mask: int):
    """Return variable indices from a bitmask as a list, least-significant first."""
    out = []
    while mask:
        low = mask & -mask
        out.append(low.bit_length() - 1)
        mask ^= low
    return out


def affine_relations(vectors, nvars_mask):
    """All F_2 affine relations satisfied by every vector in ``vectors``.

    ``vectors`` are bitmasks over the variables in ``nvars_mask``.  Returns a
    basis (mask, rhs) of relations ``sum_{j in mask} y_j = rhs`` that hold for
    all given vectors.  Used to turn a small enumerated solution set into
    parity rows for Store B.
    """
    var_list = list(bits_of(nvars_mask))
    n = len(var_list)
    if not vectors:
        return []
    rows = []
    for v in vectors:
        m = 0
        for pos, var in enumerate(var_list):
            if (v >> var) & 1:
                m |= 1 << pos
        m |= 1 << n  # constant column
        rows.append(m)
    pivots = {}
    for r in rows:
        for p, pr in pivots.items():
            if (r >> p) & 1:
                r ^= pr
        if r:
            p = r.bit_length() - 1
            for q in list(pivots):
                if (pivots[q] >> p) & 1:
                    pivots[q] ^= r
            pivots[p] = r
    free = [i for i in range(n + 1) if i not in pivots]
    rels = []
    for f in free:
        c = 1 << f
        for p, pr in pivots.items():
            if (pr >> f) & 1:
                c |= 1 << p
        mask = 0
        for pos, var in enumerate(var_list):
            if (c >> pos) & 1:
                mask |= 1 << var
        rhs = (c >> n) & 1
        if mask:
            rels.append((mask, rhs))
    return rels


# ---------------------------------------------------------------------------
# Store B: GF(2) parity engine
# ---------------------------------------------------------------------------

class GF2Conflict(Exception):
    """Raised when a row reduces to 0 = 1."""
    pass


class Gf2Engine:
    """Incremental RREF over GF(2) with a compact local variable indexing.

    Rows are ``(mask, rhs)`` pairs over local bit positions; the engine keeps
    the basis in reduced row echelon form so propagation under a partial
    assignment is a handful of big-int operations per row.
    """

    __slots__ = ("index", "rev", "rows", "contradiction")

    def __init__(self) -> None:
        self.index: dict = {}
        self.rev: list = []  # local bit position -> variable
        self.rows: dict = {}  # pivot bit -> [mask, rhs]
        self.contradiction = False

    def _bit(self, var) -> int:
        pos = self.index.get(var)
        if pos is None:
            pos = len(self.index)
            self.index[var] = pos
            self.rev.append(var)
        return pos

    def add_parity(self, variables, rhs) -> bool:
        """Add ``xor(variables) = rhs``.  Returns False on contradiction."""
        mask = 0
        for var in variables:
            mask ^= 1 << self._bit(var)
        rhs &= 1
        while mask:
            pivot = mask.bit_length() - 1
            row = self.rows.get(pivot)
            if row is None:
                break
            mask ^= row[0]
            rhs ^= row[1]
        if mask == 0:
            if rhs:
                self.contradiction = True
                return False
            return True
        pivot = mask.bit_length() - 1
        for other_pivot, row in self.rows.items():
            if row[0] >> pivot & 1:
                row[0] ^= mask
                row[1] ^= rhs
        self.rows[pivot] = [mask, rhs]
        return True

    def propagate(self, assignments) -> tuple:
        """Return (contradiction, forced) under a partial assignment.

        Substitutes the assignment into every row and RE-PIVOTS the reduced
        system (RREF), because substituting pinned outputs can expose unit
        rows only under new pivots.  Loops to a fixpoint so freshly forced
        variables cascade within one call.
        """
        if self.contradiction:
            return True, {}
        forced = {}
        index = self.index
        known = {v: val for v, val in assignments.items() if v in index}
        while True:
            assigned_mask = 0
            true_mask = 0
            for var, value in known.items():
                pos = index[var]
                assigned_mask |= 1 << pos
                if value:
                    true_mask |= 1 << pos
            basis = {}
            for row in self.rows.values():
                mask, rhs = row
                mask &= ~assigned_mask
                if mask != row[0]:
                    rhs ^= ((row[0] & true_mask).bit_count() & 1)
                while mask:
                    pivot = mask.bit_length() - 1
                    brow = basis.get(pivot)
                    if brow is None:
                        break
                    mask ^= brow[0]
                    rhs ^= brow[1]
                if mask == 0:
                    if rhs:
                        return True, {}
                    continue
                pivot = mask.bit_length() - 1
                for other in basis.values():
                    if other[0] >> pivot & 1:
                        other[0] ^= mask
                        other[1] ^= rhs
                basis[pivot] = [mask, rhs]
            learned = 0
            for pivot, (mask, rhs) in basis.items():
                if mask & (mask - 1) == 0:
                    var = self.rev[pivot]
                    if var not in known:
                        known[var] = bool(rhs)
                        forced[var] = bool(rhs)
                        learned += 1
            if not learned:
                return False, forced


class GF2System:
    """Thin wrapper around ``Gf2Engine`` for engine compatibility.

    The original ``GF2System`` used global variable indices (bitmasks over
    ``1 << j``).  This wrapper translates between the global indices and
    the engine's local indexing, plus provides ``copy()`` and the column
    index that ``layered.py`` expects.
    """

    __slots__ = ("_engine", "_pending", "_col", "_global_to_local", "_local_to_global")

    def __init__(self):
        self._engine = Gf2Engine()
        self._pending = []  # unit rows not yet drained
        self._col = {}  # global bit -> set of pivot keys
        self._global_to_local = {}
        self._local_to_global = []

    def copy(self):
        s = GF2System()
        s._engine = Gf2Engine()
        # Replay all rows into the copy
        for pivot, (mask, rhs) in self._engine.rows.items():
            # Rebuild local index from self._global_to_local
            s._engine.index = dict(self._global_to_local)
            s._engine.rev = list(self._local_to_global)
            s._engine.rows[pivot] = [mask, rhs]
        s._global_to_local = dict(self._global_to_local)
        s._local_to_global = list(self._local_to_global)
        s._col = {b: set(ps) for b, ps in self._col.items()}
        s._pending = list(self._pending)
        s._engine.contradiction = self._engine.contradiction
        return s

    def _ensure_global(self, var):
        if var not in self._global_to_local:
            pos = len(self._global_to_local)
            self._global_to_local[var] = pos
            self._local_to_global.append(var)
            self._engine._bit(var)  # sync engine

    def add_row(self, mask, rhs):
        """Insert a parity row; return newly created unit rows as (var, val)."""
        self._ensure_global(0)  # ensure at least one var
        # Extract set bits
        bits = list(bits_of(mask))
        local_mask = 0
        for v in bits:
            self._ensure_global(v)
            local_mask |= 1 << self._global_to_local[v]
        rhs &= 1
        # Reduce
        p = local_mask & (1 << len(self._engine.index)) - 1
        while local_mask:
            pivot = local_mask.bit_length() - 1
            row = self._engine.rows.get(pivot)
            if row is None:
                break
            local_mask ^= row[0]
            rhs ^= row[1]
        if local_mask == 0:
            if rhs:
                raise GF2Conflict()
            return []
        pivot = local_mask.bit_length() - 1
        units = []
        affected = self._col.get(pivot)
        if affected:
            for q in list(affected):
                qm, qr = self._engine.rows[q]
                nm, nr = qm ^ local_mask, qr ^ rhs
                self._engine.rows[q] = [nm, nr]
                self._col_toggle(q, local_mask)
                if nm & (nm - 1) == 0:
                    units.append((self._local_to_global[nm.bit_length() - 1], nr))
        self._engine.rows[pivot] = [local_mask, rhs]
        self._col_toggle(pivot, local_mask)
        if local_mask & (local_mask - 1) == 0:
            units.append((self._local_to_global[local_mask.bit_length() - 1], rhs))
        self._pending.extend(units)
        return units

    def _col_toggle(self, q, changed_mask):
        m = changed_mask
        while m:
            low = m & -m
            s = self._col.get(low)
            if s is None:
                self._col[low] = {q}
            elif q in s:
                s.discard(q)
                if not s:
                    del self._col[low]
            else:
                s.add(q)
            m ^= low

    def drain_units(self):
        out = self._pending
        self._pending = []
        return out

    def implies(self, mask, rhs):
        # reduce and check
        bits = list(bits_of(mask))
        local_mask = 0
        for v in bits:
            self._ensure_global(v)
            local_mask |= 1 << self._global_to_local[v]
        rhs &= 1
        while local_mask:
            pivot = local_mask.bit_length() - 1
            row = self._engine.rows.get(pivot)
            if row is None:
                break
            local_mask ^= row[0]
            rhs ^= row[1]
        return local_mask == 0 and rhs == 0

    def small_rows(self, max_support):
        out = []
        for pivot, (mask, rhs) in self._engine.rows.items():
            pc = bin(mask).count("1")
            if 2 <= pc <= max_support:
                # reconstruct global mask
                gmask = 0
                for bit_pos in range(mask.bit_length()):
                    if mask & (1 << bit_pos):
                        gmask |= 1 << self._local_to_global[bit_pos]
                out.append((gmask, rhs))
        return out

    def add_rows(self, rows):
        units = []
        for m, r in rows:
            units.extend(self.add_row(m, r))
        return units

    def units(self):
        return [
            (self._local_to_global[mask.bit_length() - 1], r)
            for mask, r in self._engine.rows.values()
            if mask & (mask - 1) == 0
        ]

    def rank(self):
        return len(self._engine.rows)


# ---------------------------------------------------------------------------
# Store A: lifted PB constraints
# ---------------------------------------------------------------------------

class PBConflict(Exception):
    pass


class PBRow:
    """One lifted pseudo-Boolean equality ``sum(coef_v * x_v) = rhs``.

    Interval-slack propagation: with S the contribution of assigned-true
    terms and [low, high] the value range of the unassigned terms, the row is
    infeasible iff ``rhs - S`` falls outside [low, high]; a term whose two
    feasibility intervals leave exactly one value forces its variable.
    """

    __slots__ = ("terms", "rhs")

    def __init__(self, terms: dict, rhs: int) -> None:
        self.terms = {v: c for v, c in terms.items() if c}
        self.rhs = rhs

    def propagate(self, assignments) -> tuple:
        terms = self.terms
        S = 0
        low = 0
        high = 0
        free = []
        for var, coef in terms.items():
            value = assignments.get(var)
            if value is None:
                free.append((var, coef))
                if coef > 0:
                    high += coef
                else:
                    low += coef
            elif value:
                S += coef
        R = self.rhs - S
        forced = {}
        while True:
            if R < low or R > high:
                return True, forced
            changed = False
            for i, (var, coef) in enumerate(free):
                if coef > 0:
                    lo_without = low
                    hi_without = high - coef
                else:
                    lo_without = low - coef
                    hi_without = high
                feas0 = lo_without <= R <= hi_without
                feas1 = (lo_without + coef) <= R <= (hi_without + coef)
                if not feas0 and not feas1:
                    return True, forced
                if feas0 and feas1:
                    continue
                value = feas1
                forced[var] = value
                free.pop(i)
                if coef > 0:
                    high -= coef
                else:
                    low -= coef
                if value:
                    S += coef
                    R = self.rhs - S
                changed = True
                break
            if not changed:
                return False, forced


class PBStore:
    """Thin wrapper: wraps ``PBRow`` + ``Gf2Engine`` in the old ``PBStore`` API.

    Maintains the lifted-adder + McCormick envelope + parity-with-sigma
    constraint types that the engine expects.  Internally delegates to
    ``PBRow`` objects (Store A) and a ``Gf2Engine`` (Store B).
    """

    __slots__ = ("constraints", "domains", "watch", "_gf2")

    def __init__(self):
        self.constraints = []
        self.domains = {}  # var -> (lo, hi)
        self.watch = {}  # var -> constraint indices
        self._gf2 = Gf2Engine()

    def copy(self):
        s = PBStore()
        s.constraints = list(self.constraints)
        s.domains = dict(self.domains)
        s.watch = {v: list(ix) for v, ix in self.watch.items()}
        s._gf2 = Gf2Engine()
        s._gf2.index = dict(self._gf2.index)
        s._gf2.rev = list(self._gf2.rev)
        s._gf2.rows = {k: list(v) for k, v in self._gf2.rows.items()}
        s._gf2.contradiction = self._gf2.contradiction
        return s

    def declare(self, var, lo=0, hi=1):
        self.domains.setdefault(var, (lo, hi))

    def domain(self, var):
        return self.domains.get(var, (0, 1))

    def fix(self, var, val):
        lo, hi = self.domain(var)
        if val < lo or val > hi:
            raise PBConflict(f"x{var}={val} outside [{lo},{hi}]")
        if lo == hi:
            return False
        self.domains[var] = (val, val)
        return True

    def add(self, coeffs, rhs, eq=False):
        items = tuple(sorted((v, c) for v, c in coeffs.items() if c != 0))
        if not items:
            if (rhs != 0) if eq else (rhs < 0):
                raise PBConflict("trivially infeasible constraint")
            return -1
        c = (items, rhs, eq)
        idx = len(self.constraints)
        self.constraints.append(c)
        for v, _ in items:
            self.declare(v)
            self.watch.setdefault(v, []).append(idx)
        return idx

    def add_ge(self, coeffs, rhs):
        return self.add({v: -c for v, c in coeffs.items()}, -rhs, eq=False)

    def add_lifted_adder(self, a_vars, b_vars, s_vars, overflow_var):
        coeffs = {}
        n = len(a_vars)
        for i in range(n):
            w = 1 << i
            coeffs[a_vars[i]] = coeffs.get(a_vars[i], 0) + w
            coeffs[b_vars[i]] = coeffs.get(b_vars[i], 0) + w
            coeffs[s_vars[i]] = coeffs.get(s_vars[i], 0) - w
        coeffs[overflow_var] = coeffs.get(overflow_var, 0) - (1 << n)
        return self.add(coeffs, 0, eq=True)

    def add_mccormick_and(self, a, b, z):
        self.add(({z: 1, a: -1},), 0)
        self.add(({z: 1, b: -1},), 0)
        self.add(({a: 1, b: 1, z: -1},), 1)

    def add_parity(self, vars_, rhs_bit, sigma):
        self.declare(sigma, 0, len(vars_) // 2)
        coeffs = {v: 1 for v in vars_}
        coeffs[sigma] = -2
        return self.add(coeffs, rhs_bit & 1, eq=True)

    def _propagate_le(self, constraint, changed):
        items, rhs, eq = constraint
        min_lhs = 0
        for v, cj in items:
            lo, hi = self.domain(v)
            min_lhs += cj * lo if cj > 0 else cj * hi
        slack = rhs - min_lhs
        if slack < 0:
            raise PBConflict(f"{items} <= {rhs}")
        for v, cj in items:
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

    def propagate(self, assignment):
        for v, val in assignment.items():
            if v in self.domains:
                self.fix(v, val)
        pending = set(range(len(self.constraints)))
        newly = []
        while pending:
            idx = pending.pop()
            c = self.constraints[idx]
            changed = set()
            self._propagate_le(c, changed)
            if c[2]:  # eq
                neg = (tuple((v, -cj) for v, cj in c[0]), -c[1], False)
                self._propagate_le(neg, changed)
            if changed:
                pending.add(idx)
            for v in changed:
                lo, hi = self.domains[v]
                if lo == hi and v not in assignment:
                    newly.append((v, lo))
                for j in self.watch.get(v, ()):
                    pending.add(j)
        seen = {}
        for v, val in newly:
            seen[v] = val
        return [(v, val) for v, val in seen.items() if self.domains[v][0] == self.domains[v][1]]

    def check(self, assignment):
        try:
            self.propagate(assignment)
        except PBConflict:
            return False
        for c in self.constraints:
            items, rhs, eq = c
            lo_sum = hi_sum = 0
            for v, cj in items:
                lo, hi = self.domain(v)
                lo_sum += cj * lo if cj > 0 else cj * hi
                hi_sum += cj * hi if cj > 0 else cj * lo
            if eq:
                if not (lo_sum <= rhs <= hi_sum):
                    return False
            elif lo_sum > rhs:
                return False
        return True


# ---------------------------------------------------------------------------
# Joint propagator: Gemini-notes "bidirectional propagation loop"
# ---------------------------------------------------------------------------

@dataclass
class LiftReport:
    """Report from one propagation round through both stores."""
    gf2_units: int = 0
    pb_units: int = 0
    pb_contra: bool = False
    gf2_contra: bool = False


class CarryLift:
    """Bundle: GF(2) parity engine + lifted adder PB rows (the Gemini hybrid).

    Propagates facts through both stores in a fixpoint loop.  Every derived
    value is entailed; ``forced`` contains only assignments not already in the
    caller's dict.

    Typical use::

        lift = CarryLift()
        lift.add_xor_gate(out, a, b)
        lift.add_lifted_adder(a, b, s, q)
        contra, forced = lift.propagate(assignments)
    """

    def __init__(self):
        self.gf2 = Gf2Engine()
        self.pb_rows = []
        self._row_watch = {}
        self._pb_full_scanned = False
        self.stats = {"pb_rows": 0, "gf2_rows": 0, "forced": 0}

    def add_xor_gate(self, out, a, b):
        if _lit_sign(out) and _lit_sign(a) and _lit_sign(b):
            rhs = (1 if a < 0 else 0) ^ (1 if b < 0 else 0) ^ (1 if out < 0 else 0)
            ok = self.gf2.add_parity((abs(a), abs(b), abs(out)), rhs)
            self.stats["gf2_rows"] = len(self.gf2.rows)
            return ok
        return True

    def add_xor3_gate(self, out, a, b, c):
        lits = (a, b, c, out)
        if all(_lit_sign(lit) for lit in lits):
            rhs = 0
            for lit in lits:
                if lit < 0:
                    rhs ^= 1
            ok = self.gf2.add_parity(tuple(abs(lit) for lit in lits), rhs)
            self.stats["gf2_rows"] = len(self.gf2.rows)
            return ok
        return True

    def add_pb_row(self, row):
        if row.terms:
            idx = len(self.pb_rows)
            self.pb_rows.append(row)
            for var in row.terms:
                self._row_watch.setdefault(var, set()).add(idx)
            self.stats["pb_rows"] = len(self.pb_rows)

    def add_lifted_adder(self, a_vars, b_vars, s_vars, overflow_var):
        """Build a PBRow from a lifted adder equality."""
        terms = {}
        n = len(a_vars)
        for i in range(n):
            w = 1 << i
            terms[a_vars[i]] = terms.get(a_vars[i], 0) + w
            terms[b_vars[i]] = terms.get(b_vars[i], 0) + w
            terms[s_vars[i]] = terms.get(s_vars[i], 0) - w
        terms[overflow_var] = terms.get(overflow_var, 0) - (1 << n)
        self.add_pb_row(PBRow(terms, 0))

    def add_mccormick_and(self, a, b, z):
        self.add_pb_row(PBRow({z: 1, a: -1}, 0))       # z <= a
        self.add_pb_row(PBRow({z: 1, b: -1}, 0))         # z <= b
        self.add_pb_row(PBRow({a: 1, b: 1, z: -1}, 1))   # a + b - z <= 1

    def propagate(self, assignments, dirty=None):
        """Joint fixpoint propagation; returns (contradiction, forced).

        GF(2) parity forcing and PB slack forcing feed each other (a parity
        can complete a lifted adder's slack argument and vice versa), so the
        sweep loops until no new assignment is derived.
        """
        forced = {}
        merged = dict(assignments)
        pending = set(dirty) if dirty is not None else None
        while True:
            contra, gf2_forced = self.gf2.propagate(merged)
            if contra:
                return True, forced
            new_count = 0
            for var, value in gf2_forced.items():
                if var not in merged:
                    merged[var] = value
                    forced[var] = value
                    new_count += 1
            if pending is None or not self._pb_full_scanned:
                row_ids = range(len(self.pb_rows))
                self._pb_full_scanned = True
            else:
                watched = set()
                for var in pending:
                    watched |= self._row_watch.get(var, set())
                row_ids = watched
            for idx in row_ids:
                contra, row_forced = self.pb_rows[idx].propagate(merged)
                if contra:
                    return True, forced
                for var, value in row_forced.items():
                    if var not in merged:
                        merged[var] = value
                        forced[var] = value
                        new_count += 1
            if not new_count:
                break
            pending = set(forced)
        self.stats["forced"] += len(forced)
        return False, forced

    def copy(self):
        """Shallow copy (both engines are independent)."""
        c = CarryLift()
        c.gf2 = self.gf2
        c.gf2.rows = {k: list(v) for k, v in self.gf2.rows.items()}
        c.gf2.index = dict(self.gf2.index)
        c.gf2.rev = list(self.gf2.rev)
        c.pb_rows = list(self.pb_rows)
        c._row_watch = {v: set(s) for v, s in self._row_watch.items()}
        c._pb_full_scanned = self._pb_full_scanned
        c.stats = dict(self.stats)
        return c


# ---------------------------------------------------------------------------
# helpers for building from gate records (from sword_opt/carry_lift.py)
# ---------------------------------------------------------------------------

def _lit_sign(lit):
    """Sign of a literal: +1 if positive, -1 if negative, 0 for constants."""
    if lit in (0, 1):
        return 0
    return 1 if lit > 0 else -1


def _add_lit_term(terms, lit, coef, const):
    """Add ``coef * value(lit)`` into terms/const (literal semantics)."""
    if lit == 0:
        return
    if lit == 1:
        const[0] += coef
        return
    if lit > 0:
        terms[lit] = terms.get(lit, 0) + coef
    else:
        var = -lit
        terms[var] = terms.get(var, 0) - coef
        const[0] += coef


def _fa_bit_equation(a, b, cin, s, cout, weight, terms, const):
    """Accumulate ``weight * (a + b + cin - s - 2*cout) = 0``."""
    _add_lit_term(terms, a, weight, const)
    _add_lit_term(terms, b, weight, const)
    _add_lit_term(terms, cin, weight, const)
    _add_lit_term(terms, s, -weight, const)
    _add_lit_term(terms, cout, -2 * weight, const)


def build_adder_rows(fa_records):
    """Chain full-adder records into lifted Z/2^n PB rows."""
    records = list(fa_records)
    by_cout = {}
    for idx, (cout, _) in enumerate(records):
        by_cout.setdefault(cout, idx)
    pred = {}
    succ = {}
    for idx, (cout, (a, b, c, _s)) in enumerate(records):
        for lit in (a, b, c):
            prev = by_cout.get(lit)
            if prev is not None and prev != idx:
                pred[idx] = prev
                succ.setdefault(prev, idx)
                break
    used = [False] * len(records)
    rows = []
    for start in range(len(records)):
        if used[start]:
            continue
        head = start
        seen = {start}
        while pred.get(head) is not None and not used[pred[head]] and pred[head] not in seen:
            head = pred[head]
            seen.add(head)
        terms = {}
        const = [0]
        weight = 1
        idx = head
        while True:
            cout, (a, b, c, s) = records[idx]
            _fa_bit_equation(a, b, c, s, cout, weight, terms, const)
            used[idx] = True
            weight <<= 1
            nxt = succ.get(idx)
            if nxt is None or used[nxt]:
                break
            idx = nxt
        rows.append(PBRow(terms, -const[0]))
    return rows


def pair_full_adders(gates):
    """Pair xor3/maj gates with identical signed input multisets into FAs."""
    xor3 = {}
    maj = {}
    xor2 = {}
    and2 = {}
    remaining = []
    for kind, out, inputs in gates:
        if kind == "xor3" and len(inputs) == 3:
            xor3[frozenset(inputs)] = out
        elif kind == "maj" and len(inputs) == 3:
            maj[frozenset(inputs)] = out
        elif kind == "xor" and len(inputs) == 2:
            xor2[frozenset(inputs)] = out
        elif kind == "and" and len(inputs) == 2:
            and2[frozenset(inputs)] = out
        else:
            remaining.append((kind, out, inputs))
    fa_records = []
    for key, s in xor3.items():
        co = maj.get(key)
        if co is None:
            remaining.append(("xor3", s, tuple(key)))
            continue
        a, b, c = tuple(key)
        fa_records.append((co, (a, b, c, s)))
    for key, s in xor2.items():
        co = and2.get(key)
        if co is None:
            remaining.append(("xor", s, tuple(key)))
            continue
        a, b = tuple(key)
        fa_records.append((co, (a, b, 0, s)))
    return fa_records, remaining


class LiftedAdderChain:
    """Build ``PBRow`` objects from full-adder gate records.

    ``fa_records`` yields ``(cout, (a, b, c, s))`` per bit with bit equation
    ``a + b + c = s + 2*cout`` over literal values.  Records are chained by
    matching one record's carry-in to another record's ``cout`` literal;
    every maximal chain becomes one ``PBRow``.
    """

    @staticmethod
    def from_gate_records(gates, gf2_budget=None):
        lift = CarryLift()
        records = list(gates)
        fa_records = [
            (out, inputs) for kind, out, inputs in records if kind == "fa"
        ]
        fa_from_pairs, remaining = pair_full_adders(
            (kind, out, inputs) for kind, out, inputs in records if kind != "fa"
        )
        fa_records.extend(fa_from_pairs)
        for row in build_adder_rows(fa_records):
            lift.add_pb_row(row)
        admitted = 0
        for kind, out, inputs in remaining:
            if gf2_budget is not None and admitted >= gf2_budget:
                break
            if kind == "xor" and len(inputs) == 2:
                if lift.add_xor_gate(out, inputs[0], inputs[1]):
                    admitted += 1
            elif kind == "xor3" and len(inputs) == 3:
                if lift.add_xor3_gate(out, inputs[0], inputs[1], inputs[2]):
                    admitted += 1
        return lift
