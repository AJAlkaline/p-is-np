#!/usr/bin/env python3
"""
Direct carry-lift engine tests (Gf2Engine + PBRow) on small circuits.
Benchmarks the two engines from carry_lift.py in isolation.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

sys.path.insert(0, os.path.join(HERE, 'deadman', 'final_lucky_seven', 'sword_opt'))
from carry_lift import CarryLift, Gf2Engine, PBRow, pair_full_adders, build_adder_rows


def test_gf2_engine():
    """Test Gf2Engine on a simple XOR chain."""
    print("=== Gf2Engine Tests ===")
    
    # Chain: a^b=c, b^c=d, a^d=e
    engine = Gf2Engine()
    engine.add_parity((1, 2, 3), 0)  # a^b^c=0  (a,b,c all positive)
    engine.add_parity((100, 3, 4), 0)  # b^c^d=0
    engine.add_parity((1, 5, 6), 0)  # a^d^e=0
    
    # With a=1, b=0: c=1, d=1, e=0
    forced = engine.propagate({1: True, 2: False})
    print(f"XOR chain: a=1,b=0 => forced={forced}")
    
    # Contradiction test: a=1, b=0, c=0
    engine2 = Gf2Engine()
    engine2.add_parity((1, 2, 3), 0)
    contra, _ = engine2.propagate({1: True, 2: False, 3: False})
    print(f"Contradiction test: a=1,b=0,c=0 => contra={contra}")
    
    print()


def test_pbrow():
    """Test PBRow on a simple adder."""
    print("=== PBRow Tests ===")
    
    # Full adder: a + b + cin = s + 2*cout
    # Test with a=1, b=1, cin=0 => s=0, cout=1
    terms = {1: 1, 2: 1, 3: 1, 4: -1, 5: -2}  # a,b,cin,s,cout
    row = PBRow(terms, 0)
    
    forced = row.propagate({1: True, 2: True, 3: False})
    print(f"Full adder: a=1,b=1,cin=0 => forced={forced}")
    
    # Test interval slack forcing
    # Row: 1*a + 1*b + 1*cin - 1*s - 2*cout = 0
    # With a=1,b=0,cin=0: 1 - s - 2*cout = 0 => s + 2*cout = 1
    # Only solution: s=1, cout=0
    forced2 = row.propagate({1: True, 2: False, 3: False})
    print(f"Full adder: a=1,b=0,cin=0 => forced={forced2}")
    
    print()


def test_carrylift_integration():
    """Test CarryLift with full-adder pairing."""
    print("=== CarryLift Integration Tests ===")
    
    # Simulate a ripple-carry adder circuit
    # Gates: xor(a,b,t1), xor(t1,cin,s), and(a,b,t2), and(t1,cin,t3), or(t2,t3,cout)
    gates = [
        ("xor", 100, (1, 2)),      # t1 = a ^ b
        ("xor", 101, (100, 3)),    # s = t1 ^ cin
        ("and", 102, (1, 2)),      # t2 = a & b
        ("and", 103, (100, 3)),    # t3 = t1 & cin
        ("maj", 104, (102, 103)),  # cout = t2 | t3 (as maj(t2,t3,0))
    ]
    
    lift = CarryLift.from_gate_records(gates)
    print(f"  GF2 rows: {lift.stats['gf2_rows']}")
    print(f"  PB rows: {lift.stats['pb_rows']}")
    
    # With a=1, b=1, cin=0: s=0, cout=1
    forced = lift.propagate({1: True, 2: True, 3: False})
    print(f"  Ripple adder: a=1,b=1,cin=0 => forced={forced}")
    
    print()


def benchmark_gf2_scale():
    """Scale test for Gf2Engine."""
    print("=== Gf2Engine Scaling ===")
    
    for n_gates in [100, 500, 1000, 5000]:
        engine = Gf2Engine()
        for i in range(n_gates):
            a, b, c = i * 3, i * 3 + 1, i * 3 + 2
            engine.add_xor3_gate(0, a, b, c)
        
        t0 = time.perf_counter()
        contra, forced = engine.propagate({0: True})
        t1 = time.perf_counter()
        
        print(f"  {n_gates:5d} XOR3 gates: {t1-t0:.4f}s, forced={len(forced)}")
    
    print()


def benchmark_pbrow_scale():
    """Scale test for PBRow on adder chains."""
    print("=== PBRow Scaling (Adder Chains) ===")
    
    for chain_len in [16, 32, 64, 128, 256]:
        # Build a chain of full adders
        fa_records = []
        for i in range(chain_len):
            cout = 1000 + i
            a, b, cin, s = 100*i, 100*i+1, 100*i+2, 100*i+3
            fa_records.append((cout, (a, b, cin, s)))
        
        rows = build_adder_rows(fa_records)
        
        # Propagate with LSB fixed
        t0 = time.perf_counter()
        contra, forced = rows[0].propagate({0: True, 1: False, 2: False})
        t1 = time.perf_counter()
        
        print(f"  Chain len={chain_len:3d}: {t1-t0:.4f}s, forced={len(forced)}, rows={len(rows)}")
    
    print()


def main():
    test_gf2_engine()
    test_pbrow()
    test_carrylift_integration()
    benchmark_gf2_scale()
    benchmark_pbrow_scale()


if __name__ == "__main__":
    main()
