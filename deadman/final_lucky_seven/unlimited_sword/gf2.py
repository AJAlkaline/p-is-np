"""Store B: incremental, bit-parallel Gaussian elimination over F_2.

Rows are Python integers used as bitsets (variable ``j`` <-> bit ``1 << j``),
so a single XOR of two ints eliminates a whole row at machine-word speed
(Python big ints are internally word-parallel).

The system is kept in *fully reduced* row echelon form: every pivot bit
appears in exactly one row.  That makes reduction of a new row terminate in
at most ``popcount(row)`` XORs and makes unit extraction trivial.

This module re-exports the consolidated engine classes from ``carry_lift``
and adds the bit-parallel ``GF2System`` wrapper (Store B, GF(2) parity store).
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from .carry_lift import Gf2Engine
from .carry_lift import GF2Conflict
from .carry_lift import affine_relations


def bits_of(mask):
    """Return variable indices from a bitmask as a list, least-significant first."""
    out = []
    while mask:
        low = mask & -mask
        out.append(low.bit_length() - 1)
        mask ^= low
    return out

__all__ = [
    "GF2Conflict",
    "Gf2Engine",
    "GF2System",
    "affine_relations",
    "bits_of",
]


class GF2System:
    """Bit-parallel GF(2) system using Python big-ints as bitsets.

    This is the *performance* engine: every row is a Python ``int`` whose
    set bits are the variables in the parity.  A single ``^=`` operation
    eliminates a row at C speed.

    ``Gf2Engine`` (from ``carry_lift``) uses *local* variable indices, which
    breaks the bit-parallel contract expected by ``engine.py`` and
    ``layered.py``.  This wrapper translates between global bitmasks and
    local indices, plus implements the copy / drain / small_rows API.
    """

    __slots__ = ("_engine", "_pending", "_col", "_global_to_local", "_local_to_global")

    def __init__(self):
        self._engine = Gf2Engine()
        self._pending = []  # unit rows not yet drained
        self._col = {}  # global bit (1<<j) -> set of pivot keys
        self._global_to_local = {}
        self._local_to_global = []

    def copy(self) -> "GF2System":
        s = GF2System()
        s._engine = Gf2Engine()
        s._engine.index = dict(self._global_to_local)
        s._engine.rev = list(self._local_to_global)
        for k, (mask, rhs) in self._engine.rows.items():
            s._engine.rows[k] = [mask, rhs]
        s._engine.contradiction = self._engine.contradiction
        s._global_to_local = dict(self._global_to_local)
        s._local_to_global = list(self._local_to_global)
        s._col = {b: set(ps) for b, ps in self._col.items()}
        s._pending = list(self._pending)
        return s

    def drain_units(self) -> List[Tuple[int, int]]:
        out = self._pending
        self._pending = []
        return out

    def __len__(self) -> int:
        return len(self._engine.rows)

    def _col_toggle(self, q: int, changed_mask: int) -> None:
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

    def _ensure_global(self, var):
        if var not in self._global_to_local:
            pos = len(self._global_to_local)
            self._global_to_local[var] = pos
            self._local_to_global.append(var)
            self._engine._bit(var)

    def add_row(self, mask: int, rhs: int) -> List[Tuple[int, int]]:
        self._ensure_global(0)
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

    def add_rows(self, rows: Iterable[Tuple[int, int]]) -> List[Tuple[int, int]]:
        units = []
        for m, r in rows:
            units.extend(self.add_row(m, r))
        return units

    def units(self) -> List[Tuple[int, int]]:
        return [
            (self._local_to_global[mask.bit_length() - 1], r)
            for mask, r in self._engine.rows.values()
            if mask & (mask - 1) == 0
        ]

    def small_rows(self, max_support: int) -> List[Tuple[int, int]]:
        out = []
        for mask, rhs in self._engine.rows.values():
            pc = bin(mask).count("1")
            if 2 <= pc <= max_support:
                gmask = 0
                for bit_pos in range(mask.bit_length()):
                    if mask & (1 << bit_pos):
                        gmask |= 1 << self._local_to_global[bit_pos]
                out.append((gmask, rhs))
        return out

    def rank(self) -> int:
        return len(self._engine.rows)

    def implies(self, mask: int, rhs: int) -> bool:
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
