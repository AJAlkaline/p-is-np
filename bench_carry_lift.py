#!/usr/bin/env python3
"""Benchmark carry-lift / ANF-lift vs baseline jacsat."""
import time
import sys
sys.path.insert(0, '.')

from clausegenerator import gen_tseitin_unsat, gen_phase_transition_3sat, gen_factoring_circuit_sat
import jacsat

def pack(cls, n):
    pos = [0] * n
    neg = [0] * n
    for c, clause in enumerate(cls):
        for v, s in clause:
            (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << len(cls)) - 1, n


def run_bench(name, cls, n_vars, use_anf=True):
    pos, neg, all_c, n = pack(cls, n_vars)
    if use_anf:
        jacsat.ANF_LIFT = True
        jacsat.ANF_LIFT_XL = 1
    else:
        jacsat.ANF_LIFT = False
    t0 = time.perf_counter()
    st = {}
    result = jacsat.solve(pos, neg, all_c, n, stats=st)
    elapsed = time.perf_counter() - t0
    return elapsed, st.get("nodes", 0), st


def main():
    print("=== ANF Lift vs Baseline Benchmark ===\n")
    results = {}

    # Tseitin UNSAT (XOR-heavy)
    for n_vertices in [16, 24, 32]:
        cls, nv, _ = gen_tseitin_unsat(n_vertices)
        t_base, n_base, s_base = run_bench(f"Tseitin n={n_vertices}", cls, nv, use_anf=False)
        t_anf, n_anf, s_anf = run_bench(f"Tseitin n={n_vertices}", cls, nv, use_anf=True)
        key = f"Tseitin{n_vertices}"
        results[key] = {"base": (t_base, n_base), "anf": (t_anf, n_anf)}
        print(f"Tseitin n={n_vertices:3d}: base={t_base:.3f}s nodes={n_base:>8d} | "
              f"ANF={t_anf:.3f}s nodes={n_anf:>8d} | "
              f"ratio={t_anf/t_base:.2f}x")

    print()

    # Phase-transition 3-SAT
    for nv in [40, 50, 58]:
        cls, n_vars, _ = gen_phase_transition_3sat(nv, seed=2026)
        t_base, n_base, _ = run_bench(f"3-SAT n={nv}", cls, n_vars, use_anf=False)
        t_anf, n_anf, _ = run_bench(f"3-SAT n={nv}", cls, n_vars, use_anf=True)
        key = f"3SAT{n_vars}"
        results[key] = {"base": (t_base, n_base), "anf": (t_anf, n_anf)}
        print(f"3-SAT n={nv:3d}: base={t_base:.3f}s nodes={n_base:>8d} | "
              f"ANF={t_anf:.3f}s nodes={n_anf:>8d} | "
              f"ratio={t_anf/t_base:.2f}x")

    print()

    # Factoring circuits
    for bits in [9, 12]:
        p, q = {9: (251, 257), 12: (3989, 4001)}[bits]
        cls, nv, _ = gen_factoring_circuit_sat(p, q, bits)
        t_base, n_base, _ = run_bench(f"Factoring b={bits}", cls, nv, use_anf=False)
        t_anf, n_anf, _ = run_bench(f"Factoring b={bits}", cls, nv, use_anf=True)
        key = f"Factoring{bits}"
        results[key] = {"base": (t_base, n_base), "anf": (t_anf, n_anf)}
        print(f"Factoring b={bits}: base={t_base:.3f}s nodes={n_base:>8d} | "
              f"ANF={t_anf:.3f}s nodes={n_anf:>8d} | "
              f"ratio={t_anf/t_base:.2f}x")

    print("\n=== Summary ===")
    for name, data in results.items():
        t_base, n_base = data["base"]
        t_anf, n_anf = data["anf"]
        speedup = t_base / t_anf if t_anf > 0 else float('inf')
        print(f"{name}: {speedup:.2f}x speedup (nodes: {n_base} -> {n_anf})")


if __name__ == "__main__":
    main()
