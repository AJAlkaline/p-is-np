"""fixedpoint.py -- the class fixed point as a SAT instance, and its exponent.

`derive.py` scans the image of the read mask: 2**b candidates, one truncated
DRBG evaluation each.  This module asks the other question -- can CDCL search
the *same* b bits with clauses, and does that beat 2**b?

The formula is `build_signed` with one addition: the visible bytes of d are
either pinned to a class (a lane) or a chosen subset of them is left free.
Freeing t of the b class bits keeps the other 256-t d bits free, so this is not
a "2**t candidate" instance in disguise -- the solver must still dispose of
the full arithmetic; it only stops being told the answer.

    lane        t = 0    one class: the planted check (per-lane floor)
    subset      t > 0    t class bits free, random positions, fixed seed
    unpinned    t = b    the whole class space

Time(t) is fitted as T0 * 2**(alpha*t); alpha is what decides the hybrid:

    scan   2**b * c_h        (derive.py; loads of independent hashes)
    sat    T0 * 2**(alpha*b)  (this file; one coupled search)

SAT wins when alpha < 1 by enough margin in the constants, which is a
measurement, not a thesis.  See `analysis/MEASUREMENTS.md` §9.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import threading
import time

from .crypto import N, G, ec_mul
from .corpus import make
from .circuit import build_signed, model_d, as_int

_HERE = os.path.dirname(os.path.abspath(__file__))


# ------------------------------------------------------------------ the mask
def visible_bytes(rounds: int):
    """Same law as derive.py, kept here so the module stands alone."""
    if rounds <= 0:
        return []
    if rounds < 9:
        return [31]
    last = min(31, 4 * (rounds - 8) - 2)
    return list(range(last + 1)) + ([31] if last < 31 else [])


def class_positions(rounds: int):
    """d_lits indices (0 = MSB) of the b visible bits, in mask order."""
    return [8 * b + k for b in visible_bytes(rounds) for k in range(8)]


# ------------------------------------------------------------------- build
def build_lane(rounds: int, m: int, *, free_positions=(), corpus_seed=0,
               drag_seed=0):
    """CNF for `corpus.make(..., core=libsecp, rounds=rounds)` with the class
    bits in `free_positions` (indices into class_positions) left free and the
    rest pinned to the planted class.  Nonce and counter are pinned, so the
    only open question is the class itself -- exactly what a scan answers."""
    meta, pub, truth = make(seed=corpus_seed, m=m, mask_bits=0, grind=True,
                            low_s=True, core="libsecp", rounds=rounds)
    # pin_full stays False: the nonce is the *output* of the hash, i.e. the
    # thing a class scan computes.  Pinning it would leave only arithmetic.
    # The counter is pinned (its 5 bits are a separate, cheap dimension).
    inst = build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                        pin_full=False, m=m, tail=True, counter_bits=5,
                        pin_counter=True)
    d = as_int(meta["d"])
    pos = class_positions(rounds)
    free = set(free_positions)
    for j, p in enumerate(pos):
        if j not in free:
            lit = inst["d_lits"][p]
            bit = (d >> (255 - p)) & 1
            inst["cnf"].add_clause([lit if bit else -lit])
    inst.update(rounds=rounds, m=m, b=len(pos), free=len(free), d_truth=d,
                positions=pos)
    return inst


# ------------------------------------------------------------------ solve
def time_lane(inst, cap_conf: int, solver_name="cadical"):
    """(sat, sec, stats, why) with a *conflict* cap; sat=None when capped.

    Conflict budgets are used rather than wall caps because the pysat
    CaDiCaL interrupt is unreliable on Windows, and because conflicts are
    the machine-independent unit of search anyway.
    """
    from pysat.solvers import Cadical195
    s = Cadical195(bootstrap_with=inst["cnf"].clauses)
    s.conf_budget(int(cap_conf))
    t0 = time.time()
    sat = s.solve_limited()
    sec = time.time() - t0
    st = s.accum_stats()
    s.delete()
    why = "done" if sat is not None else "cap"
    return (None if sat is None else bool(sat)), sec, st, why


def pick_free(b: int, t: int, seed: int):
    rng = random.Random(seed)
    return sorted(rng.sample(range(b), t))


def sweep(rounds: int, ts, cap_s: float, m=1, seed=11, verbose=True):
    out = []
    for t in ts:
        free = pick_free(8 * len(visible_bytes(rounds)), t, seed) if t else []
        inst = build_lane(rounds, m, free_positions=free,
                          corpus_seed=0, drag_seed=seed)
        sat, sec, st, why = time_lane(inst, cap_s)
        row = dict(rounds=rounds, m=m, b=inst["b"], t=t, cap=cap_s,
                   verdict=("SAT" if sat else ("CAP" if sat is None else "UNSAT")),
                   sec=None if sat is None else round(sec, 2),
                   conflicts=st.get("conflicts"), decisions=st.get("decisions"),
                   propagations=st.get("propagations"),
                   free=free[:12])
        out.append(row)
        if verbose:
            print("r=%-2d b=%-3d t=%-3d %-5s %s  conflicts=%s decisions=%s"
                  % (rounds, inst["b"], t, row["verdict"],
                     ("%8.2fs" % sec) if sat is not None else "  >cap ",
                     st.get("conflicts"), st.get("decisions")), flush=True)
    return out


def fit_alpha(rows):
    """Least squares on log2(sec) vs t, for solved rows with t >= 4."""
    pts = [(r["t"], math.log2(r["sec"])) for r in rows
           if r["verdict"] == "SAT" and r["sec"] and r["t"] >= 4]
    if len(pts) < 2:
        return None, None
    n = len(pts)
    sx = sum(x for x, _ in pts)
    sy = sum(y for _, y in pts)
    sxx = sum(x * x for x, _ in pts)
    sxy = sum(x * y for x, y in pts)
    den = n * sxx - sx * sx
    if den == 0:
        return None, None
    a = (n * sxy - sx * sy) / den
    b = (sy - a * sx) / n
    return a, 2 ** b


# --------------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["lane", "sweep", "alpha"], nargs="?",
                    default="sweep")
    ap.add_argument("--rounds", type=int, default=9)
    ap.add_argument("--m", type=int, default=1)
    ap.add_argument("--t", type=int, default=None, help="free class bits")
    ap.add_argument("--caps", default="2000,20000,200000",
                    help="conflict budgets, comma")
    ap.add_argument("--ts", default="0,4,8,12,16,20,24,28,32")
    ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    caps = [float(x) for x in a.caps.split(",")]

    if a.cmd == "lane":
        t = 0 if a.t is None else a.t
        rows = sweep(a.rounds, [t], caps[0], a.m)
        print(json.dumps(rows[0]))
        return 0

    if a.cmd == "sweep":
        ts = [int(x) for x in a.ts.split(",")]
        rows = []
        for cap in caps:
            rows = sweep(a.rounds, ts, cap, a.m, verbose=True)
            if all(r["verdict"] != "CAP" for r in rows):
                break
            print("  (cap %.0fs hit; retrying the whole sweep at the next cap)"
                  % cap, flush=True)
        alpha, T0 = fit_alpha(rows)
        if alpha is not None:
            print("  fit: alpha=%.3f  T0=%.2fs  (T(t)=T0*2**(alpha*t))"
                  % (alpha, T0))
        if a.out:
            with open(a.out, "w") as f:
                json.dump({"rows": rows, "alpha": alpha, "T0": T0,
                           "machine": os.environ.get("COMPUTERNAME", "?")},
                          f, indent=1)
            print("  wrote", a.out)
        return 0

    if a.cmd == "alpha":
        rows9 = sweep(9, [0, 4, 8, 12, 16, 20, 24, 28, 32], caps[-1], a.m,
                      verbose=True)
        alpha, T0 = fit_alpha(rows9)
        rows10 = sweep(10, [0, 8, 16, 24, 32, 40], caps[-1], a.m, verbose=True)
        print("  alpha(r9) = %s   T0 = %s" % (alpha, T0))
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
