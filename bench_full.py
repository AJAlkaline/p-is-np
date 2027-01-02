#!/usr/bin/env python3
"""
Comprehensive carry-lift benchmark suite.
Tests:
1. Gf2Engine scaling (XOR chains)
2. PBRow scaling (adder chains)  
3. Factoring circuit A/B (baseline vs PB plugin)
4. Tseitin instances (XOR-heavy UNSAT)
5. 3-SAT (unstructured baseline)
"""
import sys
import time
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'deadman', 'final_lucky_seven', 'sword_opt'))

import jacsat
from clausegenerator import gen_tseitin_unsat, gen_phase_transition_3sat, gen_factoring_circuit_sat
from carry_lift import Gf2Engine, build_adder_rows

def pack(cls, n):
    pos = [0] * n
    neg = [0] * n
    for c, clause in enumerate(cls):
        for v, s in clause:
            (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << len(cls)) - 1, n


def bench_gf2_scale():
    """Gf2Engine scaling test."""
    print("=== Gf2Engine Scaling (XOR Chains) ===")
    for n_gates in [100, 500, 1000, 5000]:
        engine = Gf2Engine()
        for i in range(n_gates):
            a, b, c = i * 3, i * 3 + 1, i * 3 + 2
            engine.add_parity((a, b, c), 0)
        
        t0 = time.perf_counter()
        contra, forced = engine.propagate({0: True})
        t1 = time.perf_counter()
        print(f"  {n_gates:5d} gates: {t1-t0:.4f}s, forced={len(forced)}")
    print()


def bench_pbrow_scale():
    """PBRow scaling test."""
    print("=== PBRow Scaling (Adder Chains) ===")
    for chain_len in [16, 32, 64, 128, 256]:
        fa_records = []
        for i in range(chain_len):
            cout = 1000 + i
            a, b, cin, s = 100*i, 100*i+1, 100*i+2, 100*i+3
            fa_records.append((cout, (a, b, cin, s)))
        
        rows = build_adder_rows(fa_records)
        t0 = time.perf_counter()
        contra, forced = rows[0].propagate({0: True, 1: False, 2: False})
        t1 = time.perf_counter()
        print(f"  chain={chain_len:3d}: {t1-t0:.4f}s, rows={len(rows)}, forced={len(forced)}")
    print()


def bench_tseitin():
    """Tseitin UNSAT instances (XOR-heavy)."""
    print("=== Tseitin UNSAT (XOR Structure) ===")
    for n_vertices in [16, 24, 32]:
        cls, nv, _ = gen_tseitin_unsat(n_vertices)
        pos, neg, all_c, n = pack(cls, nv)
        
        t0 = time.perf_counter()
        st = {}
        result = jacsat.solve(pos, neg, all_c, n, stats=st)
        t_base = time.perf_counter() - t0
        
        jacsat.ANF_LIFT = True
        jacsat.ANF_LIFT_XL = 1
        t0 = time.perf_counter()
        st2 = {}
        result2 = jacsat.solve(pos, neg, all_c, n, stats=st2)
        t_anf = time.perf_counter() - t0
        jacsat.ANF_LIFT = False
        
        print(f"  n={n_vertices:3d}: base={t_base:.3f}s nodes={st.get('nodes',0):>6d} | "
              f"ANF={t_anf:.3f}s nodes={st2.get('nodes',0):>6d} | "
              f"ratio={t_anf/max(t_base,0.001):.2f}x")
    print()


def bench_3sat():
    """Phase-transition 3-SAT."""
    print("=== Phase-Transition 3-SAT ===")
    for nv in [40, 50, 58]:
        cls, n_vars, _ = gen_phase_transition_3sat(nv, seed=2026)
        pos, neg, all_c, n = pack(cls, n_vars)
        
        t0 = time.perf_counter()
        st = {}
        result = jacsat.solve(pos, neg, all_c, n, stats=st)
        t_base = time.perf_counter() - t0
        
        jacsat.ANF_LIFT = True
        jacsat.ANF_LIFT_XL = 1
        t0 = time.perf_counter()
        st2 = {}
        result2 = jacsat.solve(pos, neg, all_c, n, stats=st2)
        t_anf = time.perf_counter() - t0
        jacsat.ANF_LIFT = False
        
        print(f"  n={nv:3d}: base={t_base:.3f}s nodes={st.get('nodes',0):>6d} | "
              f"ANF={t_anf:.3f}s nodes={st2.get('nodes',0):>6d} | "
              f"ratio={t_anf/max(t_base,0.001):.2f}x")
    print()


def bench_factoring():
    """Factoring circuits with PB plugin."""
    print("=== Factoring Circuits ===")
    for bits in [9, 12, 15]:
        p, q = {9: (251, 257), 12: (3989, 4001), 15: (15401, 15413)}[bits]
        cls, nv, _ = gen_factoring_circuit_sat(p, q, bits)
        pos, neg, all_c, n = pack(cls, nv)
        
        # Baseline
        t0 = time.perf_counter()
        st = {}
        result = jacsat.solve(pos, neg, all_c, n, stats=st)
        t_base = time.perf_counter() - t0
        
        # With ANF lift
        jacsat.ANF_LIFT = True
        jacsat.ANF_LIFT_XL = 1
        t0 = time.perf_counter()
        st2 = {}
        result2 = jacsat.solve(pos, neg, all_c, n, stats=st2)
        t_anf = time.perf_counter() - t0
        jacsat.ANF_LIFT = False
        
        print(f"  b={bits}: base={t_base:.3f}s nodes={st.get('nodes',0):>6d} | "
              f"ANF={t_anf:.3f}s nodes={st2.get('nodes',0):>6d} | "
              f"ratio={t_anf/max(t_base,0.001):.2f}x")
    print()


def bench_xor_recovery():
    """Test XOR recovery on structured instances."""
    print("=== XOR Recovery Impact ===")
    
    # Tseitin has explicit XOR structure
    cls, nv, _ = gen_tseitin_unsat(32)
    pos, neg, all_c, n = pack(cls, nv)
    
    # Without XOR recovery
    t0 = time.perf_counter()
    st = {}
    result = jacsat.solve(pos, neg, all_c, n, stats=st, use_xor=False)
    t_no_xor = time.perf_counter() - t0
    
    # With XOR recovery
    t0 = time.perf_counter()
    st2 = {}
    result2 = jacsat.solve(pos, neg, all_c, n, stats=st2, use_xor=True)
    t_xor = time.perf_counter() - t0
    
    print(f"  Tseitin n=32: no_xor={t_no_xor:.3f}s nodes={st.get('nodes',0):>6d} | "
          f"xor={t_xor:.3f}s nodes={st2.get('nodes',0):>6d}")
    print()


def main():
    bench_gf2_scale()
    bench_pbrow_scale()
    bench_tseitin()
    bench_3sat()
    bench_factoring()
    bench_xor_recovery()
    print("=== Done ===")


if __name__ == "__main__":
    main()
