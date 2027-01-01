import random

import pytest

from unlimited_sword import Circuit, UnlimitedSword


def arx_round(n, y, z, out, mixer):
    c = Circuit()
    x = c.new_word(n, "x")
    yw = c.const_word(y, n, "y")
    zw = c.const_word(z, n, "z")
    s = c.add_mod(x, yw, "s")
    r = Circuit.rotl(s, 1)
    o = c.xor(r, zw, "out") if mixer == "xor" else c.and_(r, zw, "out")
    c.fix(o, out)
    c.decision_order = list(x)
    return c, x


def reference(n, x, y, z, mixer):
    s = (x + y) % (1 << n)
    r = ((s << 1) | (s >> (n - 1))) & ((1 << n) - 1)
    return (r ^ z) if mixer == "xor" else (r & z)


def test_design_note_4bit_xor_instance():
    c, x = arx_round(4, 6, 5, 3, "xor")
    eng = UnlimitedSword(c)
    sols = [Circuit.value(x, s) for s in eng.solutions()]
    assert sols == [13]
    # the whole thing is resolved by propagation alone (Hensel ladder)
    st = UnlimitedSword(c).propagate_only()
    assert st is not None and all(v in st.assignment for v in x)
    assert eng.stats["decisions"] == 0


def test_design_note_4bit_and_instance_all_solutions():
    c, x = arx_round(4, 6, 5, 4, "and")
    eng = UnlimitedSword(c)
    sols = sorted(Circuit.value(x, s) for s in eng.solutions())
    assert sols == [0, 1, 12, 13]


@pytest.mark.parametrize("mixer", ["xor", "and"])
@pytest.mark.parametrize("n", [4, 8, 16])
@pytest.mark.parametrize("seed", range(3))
def test_random_instances_match_brute_force(mixer, n, seed):
    rng = random.Random(seed * 1000 + n)
    x0, y, z = (rng.getrandbits(n) for _ in range(3))
    out = reference(n, x0, y, z, mixer)
    c, x = arx_round(n, y, z, out, mixer)
    eng = UnlimitedSword(c)
    sols = sorted(Circuit.value(x, s) for s in eng.solutions())
    if n <= 8:
        expected = sorted(v for v in range(1 << n) if reference(n, v, y, z, mixer) == out)
        assert sols == expected
    else:
        assert x0 in sols
        for v in sols:
            assert reference(n, v, y, z, mixer) == out
        assert len(sols) == 1 << (n - bin(z).count("1")) if mixer == "and" else len(sols) == 1


def test_32bit_xor_round_is_propagation_only():
    rng = random.Random(42)
    n = 32
    x0, y, z = (rng.getrandbits(n) for _ in range(3))
    c, x = arx_round(n, y, z, reference(n, x0, y, z, "xor"), "xor")
    eng = UnlimitedSword(c)
    sol = eng.solve()
    assert Circuit.value(x, sol) == x0
    assert eng.stats["decisions"] == 0


def test_two_unknown_operands_and_gate_chain():
    """x and y both unknown, constrained by x+y and x&y -> brute-force check."""
    n = 5
    rng = random.Random(3)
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
        (u, v) for u in range(1 << n) for v in range(1 << n)
        if (u + v) % (1 << n) == (x0 + y0) % (1 << n) and (u & v) == (x0 & y0)
    )
    assert sols == expected


def test_infeasible_instance():
    c = Circuit()
    x = c.new_word(3, "x")
    yw = c.const_word(1, 3, "y")
    s = c.add_mod(x, yw, "s")
    a = c.and_(x, s, "a")
    # x & (x+1) == 7 is impossible (x and x+1 never share all bits)
    c.fix(a, 7)
    assert UnlimitedSword(c).solve() is None


def test_lattice_disabled_gives_same_answers():
    c, x = arx_round(8, 0x5A, 0x3C, reference(8, 0xC3, 0x5A, 0x3C, "and"), "and")
    a = sorted(Circuit.value(x, s) for s in UnlimitedSword(c, use_lattice=True).solutions())
    b = sorted(Circuit.value(x, s) for s in UnlimitedSword(c, use_lattice=False).solutions())
    assert a == b
