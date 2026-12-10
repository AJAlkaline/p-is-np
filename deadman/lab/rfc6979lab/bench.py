"""Command-line benches for the RFC6979 inverter / leak / HNP programme.

Usage examples
--------------
  python -m rfc6979lab.bench corpus --m 96 --rounds 8 --mask 4 --out _runs/c0
  python -m rfc6979lab.bench verify --dir _runs/c0 --rounds 8 --solver cadical
  python -m rfc6979lab.bench invert --rounds 8 --m 1 --solver cadical --timeout 300
  python -m rfc6979lab.bench leak   --rounds 8 --m 64 --leak-zero --solver cadical
  python -m rfc6979lab.bench hnp    --dir _runs/c0 --ell 8
  python -m rfc6979lab.bench matrix --rounds 2,4,8 --m 1 --solver cadical
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

try:                                    # python -m rfc6979lab.bench
    from . import corpus, hnp
    from .circuit import (build_signed, model_d, model_bits, model_nonce,
                          as_int)
    from .crypto import N, ec_mul, G
except ImportError:                     # python bench.py  (from this dir)
    import corpus
    import hnp
    from circuit import (build_signed, model_d, model_bits, model_nonce,
                         as_int)
    from crypto import N, ec_mul, G


def _num(s):
    """Parse 0x-hex, bare hex, or decimal from the CLI."""
    if s is None:
        return None
    t = str(s).strip().replace("_", "")
    if t.lower().startswith("0x"):
        return int(t, 16)
    try:
        return int(t, 10)
    except ValueError:
        return int(t, 16)


def _build_and_solve(args, *, pin_d, pin_full, pin_leak, leak_zero, m):
    if args.top_bits is not None and not args.top_n:
        raise SystemExit("--top-bits needs --top-n (it takes top_n bits)")
    if args.top_n is None:
        args.top_n = 0
    if not 0 <= args.top_n <= 256:
        raise SystemExit("--top-n must be in 0..256")
    meta, public, truth = corpus.make(
        seed=args.seed, m=m, mask_bits=args.mask, mask_mode=args.mask_mode,
        grind=args.grind, low_s=not args.high_s, core=args.core,
        rounds=args.rounds)
    t0 = time.time()
    inst = build_signed(meta, public, truth, core=args.core, rounds=args.rounds,
                        pin_d=pin_d, pin_full=pin_full, pin_leak=pin_leak,
                        leak_zero=leak_zero, m=m, tail=not args.no_tail,
                        counter_bits=args.counter_bits,
                        pin_counter=args.pin_counter,
                        top_n=args.top_n, top_val=_num(args.top_bits))
    bt = time.time() - t0
    c = inst["cnf"]
    d_true = as_int(meta["d"])
    if args.top_n and _num(args.top_bits) is not None:
        agrees = ((_num(args.top_bits) & ((1 << args.top_n) - 1))
                  == (d_true >> (256 - args.top_n)))
    else:
        agrees = "truth" if args.top_n else None
    print("build,m=%d,core=%s,rounds=%d,tail=%s,top_n=%d,prefix_agrees=%s,"
          "vars=%d,clauses=%d,sec=%.2f"
          % (m, args.core, args.rounds, not args.no_tail, args.top_n, agrees,
             c.n, len(c.clauses), bt), flush=True)
    for solver in args.solver.split(","):
        t0 = time.time()
        if solver == "cadical":
            from pysat.solvers import Cadical195
            s = Cadical195(bootstrap_with=c.clauses)
            sat = s.solve()
            model = s.get_model() if sat else None
            s.delete()
            jac = False
        elif solver == "jacsat":
            from .circuit import solve_jacsat
            sat, model, dt = solve_jacsat(c)
            jac = True
        elif solver == "unified":
            from .circuit import solve_unified
            sat, model, dt = solve_unified(
                c, max_window_bits=args.window, max_chunks=args.chunks,
                max_lift_cols=args.lift_cols, max_lift_rows=args.lift_rows)
            jac = True
        else:
            raise SystemExit("solver? " + solver)
        dt = time.time() - t0
        if sat is None:
            print("result,solver=%s,sat=UNKNOWN,sec=%.2f" % (solver, dt), flush=True)
            continue
        if not sat:
            print("result,solver=%s,sat=UNSAT,sec=%.2f" % (solver, dt), flush=True)
            continue
        d = model_d(model, inst["d_lits"], jacsat=jac)
        nibs = ["".join(str(x) for x in model_bits(model, nb, jacsat=jac))
                for nb in inst["leak_lits"]]
        truth_nibs = [format(as_int(truth[i]["k_eff"]) >> 252, "04b")
                      for i in range(m)]
        c_true = [as_int(truth[i].get("c", 0)) for i in range(m)]
        c_mod = [sum(b << j for j, b in enumerate(model_bits(model, cl,
                                                            jacsat=jac)))
                 for cl in inst.get("counter_lits", [])]
        print("result,solver=%s,sat=SAT,sec=%.2f,leaks=%s,truth=%s,d_match=%s"
              " c=%s c_true=%s c_match=%s"
              % (solver, dt, nibs, truth_nibs, d == d_true,
                 c_mod[:8], c_true[:8],
                 c_mod == c_true if c_mod else None), flush=True)


def cmd_corpus(a):
    meta, public, truth = corpus.make(
        seed=a.seed, m=a.m, mask_bits=a.mask, mask_mode=a.mask_mode,
        grind=a.grind, low_s=not a.high_s, core=a.core, rounds=a.rounds)
    corpus.save(a.out, meta, public, truth)
    tops = {}
    for r in truth:
        tops[r["top4_drbg"]] = tops.get(r["top4_drbg"], 0) + 1
    print("saved", a.out, "m", a.m, "core", a.core, "rounds", a.rounds,
          "mask", a.mask, "top4_drbg_hist", tops)


def cmd_hnp(a):
    meta, public, truth = corpus.load(a.dir)
    m = min(a.m, len(public))
    t = [as_int(public[i]["r"]) * pow(as_int(public[i]["s"]), -1, N) % N
         for i in range(m)]
    u = [as_int(public[i]["z"]) * pow(as_int(public[i]["s"]), -1, N) % N
         for i in range(m)]
    # effective nonces reconstructed from the truth k_eff
    ks = [as_int(truth[i]["k_eff"]) for i in range(m)]
    if a.mode == "prefix":
        leaks = [k >> (256 - a.ell) for k in ks]
        r = hnp.recover_prefix(t, u, leaks, a.ell, N, tries=a.tries)
    else:
        r = hnp.recover_abs(t, u, 256 - a.ell, N, tries=a.tries)
    d_true = int(meta["d"], 16)
    print("hnp,mode=%s,m=%d,ell=%d,ok=%s,match=%s,tried=%s"
          % (a.mode, m, a.ell, r.ok, r.d == d_true, r.extra.get("checked")))


def cmd_matrix(a):
    for rounds in [int(x) for x in a.rounds.split(",")]:
        for m in [int(x) for x in a.m.split(",")]:
            ns = argparse.Namespace(**vars(a))
            ns.rounds, ns.m = rounds, m
            t0 = time.time()
            _build_and_solve(ns, pin_d=False, pin_full=True, pin_leak=False,
                             leak_zero=False, m=m)
            print("row,rounds=%d,m=%d,sec=%.1f" % (rounds, m, time.time() - t0),
                  flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["corpus", "verify", "invert", "leak",
                                    "matrix", "hnp", "amplifier"])
    ap.add_argument("--dir", default="_runs/c0")
    ap.add_argument("--out", default="_runs/c0")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--m", type=int, default=4)
    ap.add_argument("--rounds", type=int, default=64)
    ap.add_argument("--core", default="rfc6979",
                    choices=["rfc6979", "libsecp", "sha256", "hmac1"])
    ap.add_argument("--counter-bits", type=int, default=5,
                    help="free LE32 grind-counter bits for --core libsecp")
    ap.add_argument("--pin-counter", action="store_true",
                    help="pin the truth counter (else it is a SAT variable)")
    ap.add_argument("--top-n", type=int, default=None,
                    help="pin this many most-significant bits of d (amplifier); "
                         "0 = none, i.e. fully free d")
    ap.add_argument("--top-bits", default=None,
                    help="the known MSBs, right-aligned; omit to take truth "
                         "prefix. 0x-hex or decimal, e.g. --top-n 8 --top-bits 0x2b")
    ap.add_argument("--mask", type=int, default=4)
    ap.add_argument("--mask-mode", default="truncate",
                    choices=["truncate", "filter", "honest"])
    ap.add_argument("--grind", action="store_true")
    ap.add_argument("--high-s", action="store_true")
    ap.add_argument("--no-tail", action="store_true")
    ap.add_argument("--leak-zero", action="store_true")
    ap.add_argument("--solver", default="cadical")
    ap.add_argument("--ell", type=int, default=8)
    ap.add_argument("--tries", type=int, default=64)
    ap.add_argument("--window", type=int, default=None)
    ap.add_argument("--chunks", type=int, default=None)
    ap.add_argument("--lift-cols", type=int, default=None)
    ap.add_argument("--lift-rows", type=int, default=None)
    ap.add_argument("--mode", default="prefix", choices=["prefix", "abs"])
    a = ap.parse_args(argv)

    if a.cmd == "corpus":
        cmd_corpus(a)
    elif a.cmd == "hnp":
        cmd_hnp(a)
    elif a.cmd == "matrix":
        cmd_matrix(a)
    elif a.cmd == "verify":
        # load corpus, pin d and full nonce, expect SAT and a matching model
        meta, public, truth = corpus.load(a.dir)
        inst = build_signed(meta, public, truth, core=meta["core"],
                            rounds=meta["rounds"], pin_d=True, pin_leak=False,
                            m=min(a.m, len(public)), tail=not a.no_tail,
                            counter_bits=a.counter_bits,
                            pin_counter=a.pin_counter,
                            top_n=a.top_n, top_val=_num(a.top_bits))
        _solve_loaded(a, inst, meta, truth)
    elif a.cmd == "invert":
        # free d, every nonce bit pinned -> DRBG inversion
        _build_and_solve(a, pin_d=False, pin_full=True, pin_leak=False,
                         leak_zero=False, m=a.m)
    elif a.cmd == "leak":
        # free d, only the top nibble of each nonce pinned
        _build_and_solve(a, pin_d=False, pin_full=False,
                         pin_leak=not a.leak_zero, leak_zero=a.leak_zero,
                         m=a.m)
    elif a.cmd == "amplifier":
        # same instance as invert, but named: --top-n is mandatory
        if a.top_n is None:
            raise SystemExit("amplifier needs --top-n T (T <= 256; 0 = free d)")
        _build_and_solve(a, pin_d=False, pin_full=True, pin_leak=False,
                         leak_zero=False, m=a.m)


def _solve_loaded(a, inst, meta, truth):
    c = inst["cnf"]
    print("build,vars=%d,clauses=%d" % (c.n, len(c.clauses)), flush=True)
    from pysat.solvers import Cadical195
    t0 = time.time()
    s = Cadical195(bootstrap_with=c.clauses)
    sat = s.solve()
    print("result,sat=%s,sec=%.2f" % (sat, time.time() - t0), flush=True)


if __name__ == "__main__":
    main()
