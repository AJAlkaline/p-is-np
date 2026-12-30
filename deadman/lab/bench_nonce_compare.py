#!/usr/bin/env python3
"""One-row nonce-circuit comparison: Unified_SAT vs CaDiCaL (and timing data).

  python bench_nonce_compare.py CORE ROUNDS {nonce|tail} SOLVER [chunks]

CORE   : sha256 | rfc6979
SOLVER : unified | cadical
Builds the same planted corpus as rfc6979lab.bench invert/leak, pins every
bit of the DRBG output (pre-mask, pre low-S), and reports SAT/UNSAT/UNKNOWN,
wall time, whether the model satisfies the original CNF, and whether the
recovered d matches the planted key (a mismatch is expected for few SHA
rounds: the pinned nonce has many preimages there).
"""
import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)                       # rfc6979lab package
sys.path.insert(0, os.path.join(_HERE, "..", "solver"))  # jacsat, unified_sat

from rfc6979lab import corpus
from rfc6979lab.circuit import build_signed, model_d
import jacsat
import unified_sat as U


def main(argv):
    core, rounds, which, solver = argv[1], int(argv[2]), argv[3], argv[4]
    chunks = int(argv[5]) if len(argv) > 5 else 200000
    meta, public, truth = corpus.make(
        seed=0, m=1, mask_bits=4, rounds=rounds, core=core)
    inst = build_signed(meta, public, truth, core=core, rounds=rounds,
                        pin_full=True, m=1, tail=(which == "tail"))
    c = inst["cnf"]
    d_true = int(meta["d"], 16)
    pairs = [[(abs(l) - 1, l > 0) for l in cl] for cl in c.clauses]
    st = {}
    t0 = time.perf_counter()
    if solver == "unified":
        pos, neg, all_c, n = jacsat.pack_cols(pairs, c.n)
        try:
            w = U.solve_unified(
                pos, neg, all_c, n, max_window_bits=20,
                max_lift_cols=20000, max_lift_rows=20000,
                max_algebra_rounds=12, max_clusters=2000,
                max_pair_clauses=2000, max_chunks=chunks, stats=st)
            verdict = "UNSAT" if w is None else "SAT"
            ok = w is None or U._satisfies(pairs, w)
        except U.SearchBudgetExceeded:
            verdict, w, ok = "UNKNOWN", None, True
    elif solver == "cadical":
        from pysat.solvers import Cadical195
        s = Cadical195(bootstrap_with=c.clauses)
        sat = s.solve()
        w = s.get_model() if sat else None
        s.delete()
        verdict = "SAT" if sat else "UNSAT"
        ok = True
        if sat:
            bits = 0
            for lit in w:
                if lit > 0:
                    bits |= 1 << (lit - 1)
            ok = U._satisfies(pairs, bits)
    else:
        raise SystemExit("solver? unified|cadical")
    dt = time.perf_counter() - t0
    d = model_d(w, inst["d_lits"], jacsat=(solver == "unified")) if verdict == "SAT" else None
    print("core=%s rounds=%d %s solver=%s n=%d m=%d verdict=%s ok=%s "
          "d_match=%s sec=%.2f chunks=%s units=%s nodes=%s closed=%s"
          % (core, rounds, which, solver, c.n, len(c.clauses), verdict, ok,
             d == d_true, dt, st.get("chunks"), st.get("algebraic_units"),
             None, st.get("linear_closed")))


if __name__ == "__main__":
    main(sys.argv)
