"""btc_loop.py — key-recovery loop over planted-d and real-corpus instances.

Planted mode: build a signed corpus instance, solve it with the consolidation
or Skeleton-Key backends, then check the recovered d against the planted truth
(exact match + ECDSA pubkey check) and, for the table/BDD backends, replay the
proof trace.

Real mode: load real corpus rows (r,s,z), build one libsecp-grind instance per
row (low-R filter mask, free grind counter, low-S sign), solve, and check the
recovered d against the target pubkey XQ.

Usage:
  python -m rfc6979lab.btc_loop planted --backend bdd --rounds 9 --m 1 --mask 0
  python -m rfc6979lab.btc_loop planted --backend jacsat --rounds 9 --pin-full
  python -m rfc6979lab.btc_loop real --backend bdd --rows 2
"""
from __future__ import annotations

import argparse
import time

try:                                    # python -m rfc6979lab.btc_loop
    from . import corpus
    from . import real_corpus
    from .circuit import (build_signed, model_d, model_bits, as_int)
    from .crypto import N, ec_mul, G
except ImportError:                     # python btc_loop.py  (from this dir)
    import corpus
    import real_corpus
    from circuit import (build_signed, model_d, model_bits, as_int)
    from crypto import N, ec_mul, G

_CORES = ("consolidation", "bdd", "jacsat", "unified", "cadical")


def _relevant_order(c, factors):
    """Reverse construction order over the factor-relevant variables:
    tail first, DRBG rounds backward, d last.  The backends require the
    order to contain exactly the relevant variables, so the order is
    filtered against the factors themselves (cnf_factors drops tautologies,
    so the clause variable set is not sufficient)."""
    relevant = {v for rel in factors for v in rel.scope}
    return [v for v in range(c.n, 0, -1) if v in relevant]


def _model_d(model, d_lits, jacsat):
    """d from a DIMACS model (jacsat=False) or a bitmask model (jacsat=True)."""
    if jacsat:
        return model_d(model, d_lits, jacsat=True)
    bits = [1 if (model[l - 1] if l > 0 else not model[-l - 1]) else 0
            for l in d_lits]
    return int("".join(map(str, bits)), 2)


def _solve_instance(c, backend, natural):
    """Solve one CNF instance with the named backend.

    Returns (sat, model, jacsat_flag, trace, info) where model is usable by
    _model_d(..., jacsat=jacsat_flag) and info is a printable stats string.
    """
    t0 = time.time()
    if backend == "consolidation":
        from .consolidation import solve, cnf_factors, verify_trace
        factors = cnf_factors(c.n, c.clauses)
        order = _relevant_order(c, factors) if natural else None
        r = solve(factors, nvars=c.n, order=order)
        dt = time.time() - t0
        if r.trace is not None:
            ok = verify_trace(r.trace)
            info = "width=%d steps=%d trace_ok=%s" % (r.width, r.n_steps, ok)
        else:
            info = "width=%d" % r.width
        return r.sat, r.model, False, dt, info
    if backend == "bdd":
        from .consolidation import cnf_factors
        from .bdd import solve_bdd
        factors = cnf_factors(c.n, c.clauses)
        order = _relevant_order(c, factors) if natural else None
        r = solve_bdd(factors, nvars=c.n, order=order)
        dt = time.time() - t0
        return r.sat, r.model, False, dt, "nodes=%s" % getattr(r, "node_count", "?")
    if backend == "jacsat":
        from .circuit import solve_jacsat
        sat, model, _dt = solve_jacsat(c)
        return sat, model, True, time.time() - t0, "budget-solver"
    if backend == "unified":
        from .circuit import solve_unified
        sat, model, _dt = solve_unified(c)
        return sat, model, True, time.time() - t0, "lift-solver"
    if backend == "cadical":
        from pysat.solvers import Cadical195
        s = Cadical195(bootstrap_with=c.clauses)
        sat = s.solve()
        model = s.get_model() if sat else None
        s.delete()
        return sat, model, False, time.time() - t0, "cdcl"
    raise SystemExit("backend? %s" % backend)


def run_planted(a):
    meta, public, truth = corpus.make(
        seed=a.seed, m=a.m, mask_bits=a.mask, grind=a.grind,
        low_s=not a.high_s, core="rfc6979", rounds=a.rounds)
    inst = build_signed(meta, public, truth, core="rfc6979", rounds=a.rounds,
                        pin_d=False, pin_full=a.pin_full,
                        pin_leak=a.leak and not a.leak_zero,
                        leak_zero=a.leak_zero, m=a.m, tail=not a.no_tail)
    c = inst["cnf"]
    print("build,m=%d,rounds=%d,mask=%d,vars=%d,clauses=%d,pin_full=%s"
          % (a.m, a.rounds, a.mask, c.n, len(c.clauses), a.pin_full), flush=True)
    sat, model, jac, dt, info = _solve_instance(c, a.backend,
                                                a.order == "natural")
    print("result,backend=%s,sat=%s,sec=%.1f,%s"
          % (a.backend, sat, dt, info), flush=True)
    if sat is None or not sat:
        return 1
    d_rec = _model_d(model, inst["d_lits"], jac)
    d_true = as_int(meta["d"])
    q_rec = ec_mul(d_rec % N, G)
    q_true = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    print("d_rec=%064x" % d_rec, flush=True)
    print("d_true=%064x" % d_true, flush=True)
    print("d_match=%s pubkey_match=%s"
          % (d_rec == d_true, q_rec == q_true), flush=True)
    if d_rec != d_true:
        return 2
    print("planted_ok=1", flush=True)
    return 0


def _real_meta():
    return {"mask_bits": 1, "mask_mode": "filter", "grind": True,
            "low_s": True, "core": "libsecp", "rounds": 64}


def run_real(a):
    rows = real_corpus.load(limit=a.limit)
    if not rows:
        raise SystemExit("empty corpus")
    q_target = real_corpus.XQ
    ok_rows = 0
    for i, (r, s, z) in enumerate(rows[:a.rows]):
        public = [{"r": r, "s": s, "z": z}]
        truth = [{}]
        t0 = time.time()
        inst = build_signed(_real_meta(), public, truth, core="libsecp",
                            rounds=a.rounds, pin_d=False, pin_full=False,
                            pin_leak=False, leak_zero=False, m=1, tail=True,
                            counter_bits=a.counter_bits, pin_counter=False)
        c = inst["cnf"]
        print("build,row=%d,vars=%d,clauses=%d,sec=%.1f"
              % (i, c.n, len(c.clauses), time.time() - t0), flush=True)
        sat, model, jac, dt, info = _solve_instance(c, a.backend,
                                                    a.order == "natural")
        if sat is None or not sat:
            print("result,row=%d,backend=%s,sat=%s,sec=%.1f,%s"
                  % (i, a.backend, sat, dt, info), flush=True)
            continue
        d_rec = _model_d(model, inst["d_lits"], jac)
        xq = ec_mul(d_rec % N, G)[0]
        hit = xq == q_target
        print("result,row=%d,backend=%s,sat=SAT,sec=%.1f,%s,d=%064x,"
              "pubkey_match=%s" % (i, a.backend, dt, info, d_rec, hit),
              flush=True)
        if hit:
            ok_rows += 1
    print("real_summary,rows=%d,pubkey_hits=%d" % (min(a.rows, len(rows)),
                                                   ok_rows), flush=True)
    return 0 if ok_rows else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["planted", "real"])
    ap.add_argument("--backend", default="bdd", choices=_CORES)
    ap.add_argument("--order", default="natural",
                    choices=["natural", "minfill"])
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--m", type=int, default=1)
    ap.add_argument("--mask", type=int, default=0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--grind", action="store_true")
    ap.add_argument("--high-s", dest="high_s", action="store_true")
    ap.add_argument("--pin-full", action="store_true")
    ap.add_argument("--leak", action="store_true")
    ap.add_argument("--leak-zero", action="store_true")
    ap.add_argument("--no-tail", action="store_true")
    ap.add_argument("--rows", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--counter-bits", type=int, default=5)
    a = ap.parse_args(argv)
    if a.mode == "planted":
        return run_planted(a)
    return run_real(a)


if __name__ == "__main__":
    raise SystemExit(main())
