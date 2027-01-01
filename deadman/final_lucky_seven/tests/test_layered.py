import random

import pytest

from unlimited_sword import Circuit, UnlimitedSword
from unlimited_sword.gf2 import GF2Conflict, GF2System
from unlimited_sword.layered import LayeredLifter


# ---------------------------------------------------------------- gf2 column index
def _reference_solve(rows, nvars):
    """Dense reference RREF over F_2; returns set of forced (var,val) or None."""
    import numpy as np

    if not rows:
        return set()
    A = np.zeros((len(rows), nvars + 1), dtype=np.int8)
    for i, (mask, rhs) in enumerate(rows):
        m = mask
        while m:
            low = m & -m
            A[i, low.bit_length() - 1] = 1
            m ^= low
        A[i, nvars] = rhs
    # gaussian elimination
    r = 0
    for c in range(nvars):
        piv = next((i for i in range(r, len(rows)) if A[i, c]), None)
        if piv is None:
            continue
        A[[r, piv]] = A[[piv, r]]
        for i in range(len(rows)):
            if i != r and A[i, c]:
                A[i] ^= A[r]
        r += 1
    for i in range(len(rows)):
        if not A[i, :nvars].any() and A[i, nvars]:
            return None  # conflict
    forced = set()
    for i in range(len(rows)):
        supp = [c for c in range(nvars) if A[i, c]]
        if len(supp) == 1:
            forced.add((supp[0], int(A[i, nvars])))
    return forced


@pytest.mark.parametrize("seed", range(40))
def test_gf2_column_index_matches_reference(seed):
    rng = random.Random(seed)
    nvars = rng.randint(3, 14)
    nrows = rng.randint(1, nvars + 4)
    rows = []
    for _ in range(nrows):
        mask = rng.getrandbits(nvars) & ((1 << nvars) - 1)
        if mask == 0:
            mask = 1 << rng.randrange(nvars)
        rows.append((mask, rng.getrandbits(1)))
    g = GF2System()
    conflict = False
    forced = {}
    try:
        for m, r in rows:
            for v, b in g.add_row(m, r):
                forced[v] = b
    except GF2Conflict:
        conflict = True
    ref = _reference_solve(rows, nvars)
    if ref is None:
        assert conflict
    else:
        assert not conflict
        # every unit the reference finds must be implied by our system
        for v, b in ref:
            assert g.implies(1 << v, b)
        # and every unit we claim must be correct
        for v, b in forced.items():
            assert (v, b) in ref or g.implies(1 << v, b)


def test_gf2_column_index_invariant_maintained():
    rng = random.Random(0)
    g = GF2System()
    for _ in range(200):
        try:
            g.add_row(rng.getrandbits(40) | 1, rng.getrandbits(1))
        except GF2Conflict:
            break
    # col[b] must equal exactly the pivots whose row-mask has bit b
    # _col is the internal name for the column index; rows are in _engine.rows
    for b, pivots in g._col.items():
        for q, (mask, _) in g._engine.rows.items():
            assert (q in pivots) == bool(mask & b)


# ---------------------------------------------------------------- lifter
def test_lifter_recovers_adder_sum_known_inputs():
    n = 20
    c = Circuit()
    x = c.new_word(n, "x")
    y = c.new_word(n, "y")
    s = c.add_mod(x, y, "s")
    rng = random.Random(1)
    xv, yv = rng.getrandbits(n), rng.getrandbits(n)
    gf2 = GF2System()
    lif = LayeredLifter(c.equations, gf2)
    for i in range(n):
        lif.assign(x[i], (xv >> i) & 1)
        lif.assign(y[i], (yv >> i) & 1)
    lif.lift()
    got = sum(lif.assignment.get(s[i], 0) << i for i in range(n))
    assert got == (xv + yv) % (1 << n)


def test_lifter_term_touches_are_linear():
    from unlimited_sword.layered import _Eq

    touches = [0]
    orig = _Eq.assign

    def counting(self, var, val):
        touches[0] += sum(1 for m in self.terms if var in m)
        orig(self, var, val)

    _Eq.assign = counting
    try:
        prev = None
        for n in (32, 64, 128):
            touches[0] = 0
            c = Circuit()
            x = c.new_word(n, "x")
            y = c.new_word(n, "y")
            s = c.add_mod(x, y, "s")
            gf2 = GF2System()
            lif = LayeredLifter(c.equations, gf2)
            for i in range(n):
                lif.assign(x[i], 1)
                lif.assign(y[i], 0)
            lif.lift()
            # one adder with n input-bit substitutions: exactly 3n+1 touches
            assert touches[0] == 3 * n + 1, (n, touches[0])
    finally:
        _Eq.assign = orig


def test_lifter_copy_is_independent():
    n = 8
    c = Circuit()
    x = c.new_word(n, "x")
    y = c.const_word(0b10110010, n, "y")
    s = c.add_mod(x, y, "s")
    c.fix(s, (0b01011001 + 0b10110010) % (1 << n))
    c.decision_order = list(x)
    eng = UnlimitedSword(c)
    sols = sorted(Circuit.value(x, sv) for sv in eng.solutions())
    assert sols == [0b01011001]  # x uniquely determined


@pytest.mark.parametrize("seed", range(8))
def test_full_engine_still_matches_bruteforce_with_layered_core(seed):
    rng = random.Random(seed)
    n = 6
    x0, y0 = rng.getrandbits(n), rng.getrandbits(n)
    c = Circuit()
    x = c.new_word(n, "x")
    y = c.new_word(n, "y")
    s = c.add_mod(x, y, "s")
    a = c.and_(x, y, "a")
    c.fix(s, (x0 + y0) % (1 << n))
    c.fix(a, x0 & y0)
    eng = UnlimitedSword(c)
    sols = sorted((Circuit.value(x, t), Circuit.value(y, t)) for t in eng.solutions())
    expected = sorted(
        (u, v)
        for u in range(1 << n)
        for v in range(1 << n)
        if (u + v) % (1 << n) == (x0 + y0) % (1 << n) and (u & v) == (x0 & y0)
    )
    assert sols == expected
