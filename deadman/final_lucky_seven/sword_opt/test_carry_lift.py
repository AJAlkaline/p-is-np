"""Validation for carry_lift: lifted Z/2^n adder rows + GF(2) parity engine.

The headline property (from the Gemini notes): an n-bit adder whose inputs
are known except one operand collapses to a single linear lifted equality,
and interval-slack propagation forces every unknown bit with NO branching.
"""
from __future__ import annotations

import itertools
import random
import sys

sys.dont_write_bytecode = True

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from carry_lift import (
    CarryLift,
    Gf2Engine,
    PBRow,
    build_adder_rows,
    pair_full_adders,
)


def make_rca_fa_records(n, base=2):
    """Fresh variable ids for an n-bit ripple-carry adder.

    Returns (records, a_bits, b_bits, s_bits, cout).  records are
    (cout, (a, b, cin, s)) per bit with explicit carry variables.
    """
    a_bits = list(range(base, base + n))
    b_bits = list(range(base + n, base + 2 * n))
    s_bits = list(range(base + 2 * n, base + 3 * n))
    c_bits = list(range(base + 3 * n, base + 3 * n + n + 1))  # c_bits[0]=cin
    records = []
    for i in range(n):
        records.append(
            (c_bits[i + 1], (a_bits[i], b_bits[i], c_bits[i], s_bits[i]))
        )
    return records, a_bits, b_bits, s_bits, c_bits


def test_rca_forces_all_bits_without_search():
    for n in (4, 8, 16):
        records, a_bits, b_bits, s_bits, c_bits = make_rca_fa_records(n)
        rows = build_adder_rows(records)
        assert len(rows) == 1, (n, len(rows))  # one chain -> one lifted row
        rng = random.Random(n)
        aval = rng.randrange(1 << n)
        bval = rng.randrange(1 << n)
        sval = (aval + bval) % (1 << n)
        cout_val = (aval + bval) >> n
        assign = {}
        # a bits and s bits and cin known; b unknown
        for i in range(n):
            assign[a_bits[i]] = bool((aval >> i) & 1)
            assign[s_bits[i]] = bool((sval >> i) & 1)
        assign[c_bits[0]] = False
        contra, forced = rows[0].propagate(assign)
        assert not contra
        merged = {**assign, **forced}
        for i in range(n):
            assert b_bits[i] in merged, (n, i, "bit not forced")
            assert merged[b_bits[i]] == bool((bval >> i) & 1), (n, i)
        assert merged.get(c_bits[n], cout_val) == bool(cout_val)
    print("rca_forces_all_bits_without_search OK")


def test_chained_adders():
    # (A + B) + C with A, C, and both sums known; B unknown.
    n = 4
    rec1, a1, b1, s1, c1 = make_rca_fa_records(n, base=2)
    rec2, a2, b2, s2, c2 = make_rca_fa_records(n, base=100)
    # chain: second adder computes S1 + C = S2; its "a" inputs are s1 bits
    records = list(rec1)
    for i in range(n):
        cout2 = c2[i + 1]
        records.append((cout2, (s1[i], a2[i], c2[i], s2[i])))
    rows = build_adder_rows(records)
    assert len(rows) == 2
    aval, bval, cval = 5, 9, 6
    s1v = (aval + bval) % (1 << n)
    s2v = (s1v + cval) % (1 << n)
    assign = {c1[0]: False, c2[0]: False}
    for i in range(n):
        assign[a1[i]] = bool((aval >> i) & 1)
        assign[a2[i]] = bool((cval >> i) & 1)
        assign[s1[i]] = bool((s1v >> i) & 1)
        assign[s2[i]] = bool((s2v >> i) & 1)
    lift = CarryLift()
    for row in rows:
        lift.add_pb_row(row)
    contra, forced = lift.propagate(assign)
    assert not contra
    merged = {**assign, **forced}
    for i in range(n):
        assert merged.get(b1[i]) == bool((bval >> i) & 1), (i, merged)
    print("chained_adders OK")


def test_gf2_through_intermediates():
    # o1 = x xor y, o2 = y xor z; know o1=0, o2=1, x=1 -> y=1, z=0
    eng = Gf2Engine()
    x, y, z, o1, o2 = 2, 3, 4, 5, 6
    assert eng.add_parity((x, y, o1), 0)
    assert eng.add_parity((y, z, o2), 0)
    contra, forced = eng.propagate({o1: False, o2: True, x: True})
    assert not contra
    assert forced.get(y) is True, forced
    assert forced.get(z) is False, forced
    # contradiction: x xor y = 0 and x xor y = 1
    eng2 = Gf2Engine()
    assert eng2.add_parity((x, y), 0)
    assert not eng2.add_parity((x, y), 1)
    print("gf2_through_intermediates OK")


def test_pb_contradiction():
    # 2-bit adder: A=3, S=0, cout pinned to 0 -> infeasible regardless of B
    # (3 + B = 0 + 4*cout has no solution with cout=0)
    records, a_bits, b_bits, s_bits, c_bits = make_rca_fa_records(2)
    row = build_adder_rows(records)[0]
    assign = {c_bits[0]: False, a_bits[0]: True, a_bits[1]: True,
              s_bits[0]: False, s_bits[1]: False, c_bits[2]: False}
    contra, _ = row.propagate(assign)
    assert contra
    # with cout free it IS feasible (B=1, cout=1): no contradiction
    assign2 = {c_bits[0]: False, a_bits[0]: True, a_bits[1]: True,
               s_bits[0]: False, s_bits[1]: False}
    contra2, forced2 = row.propagate(assign2)
    assert not contra2
    assert forced2.get(b_bits[0]) is True and forced2.get(c_bits[2]) is True
    print("pb_contradiction OK")


def test_signed_literals():
    # xor gate with negated input: out = (not a) xor b  <=>  a xor b xor out = 1
    eng = Gf2Engine()
    a, b, out = 2, 3, 4
    rhs = 1  # one negative literal
    assert eng.add_parity((a, b, out), rhs)
    contra, forced = eng.propagate({a: False, b: False})
    # (not 0) xor 0 = 1
    assert forced.get(out) is True, forced
    # lifted fa with negated s literal: a + b + c = (1 - s) + 2*co
    records = [(10, (2, 3, 4, -5))]  # s literal is -5
    rows = build_adder_rows(records)
    assign = {2: True, 3: True, 4: True}   # 1+1+1 = 3
    contra, forced = rows[0].propagate(assign)
    assert not contra
    # variable 5 forced False  <=>  literal -5 carries value 1  <=>  s = 1
    assert forced.get(5) is False, forced
    assert forced.get(10) is True, forced  # co = 1
    print("signed_literals OK")


def test_pair_full_adders():
    gates = [
        ("xor3", 50, (2, 3, 4)),
        ("maj", 60, (3, 2, 4)),   # same inputs, different order
        ("xor", 70, (8, 9)),
    ]
    fa_records, remaining = pair_full_adders(gates)
    assert len(fa_records) == 1, fa_records
    cout, (a, b, c, s) = fa_records[0]
    assert cout == 60 and s == 50 and {a, b, c} == {2, 3, 4}
    kinds = sorted(k for k, _, _ in remaining)
    assert kinds == ["xor"], remaining
    print("pair_full_adders OK")


def test_soundness_bruteforce():
    """Random small adders: propagate() never contradicts a real partial
    model and every forced bit agrees with the unique completion."""
    rng = random.Random(99)
    for trial in range(60):
        n = rng.randint(2, 5)
        records, a_bits, b_bits, s_bits, c_bits = make_rca_fa_records(
            n, base=2 + trial * 100
        )
        row = build_adder_rows(records)[0]
        aval = rng.randrange(1 << n)
        bval = rng.randrange(1 << n)
        total = aval + bval
        sval = total % (1 << n)
        cout_val = total >> n
        full = {c_bits[0]: False, c_bits[n]: bool(cout_val)}
        for i in range(n):
            full[a_bits[i]] = bool((aval >> i) & 1)
            full[b_bits[i]] = bool((bval >> i) & 1)
            full[s_bits[i]] = bool((sval >> i) & 1)
        # random partial view
        assign = {v: val for v, val in full.items() if rng.random() < 0.6}
        contra, forced = row.propagate(assign)
        assert not contra, (trial, "contradiction under a real model")
        for var, value in forced.items():
            assert full[var] == value, (trial, var, value, full[var])
    print("soundness_bruteforce OK")


def main():
    test_rca_forces_all_bits_without_search()
    test_chained_adders()
    test_gf2_through_intermediates()
    test_pb_contradiction()
    test_signed_literals()
    test_pair_full_adders()
    test_soundness_bruteforce()
    print("all carry_lift tests passed")


if __name__ == "__main__":
    main()
