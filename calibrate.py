#!/usr/bin/env python3
"""
calibrate.py — neutral-ground calibration: jacsat vs competition-grade
solvers (CaDiCaL via python-sat, CryptoMiniSat via pycryptosat) on
identical instances, identical hardware.

One measurement per invocation (shell `timeout` applies cleanly):

  python calibrate.py SOLVER FAMILY PARAM SEED
    SOLVER: jacsat | cadical | cms
    FAMILY: rand3 (param=n vars, unplanted, alpha=4.26)
            tseitin (param=vertices) | php (param=pigeons)
Prints one CSV row: solver,family,param,vars,clauses,result,seconds
"""
import random, sys, time

def gen_rand3(n, seed):
    """Unplanted uniform random 3-SAT at the phase ratio. The honest hard family:
    no planted solution, no structure promise — hardest for everyone."""
    rng = random.Random(seed)
    m = int(round(4.26 * n))
    seen = set()
    cls = []
    while len(cls) < m:
        vs = tuple(sorted(rng.sample(range(n), 3)))
        signs = tuple(rng.random() < .5 for _ in range(3))
        if (vs, signs) in seen: continue
        seen.add((vs, signs))
        cls.append(list(zip(vs, signs)))
    return cls, n

from clausegenerator import gen_tseitin_unsat, gen_pigeonhole_unsat

def gen(family, param, seed):
    if family == "rand3":   return gen_rand3(param, seed)
    if family == "tseitin": return gen_tseitin_unsat(param, seed)[:2]
    if family == "php":     return gen_pigeonhole_unsat(param)[:2]
    raise ValueError(family)

def pack(cls, n):
    pos = [0] * n
    neg = [0] * n
    for c, clause in enumerate(cls):
        for v, s in clause:
            (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << len(cls)) - 1, n

def dimacs_cls(cls):
    return [[(v + 1) if s else -(v + 1) for v, s in c] for c in cls]

def run_jacsat(cls, n):
    import jacsat
    return "SAT" if jacsat.solve(*pack(cls, n)) is not None else "UNSAT"

def run_cadical(cls, n):
    from pysat.solvers import Cadical195
    with Cadical195(bootstrap_with=dimacs_cls(cls)) as s:
        return "SAT" if s.solve() else "UNSAT"

def run_cms(cls, n):
    from pycryptosat import Solver
    s = Solver()
    s.add_clauses(dimacs_cls(cls))
    sat, _ = s.solve()
    return "SAT" if sat else "UNSAT"

SOLVERS = {"jacsat": run_jacsat, "cadical": run_cadical, "cms": run_cms}

def main():
    solver, family, param, seed = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    cls, n = gen(family, param, seed)
    t0 = time.time()
    result = SOLVERS[solver](cls, n)
    el = time.time() - t0
    print("%s,%s,%d,%d,%d,%s,%.4f" % (solver, family, param, n, len(cls), result, el))

if __name__ == "__main__":
    main()
