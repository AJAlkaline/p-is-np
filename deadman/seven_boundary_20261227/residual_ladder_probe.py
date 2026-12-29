"""Residual-ladder probe (2026-12-27, owner insight #2): the DECISIVE test.

Owner: you don't need the full ROBDD; you need one chain of valid residuals,
expanding over all N input bits. If the circuit is fully determined (pinned to
every other input r,s,z + Q, or the whole circuit), only 7 clauses per boundary
variable are non-redundant; the rest reduce to already-fixed input bits or are
UNSAT-prunable.

This builds the determined RFC6979 nonce circuit (rounds R, output NONCE pinned
to its true value for a known d, z pinned so d is the only free input), then
computes the EXACT projected residual over d by bucket-eliminating all internal
gate variables (reverse order). It reports:

  maxfront            : max scope (width) reached while eliminating internals
                        == the CONSTRUCTION COST of the residual,
  residual_boundary   : number of d-bits the residual actually depends on,
  residual_factors    : number of irreducible factors (clauses) in the residual,
  max_deg_per_var     : max number of residual clues touching one boundary bit
                        (the owner's '<=7 irreducible clauses per boundary var'),
  all_in_d            : residual uses only d-bits (no leftover internal vars).

Interpretation: if residual_boundary stays tiny and max_deg<=7 while maxfront
grows ~linearly (not exponentially) in R, the owner's chain is a genuine
polynomial-size residual whose only open question is bounding maxfront.

Pure stdlib, `python -B`.
"""
import sys

sys.dont_write_bytecode = True
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lab"))

from collections import defaultdict  # noqa: E402
from rfc6979lab.sha256_cnf import CNF, nonce_cnf, rfc6979_rounds_py  # noqa: E402

DTRUE = 0x1234567890abcdef112233445566778899aabbccddeeff0011223344556677
MSG = 0x1234


def projected_residual(R, dtrue=DTRUE, msg=MSG):
    zb = msg.to_bytes(32, "big")
    kref = rfc6979_rounds_py(dtrue, zb, R)
    c = CNF()
    dbits = [c.var() for _ in range(256)]
    zbits = [(msg >> (255 - j)) & 1 for j in range(256)]
    out = nonce_cnf(c, dbits, zbits, rounds=R, core="rfc6979")
    for bi, byte in enumerate(out):
        for j, lit in enumerate(byte):
            bv = (kref[bi] >> (7 - j)) & 1
            c.add_clause([lit if bv else -lit])
    dset = set(dbits)
    facs = [frozenset(abs(l) for l in cl) for cl in c.clauses]
    live = [True] * len(facs)
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for v in f:
            occ[v].add(i)
    maxfront = 0
    for v in range(c.n, 1, -1):        # eliminate internals, keep d as boundary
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
    deg = defaultdict(int)
    for f in fin:
        for v in f:
            deg[v] += 1
    return {
        "maxfront": maxfront,
        "residual_boundary": len(sup),
        "residual_factors": len(fin),
        "max_deg_per_var": max(deg.values()) if deg else 0,
        "all_in_d": sup <= dset,
    }


if __name__ == "__main__":
    import time

    print("=" * 78)
    print("PROJECTED RESIDUAL OVER d — determined RFC6979 nonce circuit")
    print(f"{'R':>3} {'maxfront':>9} {'residBndVars':>13} {'residFactors':>13} "
          f"{'maxDeg/bvar':>12} {'allInD':>7} {'time':>7}")
    for R in (1, 2, 4, 8, 16):
        t = time.time()
        try:
            r = projected_residual(R)
        except Exception as e:
            print(f"{R:>3}  error: {e}")
            continue
        print(
            f"{R:>3} {r['maxfront']:>9} {r['residual_boundary']:>13} "
            f"{r['residual_factors']:>13} {r['max_deg_per_var']:>12} "
            f"{str(r['all_in_d']):>7} {time.time()-t:>6.1f}s",
            flush=True,
        )
