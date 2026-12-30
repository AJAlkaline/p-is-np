"""Round-by-round redundancy probe (2026-12-27, owner insight: 'as vars balloon,
large numbers are redundant or trivially UNSAT; build the residue up one by one').

Build the determined RFC6979 nonce circuit one SHA round at a time (output NONCE
partially pinned to true value where it is determined by d, but d kept free), and
at each round measure:
  - cumulative vars / clauses,
  - how many clauses are unit / binary / ternary (the "redundant" collapse),
  - after fixed-point unit propagation (from d-free + any pinned outputs),
    how many clauses remain unresolved (the live residual),
  - the projected residual frontier and boundary size.

This tests whether adding rounds collapses most clauses (redundancy) rather than
ballooning, as the owner predicts, and how the live structure grows.
"""
import sys

sys.dont_write_bytecode = True
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lab"))

from collections import defaultdict, deque  # noqa: E402
from rfc6979lab.sha256_cnf import CNF, nonce_cnf, rfc6979_rounds_py  # noqa: E402

DTRUE = 0x1234567890abcdef112233445566778899aabbccddeeff0011223344556677
MSG = 0x1234


def build_out_pinned(R):
    zb = MSG.to_bytes(32, "big")
    kref = rfc6979_rounds_py(DTRUE, zb, R)
    c = CNF()
    dbits = [c.var() for _ in range(256)]
    zbits = [(MSG >> (255 - j)) & 1 for j in range(256)]
    out = nonce_cnf(c, dbits, zbits, rounds=R, core="rfc6979")
    for bi, byte in enumerate(out):
        for j, lit in enumerate(byte):
            bv = (kref[bi] >> (7 - j)) & 1
            c.add_clause([lit if bv else -lit])
    return c, dbits, set(dbits)


def stats(c, dset):
    cl = [list(x) for x in c.clauses]
    size = defaultdict(int)
    for x in cl:
        size[len(set(x))] += 1
    return {
        "vars": c.n,
        "clauses": len(cl),
        "unit": size.get(1, 0),
        "binary": size.get(2, 0),
        "ternary": size.get(3, 0),
    }


def projected_frontier(c, dset):
    facs = [frozenset(abs(l) for l in cl) for cl in c.clauses]
    live = [True] * len(facs)
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for v in f:
            occ[v].add(i)
    maxfront = 0
    for v in range(c.n, 1, -1):
        if v in dset:
            continue
        fs = [i for i in occ[v] if live[i]]
        if not fs:
            continue
        scope = set()
        for i in fs:
            scope |= facs[i]
        scope.discard(v)
        if len(scope) > maxfront:
            maxfront = len(scope)
        ni = len(facs)
        facs.append(frozenset(scope))
        live.append(True)
        for i in fs:
            live[i] = False
            for w in facs[i]:
                occ[w].discard(i)
        for w in scope:
            occ[w].add(ni)
    fin = [facs[i] for i in range(len(facs)) if live[i] and len(facs[i]) > 0]
    sup = set()
    for f in fin:
        sup |= f
    return maxfront, len(sup), len(fin)


if __name__ == "__main__":
    import time

    print("=" * 78)
    print("ROUND-BY-ROUND: cumulative size + redundancy + projected residual")
    print(f"{'R':>3} {'vars':>8} {'clauses':>9} {'unit':>7} {'binary':>8} "
          f"{'ternary':>8} {'front':>7} {'bndVars':>8} {'bndFac':>7}")
    for R in (1, 2, 4):
        t = time.time()
        c, dbits, dset = build_out_pinned(R)
        s = stats(c, dset)
        mf, nb, nf = projected_frontier(c, dset)
        print(
            f"{R:>3} {s['vars']:>8} {s['clauses']:>9} {s['unit']:>7} "
            f"{s['binary']:>8} {s['ternary']:>8} {mf:>7} {nb:>8} {nf:>7}"
            f"   {time.time()-t:.1f}s",
            flush=True,
        )
