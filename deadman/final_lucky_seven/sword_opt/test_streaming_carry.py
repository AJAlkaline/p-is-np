"""End-to-end test: StreamingSword + carry_lift on a synthetic adder chain.

Builds a 16-bit ripple-carry adder twice (counting pass, streaming pass)
exactly like stream_solve_signed does, pins A and S, and checks that the
word-level carry engines recover every B bit.  Runs the same build with the
flag off as a control (still must solve, via plain elimination).
"""
from __future__ import annotations

import random
import sys

sys.dont_write_bytecode = True

from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))
sys.path.insert(0, str(_HERE.parent / "lab"))
sys.path.insert(0, str(_HERE.parent / "lab" / "rfc6979lab"))

import streaming  # noqa: E402


def build_adder(c, n, a_val, s_val, s_out, pin_first=False):
    a_bits = [c.var() for _ in range(n)]
    b_bits = [c.var() for _ in range(n)]
    if pin_first:
        # reserve sum ids and stream all pin units BEFORE the gate clauses,
        # so the carry engines can fire while the chain is being built.
        s_out.extend(c.var() for _ in range(n))
        for i in range(n):
            c.add_clause([a_bits[i] if (a_val >> i) & 1 else -a_bits[i]])
            c.add_clause([s_out[i] if (s_val >> i) & 1 else -s_out[i]])
    cin = 0
    for i in range(n):
        s_i = c.XOR3(a_bits[i], b_bits[i], cin)
        cout = c.MAJ(a_bits[i], b_bits[i], cin)
        if pin_first:
            c.add_clause([s_i, -s_out[i]])
            c.add_clause([-s_i, s_out[i]])
        else:
            s_out.append(s_i)
        cin = cout
    if not pin_first:
        for i in range(n):
            c.add_clause([a_bits[i] if (a_val >> i) & 1 else -a_bits[i]])
            c.add_clause([s_out[i] if (s_val >> i) & 1 else -s_out[i]])
    return a_bits, b_bits


def run(n, a_val, b_val, use_carry_lift, pin_first=False):
    s_val = (a_val + b_val) % (1 << n)
    counting = streaming.CountingCNF()
    build_adder(counting, n, a_val, s_val, [], pin_first=pin_first)
    solver = streaming.StreamingSword(
        counting.n,
        counting.last_use,
        counting.clause_count,
        full_clauses=None,
        all_gates=list(counting.all_gates),
        use_carry_lift=use_carry_lift,
        carry_gf2_budget=None,
    )
    second = streaming.StreamingCNF(solver)
    build_adder(second, n, a_val, s_val, [], pin_first=pin_first)
    model = solver.finish()
    assert model is not None, f"UNSAT/failure with carry_lift={use_carry_lift}"
    for i in range(n):
        # b_bits were allocated right after a_bits in each pass
        var = 2 + n + i
        assert model.get(var) == bool((b_val >> i) & 1), (
            i, var, model.get(var), use_carry_lift,
        )
    return solver


def main():
    rng = random.Random(1234)
    for trial in range(4):
        n = 16
        a_val = rng.randrange(1 << n)
        b_val = rng.randrange(1 << n)
        solver_on = run(n, a_val, b_val, True)
        solver_off = run(n, a_val, b_val, False)
        assert solver_on.carry is not None
        print(
            f"trial {trial}: carry_forced={solver_on.carry.stats['forced']} "
            f"pb_rows={solver_on.carry.stats['pb_rows']} "
            f"gf2_rows={solver_on.carry.stats['gf2_rows']} "
            f"decisions_on={solver_on.decisions} "
            f"decisions_off={solver_off.decisions} "
            f"relaxed_on={solver_on.relaxed_steps} "
            f"relaxed_off={solver_off.relaxed_steps}"
        )
    # Full-rank XOR3 hypergraph with the centered-block budget disabled
    # (budget=0 simulates the exhaustion that happens on big circuits), so
    # the GF(2) engine is the only forcing engine left.  The four triples
    # over {x, y, z, w} with outputs 0, 1, 1, 0 force x = 0, y = 1, z = 1,
    # w = 0 with zero branching.
    def build_xors(c, pin_lits):
        x, y, z, w = c.var(), c.var(), c.var(), c.var()
        outs = [
            c.XOR3(x, y, z),
            c.XOR3(x, y, w),
            c.XOR3(x, z, w),
            c.XOR3(y, z, w),
        ]
        for lit in pin_lits(outs):
            c.add_clause([lit])
        return (x, y, z, w)

    def pin_lits(outs):
        o1, o2, o3, o4 = outs
        return [-o1, o2, o3, -o4]  # 0, 1, 1, 0

    counting = streaming.CountingCNF()
    build_xors(counting, pin_lits)
    solver_on = streaming.StreamingSword(
        counting.n, counting.last_use, counting.clause_count,
        full_clauses=None, all_gates=list(counting.all_gates),
        use_carry_lift=True, carry_gf2_budget=None,
    )
    solver_on.local_check_budget = 0  # simulate exhausted centered-block budget
    second = streaming.StreamingCNF(solver_on)
    build_xors(second, pin_lits)
    model = solver_on.finish()
    assert model is not None
    x, y, z, w = 2, 3, 4, 5
    assert (model[x], model[y], model[z], model[w]) == (False, True, True, False), (
        model[x], model[y], model[z], model[w],
    )
    assert solver_on.carry.stats["forced"] >= 4, solver_on.carry.stats
    print(
        f"xor3_hypergraph: carry_forced={solver_on.carry.stats['forced']} "
        f"gf2_rows={solver_on.carry.stats['gf2_rows']} "
        f"decisions={solver_on.decisions}"
    )
    print("streaming carry integration OK")


if __name__ == "__main__":
    main()
