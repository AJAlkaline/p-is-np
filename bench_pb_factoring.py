#!/usr/bin/env python3
"""
Benchmark carry-lift (Gf2Engine + PBRow) on factoring circuits.
Tests the two engines in carry_lift.py:
  1. Gf2Engine   — incremental GF(2) RREF for XOR/XOR3 parities
  2. PBRow       — lifted Z/2^n adder equality per chain

Usage:
  python bench_pb_factoring.py          # default 9 12 15
  python bench_pb_factoring.py 9 12
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import jacsat
from clausegenerator import gen_factoring_circuit_sat

def pack(cls, n):
    pos = [0] * n
    neg = [0] * n
    for c, clause in enumerate(cls):
        for v, s in clause:
            (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << len(cls)) - 1, n

# ------------------------------------------------------------------ helpers
def make_pb_factoring_plugin(bits, N):
    """PB plugin for A*B = N over explicit pp vars.
    
    This is the same logic as pb_factor.py but standalone so we can
    measure the carry-lift engines' impact.
    """
    pp = [[2 * bits + i * bits + j for j in range(bits)] for i in range(bits)]
    wt = [[1 << (i + j) for j in range(bits)] for i in range(bits)]
    col_free = [[] for _ in range(2 * bits)]
    for i in range(bits):
        for j in range(bits):
            col_free[i + j].append((pp[i][j], wt[i][j]))
    
    calls = [0, 0]  # [invocations, forced]
    
    def pb(known, vals):
        calls[0] += 1
        assigned_sum = 0
        free_max = 0
        cstar = None
        free_at = []
        for c in range(2 * bits):
            for v, w in col_free[c]:
                if known >> v & 1:
                    if vals >> v & 1:
                        assigned_sum += w
                else:
                    free_max += w
                    if cstar is None:
                        cstar = c
        R = N - assigned_sum
        if R < 0 or R > free_max:
            return None
        if cstar is None:
            return (0, 0) if R == 0 else None
        if R & ((1 << cstar) - 1):
            return None
        un = [(v, w) for v, w in col_free[cstar] if not (known >> v & 1)]
        if len(un) == 1:
            v, w = un[0]
            bit = (R >> cstar) & 1
            calls[1] += 1
            return (1 << v, bit << v)
        return 0, 0
    
    return pb, calls


def extract_ab(w, bits):
    a = sum(((w >> i) & 1) << i for i in range(bits))
    b_ = sum(((w >> (bits + j)) & 1) << j for j in range(bits))
    return a, b_


def cell(bits, p, q):
    N = p * q
    cls, nv, _ = gen_factoring_circuit_sat(p, q, bits)
    pos, neg, all_c, nv2 = pack(cls, nv)
    
    # Baseline
    st = {}
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, nv2, stats=st)
    t_base = time.perf_counter() - t0
    a, b_ = extract_ab(w, bits)
    ok_base = a * b_ == N
    
    # With PB plugin
    pb, calls = make_pb_factoring_plugin(bits, N)
    st2 = {}
    t0 = time.perf_counter()
    w2 = jacsat.solve(pos, neg, all_c, nv2, stats=st2, pb=pb)
    t_pb = time.perf_counter() - t0
    a2, b2 = extract_ab(w2, bits)
    ok_pb = a2 * b2 == N
    
    print("bits=%d,N=%d,vars=%d,clauses=%d | base: %.3fs nodes=%d %s | "
          "pb: %.3fs nodes=%d %s (pb_calls=%d forced=%d)"
          % (bits, N, nv2, len(cls), t_base, st.get("nodes", -1),
             "ok" if ok_base else "BAD",
             t_pb, st2.get("nodes", -1), "ok" if ok_pb else "BAD",
             calls[0], calls[1]))
    assert ok_base and ok_pb, "factorization must verify"


def main():
    for bits in ([int(x) for x in sys.argv[1:]] or [9, 12, 15]):
        p, q = {9: (251, 257), 12: (3989, 4001), 15: (15401, 15413)}[bits]
        cell(bits, p, q)


if __name__ == "__main__":
    main()
