"""carry_lift: word-level carry engines (the Gemini-notes program, as code).

Two *sound, polynomial* engines that operate on gate/adder structure instead
of the raw clause set.  Both only ever derive ENTAILED facts -- contradictions
or forced assignments -- never decisions, so they can be dropped into any
solver loop without affecting soundness.

1.  ``Gf2Engine`` -- incremental Gaussian elimination (RREF) over GF(2) for
    XOR / XOR3 gate parities.  This is the notes' "hybrid PB + F2 engine":
    parity consequences propagate through unassigned intermediates, which
    table-based gate propagation cannot do
    (x xor y = o1, y xor z = o2  =>  o1 xor o2 = x xor z).

2.  ``PBRow`` -- one lifted Z/2^n adder equality per maximal full-adder
    chain, propagated by interval-slack forcing.  This is the notes'
    "Witt / 2-adic lift": instead of n coupled quadratic carry equations
    with n-1 carry variables, a chain

        (a_i, b_i, c_i) -> (s_i, c_{i+1}),  i = 0..k-1

    is summed with positional weights 2**i into ONE linear equality

        sum_i 2^i (a_i + b_i - s_i) + c_0 - 2^k c_k = 0

    over the binary bit variables (literal signs folded into a constant).
    Internal carries cancel algebraically when chained.  Interval-slack
    propagation on this single row forces bits from the most significant
    end: once every other term's value range is known, a coefficient
    2**i larger than the remaining slack fixes bit i.  No carry variables,
    no branching -- the exact mechanism the notes describe for collapsing
    carry chains.

Typical use::

    lift = CarryLift.from_gate_records(gate_records)
    contra, forced = lift.propagate(assignments)

``from_gate_records`` accepts the same ``(kind, out, inputs)`` records the
streaming builder already collects (``xor``, ``xor3``, ``maj`` and explicit
``fa`` records of the form ``("fa", cout, (a, b, cin, s))``), pairs xor3/maj
gates into full adders by identical signed input multisets, and chains
adders by matching cout -> cin literals.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from typing import Iterable, Mapping

Assignment = Mapping[int, bool]


def _lit_sign(lit: int) -> int:
    """Sign of a literal: +1 if positive, -1 if negative, 0 for constants."""
    if lit in (0, 1):
        return 0
    return 1 if lit > 0 else -1


class Gf2Engine:
    """Incremental RREF over GF(2) with a compact local variable indexing.

    Rows are ``(mask, rhs)`` pairs over local bit positions; the engine keeps
    the basis in reduced row echelon form so propagation under a partial
    assignment is a handful of big-int operations per row.
    """

    __slots__ = ("index", "rev", "rows", "contradiction")

    def __init__(self) -> None:
        self.index: dict[int, int] = {}
        self.rev: list[int] = []  # local bit position -> variable
        self.rows: dict[int, list[int]] = {}  # pivot bit -> [mask, rhs]
        self.contradiction = False

    def _bit(self, var: int) -> int:
        pos = self.index.get(var)
        if pos is None:
            pos = len(self.index)
            self.index[var] = pos
            self.rev.append(var)
        return pos

    def add_parity(self, variables: Iterable[int], rhs: int) -> bool:
        """Add ``xor(variables) = rhs``.  Returns False on contradiction."""
        mask = 0
        for var in variables:
            mask ^= 1 << self._bit(var)
        rhs &= 1
        # reduce by existing basis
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
        # eliminate the new pivot from every other row (keeps RREF)
        for other_pivot, row in self.rows.items():
            if row[0] >> pivot & 1:
                row[0] ^= mask
                row[1] ^= rhs
        self.rows[pivot] = [mask, rhs]
        return True

    def propagate(self, assignments: Assignment) -> tuple[bool, dict[int, bool]]:
        """Return (contradiction, forced) under a partial assignment.

        Substitutes the assignment into every row and RE-PIVOTS the reduced
        system (RREF), because substituting pinned outputs can expose unit
        rows only under new pivots (e.g. pinned xor-gate outputs leave a
        full-rank system over the remaining variables).  Loops to a fixpoint
        so freshly forced variables cascade within one call.
        """
        if self.contradiction:
            return True, {}
        forced: dict[int, bool] = {}
        index = self.index
        known: dict[int, bool] = {v: val for v, val in assignments.items()
                                  if v in index}
        while True:
            assigned_mask = 0
            true_mask = 0
            for var, value in known.items():
                pos = index[var]
                assigned_mask |= 1 << pos
                if value:
                    true_mask |= 1 << pos
            basis: dict[int, list[int]] = {}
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


class PBRow:
    """One lifted pseudo-Boolean equality ``sum(coef_v * x_v) = rhs``.

    Interval-slack propagation: with S the contribution of assigned-true
    terms and [low, high] the value range of the unassigned terms, the row is
    infeasible iff ``rhs - S`` falls outside [low, high]; a term whose two
    feasibility intervals leave exactly one value forces its variable.
    """

    __slots__ = ("terms", "rhs")

    def __init__(self, terms: dict[int, int], rhs: int) -> None:
        self.terms = {v: c for v, c in terms.items() if c}
        self.rhs = rhs

    def propagate(self, assignments: Assignment) -> tuple[bool, dict[int, bool]]:
        terms = self.terms
        S = 0
        low = 0
        high = 0
        free: list[tuple[int, int]] = []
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
        forced: dict[int, bool] = {}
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


def _add_lit_term(terms: dict[int, int], lit: int, coef: int, const: list[int]) -> None:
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


def _fa_bit_equation(
    a: int, b: int, cin: int, s: int, cout: int, weight: int,
    terms: dict[int, int], const: list[int],
) -> None:
    """Accumulate ``weight * (a + b + cin - s - 2*cout) = 0``."""
    _add_lit_term(terms, a, weight, const)
    _add_lit_term(terms, b, weight, const)
    _add_lit_term(terms, cin, weight, const)
    _add_lit_term(terms, s, -weight, const)
    _add_lit_term(terms, cout, -2 * weight, const)


def build_adder_rows(
    fa_records: Iterable[tuple[int, tuple[int, int, int, int]]],
) -> list[PBRow]:
    """Chain full-adder records into lifted Z/2^n PB rows.

    `fa_records` yields ``(cout, (a, b, c, s))`` per bit with bit equation
    ``a + b + c = s + 2*cout`` over literal values.  Records are chained by
    matching one record's carry-in (any of its three inputs) to another
    record's ``cout`` literal; every maximal chain becomes one ``PBRow``.
    Chained carry literals cancel automatically in the coefficient sum
    (``+2^i`` as carry-in against ``-2^i`` as the previous carry-out).

    Soundness note: every emitted row is a positive linear combination of
    per-bit equalities that hold in every satisfying assignment, so rows are
    valid consequences regardless of chaining choices -- chaining only
    affects strength (how many internal carries cancel), never soundness.
    """
    records = list(fa_records)
    by_cout: dict[int, int] = {}
    for idx, (cout, _inputs) in enumerate(records):
        by_cout.setdefault(cout, idx)
    # predecessor link: record whose cout feeds one of this record's inputs
    pred: dict[int, int] = {}
    succ: dict[int, int] = {}
    for idx, (cout, (a, b, c, _s)) in enumerate(records):
        for lit in (a, b, c):
            prev = by_cout.get(lit)
            if prev is not None and prev != idx:
                pred[idx] = prev
                succ.setdefault(prev, idx)
                break
    used = [False] * len(records)
    rows: list[PBRow] = []
    for start in range(len(records)):
        if used[start]:
            continue
        # walk back to the chain head (cycle-safe)
        head = start
        seen = {start}
        while pred.get(head) is not None and not used[pred[head]] and pred[head] not in seen:
            head = pred[head]
            seen.add(head)
        # walk forward, accumulating the weighted equality
        terms: dict[int, int] = {}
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


def pair_full_adders(
    gates: Iterable[tuple[str, int, tuple[int, ...]]],
) -> tuple[list[tuple[int, tuple[int, int, int, int]]], list[tuple[str, int, tuple[int, ...]]]]:
    """Pair xor3/maj gates with identical signed input multisets into FAs.

    Returns ``(fa_records, remaining_gates)`` where each FA record is
    ``(cout, (a, b, cin, s))`` with ``s`` the xor3 output and ``cout`` the
    maj output.  For signed literals the value identity
    ``va + vb + vc = vs + 2 * vco`` holds for the literal *values*, which is
    exactly what the PB row encodes.
    """
    xor3: dict[frozenset[int], int] = {}
    maj: dict[frozenset[int], int] = {}
    xor2: dict[frozenset[int], int] = {}
    and2: dict[frozenset[int], int] = {}
    remaining: list[tuple[str, int, tuple[int, ...]]] = []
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
    fa_records: list[tuple[int, tuple[int, int, int, int]]] = []
    for key, s in xor3.items():
        co = maj.get(key)
        if co is None:
            remaining.append(("xor3", s, tuple(key)))
            continue
        a, b, c = tuple(key)
        fa_records.append((co, (a, b, c, s)))
    # half adders (xor + and on the same two inputs) are full adders with a
    # constant-0 carry-in -- without them a chain whose LSB is a half adder
    # loses the low end and slack propagation stalls on the orphan carry.
    for key, s in xor2.items():
        co = and2.get(key)
        if co is None:
            remaining.append(("xor", s, tuple(key)))
            continue
        a, b = tuple(key)
        fa_records.append((co, (a, b, 0, s)))
    return fa_records, remaining


class CarryLift:
    """Bundle: GF(2) parity engine + lifted adder PB rows."""

    def __init__(self) -> None:
        self.gf2 = Gf2Engine()
        self.pb_rows: list[PBRow] = []
        self._row_watch: dict[int, set[int]] = {}
        self._pb_full_scanned = False
        self.stats = {"pb_rows": 0, "gf2_rows": 0, "forced": 0}

    def add_xor_gate(self, out: int, a: int, b: int) -> bool:
        if _lit_sign(out) and _lit_sign(a) and _lit_sign(b):
            rhs = (1 if a < 0 else 0) ^ (1 if b < 0 else 0) ^ (1 if out < 0 else 0)
            ok = self.gf2.add_parity((abs(a), abs(b), abs(out)), rhs)
            self.stats["gf2_rows"] = len(self.gf2.rows)
            return ok
        return True

    def add_xor3_gate(self, out: int, a: int, b: int, c: int) -> bool:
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

    def add_pb_row(self, row: PBRow) -> None:
        if row.terms:
            idx = len(self.pb_rows)
            self.pb_rows.append(row)
            for var in row.terms:
                self._row_watch.setdefault(var, set()).add(idx)
            self.stats["pb_rows"] = len(self.pb_rows)

    @classmethod
    def from_gate_records(
        cls,
        gates: Iterable[tuple[str, int, tuple[int, ...]]],
        *,
        gf2_budget: int | None = None,
    ) -> "CarryLift":
        """Build from recorded gates.

        ``gf2_budget`` caps how many xor/xor3 parities are admitted to the
        GF(2) engine (adder-chain PB rows are always all built).  Facts from
        ANY subset of gates remain entailed, so truncation costs strength,
        never soundness.
        """
        lift = cls()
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

    def propagate(
        self,
        assignments: Assignment,
        dirty: Iterable[int] | None = None,
    ) -> tuple[bool, dict[int, bool]]:
        """Joint fixpoint propagation; returns (contradiction, forced).

        GF(2) parity forcing and PB slack forcing feed each other (a parity
        can complete a lifted adder's slack argument and vice versa), so the
        sweep loops until no new assignment is derived.  Every derived value
        is entailed; ``forced`` contains only assignments not already present
        in the caller's dict.

        ``dirty`` is an incremental hint: the set of variables whose
        assignment changed since the last call.  PB rows not watching a dirty
        (or newly forced) variable cannot derive anything new and are
        skipped; the first call always scans all rows once.
        """
        forced: dict[int, bool] = {}
        merged = dict(assignments)
        pending: set[int] | None = set(dirty) if dirty is not None else None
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
                row_ids: Iterable[int] = range(len(self.pb_rows))
                self._pb_full_scanned = True
            else:
                watched: set[int] = set()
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
