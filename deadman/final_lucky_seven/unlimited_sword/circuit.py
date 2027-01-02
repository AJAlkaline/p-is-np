"""Gate-level circuit builder producing the three constraint views used by
the hybrid engine:

* ``equations``  -- integer polynomial congruences ``P(y) = 0 (mod 2^e)``
                    (lifted adders, AND gates) for the Hensel ladder and the
                    local Coppersmith resolver;
* ``f2_rows``    -- pure XOR / NOT relations for Store B;
* ``pb_adders`` / ``pb_ands`` -- the same adders and ANDs for Store A.

Words are lists of variable ids, least-significant bit first.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from .poly import Poly

Word = List[int]


class Circuit:
    def __init__(self):
        self.nvars = 0
        self.names: Dict[int, str] = {}
        self.fixed: Dict[int, int] = {}
        # (poly, mod_exp, tag): poly == 0 (mod 2**mod_exp)
        self.equations: List[Tuple[Poly, int, str]] = []
        self.f2_rows: List[Tuple[int, int]] = []
        self.pb_adders: List[Tuple[Word, Word, Word, int]] = []
        self.pb_ands: List[Tuple[int, int, int]] = []
        self.decision_order: Optional[List[int]] = None

    # -- variables --------------------------------------------------------
    def new_var(self, name: str | None = None) -> int:
        v = self.nvars
        self.nvars += 1
        if name:
            self.names[v] = name
        return v

    def new_word(self, n: int, name: str = "w") -> Word:
        return [self.new_var(f"{name}[{i}]") for i in range(n)]

    def const_word(self, value: int, n: int, name: str = "c") -> Word:
        w = self.new_word(n, name)
        self.fix(w, value)
        return w

    def fix_bit(self, var: int, val: int) -> None:
        self.fixed[var] = val & 1

    def fix(self, bits: Sequence[int], value: int) -> None:
        for i, v in enumerate(bits):
            self.fix_bit(v, (value >> i) & 1)

    # -- gates ------------------------------------------------------------
    def add_mod(self, a: Word, b: Word, name: str = "s") -> Word:
        """s = (a + b) mod 2^n via one lifted integer equation (no carries)."""
        n = len(a)
        assert len(b) == n
        s = self.new_word(n, name)
        q = self.new_var(f"{name}.carry_out")
        p = Poly.const(0)
        for i in range(n):
            w = 1 << i
            p = p + (Poly.var(a[i]) + Poly.var(b[i]) - Poly.var(s[i])) * w
        p = p - Poly.var(q) * (1 << n)
        # |p| < 2^(n+1), so congruence mod 2^(n+2) is equivalent to equality.
        self.equations.append((p, n + 2, f"adder:{name}"))
        self.pb_adders.append((list(a), list(b), list(s), q))
        return s

    def xor(self, a: Word, b: Word, name: str = "x") -> Word:
        c = self.new_word(len(a), name)
        for ai, bi, ci in zip(a, b, c):
            self.f2_rows.append(((1 << ai) ^ (1 << bi) ^ (1 << ci), 0))
        return c

    def not_(self, a: Word, name: str = "n") -> Word:
        c = self.new_word(len(a), name)
        for ai, ci in zip(a, c):
            self.f2_rows.append(((1 << ai) | (1 << ci), 1))
        return c

    def and_(self, a: Word, b: Word, name: str = "z") -> Word:
        c = self.new_word(len(a), name)
        for ai, bi, ci in zip(a, b, c):
            if ai == bi:
                self.f2_rows.append(((1 << ai) | (1 << ci), 0))
                continue
            p = Poly.var(ci) - Poly.var(ai) * Poly.var(bi)
            # z - ab in {-1,0,1}: congruence mod 2 is equality.
            self.equations.append((p, 1, f"and:{name}"))
            self.pb_ands.append((ai, bi, ci))
        return c

    @staticmethod
    def rotl(bits: Word, k: int) -> Word:
        n = len(bits)
        k %= n
        return bits[n - k:] + bits[: n - k]

    @staticmethod
    def rotr(bits: Word, k: int) -> Word:
        return Circuit.rotl(bits, len(bits) - (k % len(bits)))

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def value(bits: Word, assignment: Dict[int, int]) -> int:
        return sum(assignment[v] << i for i, v in enumerate(bits))

    def name(self, v: int) -> str:
        return self.names.get(v, f"v{v}")
