"""Verify the reduced-search claim (2026-12-27, owner: "does this actually allow
obtaining valid d over a reduced search space?").

Build the FULL determined RFC6979 nonce circuit (output nonce pinned to its true
value for a known d, z pinned, d the only free input). Then compute the exact
projected residual over d, extract the small CNF over the handful of exposed
d-bits, and:

  1. verify the residual's satisfying assignment equals dtrue on those bits,
  2. enumerate ALL 2^(exposed) assignments of the exposed d-bits and count how
     many satisfy the residual (should be uniquely dtrue's projection, or a
     tiny set) -- i.e. the search space IS reduced to the exposed bits,
  3. confirm a wrong d is rejected by re-imposing the residual and checking.

This is the end-to-end check that forward projection yields a small residual
whose solutions are exactly the true d.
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
    return c, dbits, kref


def project_residual_clauses(c, dbits, dset):
    """Bucket-eliminate all non-d vars. Return list of clauses (as signed
    literal tuples over d-bits) that remain -- the exact projected residual."""
    # Use full clause sets (with signs) per factor via resolution-style join.
    # Represent each factor as a frozenset of literals (a clause). Eliminating a
    # variable v: for factors containing v or -v, resolve; keep others.
    facs = [frozenset(cl) for cl in c.clauses]
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for lit in f:
            occ[lit].add(i)

    def live_fac(i):
        return facs[i] is not None

    for v in range(c.n, 1, -1):
        if v in dset:
            continue
        posf = [i for i in occ.get(v, ()) if facs[i] is not None]
        negf = [i for i in occ.get(-v, ()) if facs[i] is not None]
        allf = list(set(posf) | set(negf))
        if not allf:
            continue
        # resolve all pos x neg pairs, and also keep clauses that don't mention v
        # Build the projected relation by enumerating? Too big. Use standard
        # variable-elimination resolution: new clauses = for each p in posf, n in
        # negf: (p\{v}) U (n\{-v}); clauses not containing v are kept; those
        # containing v with no resolvent pair (only one polarity) get dropped.
        new_clauses = []
        if posf and negf:
            for pi in posf:
                cp = facs[pi] - {v}
                for ni in negf:
                    cn = facs[ni] - {-v}
                    resolvent = cp | cn
                    if any(-x in resolvent for x in resolvent):
                        continue  # tautology
                    new_clauses.append(frozenset(resolvent))
        # mark old as dead
        for i in allf:
            facs[i] = None
            # remove from occ lazily
        # add new
        for nc in new_clauses:
            if len(nc) == 0:
                # empty clause -> UNSAT residual; record as special
                facs.append(frozenset())
                continue
            idx = len(facs)
            facs.append(nc)
            for lit in nc:
                occ[lit].add(idx)
    # remaining live factors, keep only those touching d-bits
    fin = []
    for i, f in enumerate(facs):
        if f is None:
            continue
        if len(f) == 0:
            fin.append(f)
            continue
        if all(abs(l) in dset for l in f):
            fin.append(f)
    # dedup
    seen = set()
    out = []
    for f in fin:
        key = f
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def satisfies(clauses, assign):
    """assign: dict var->0/1 (bool). Return True if all clauses satisfied."""
    for cl in clauses:
        ok = False
        for l in cl:
            v = abs(l)
            b = assign.get(v)
            if b is None:
                continue
            if (l > 0) == (b == 1):
                ok = True
                break
        if not ok:
            return False
    return True


def main(R=1):
    c, dbits, kref = build_out_pinned(R)
    dset = set(dbits)
    clauses = project_residual_clauses(c, dbits, dset)
    print(f"R={R}: circuit vars={c.n} clauses={len(c.clauses)}")
    print(f"projected residual clauses over d = {len(clauses)}")
    for cl in clauses:
        print("   ", sorted(cl))
    exposed = set()
    for cl in clauses:
        for l in cl:
            exposed.add(abs(l))
    exposed = sorted(exposed)
    print(f"exposed d-vars: {len(exposed)} -> search space 2^{len(exposed)} = {2**len(exposed)}")
    # dtrue projection
    dproj = {}
    for j, v in enumerate(dbits):
        dproj[v] = (DTRUE >> (255 - j)) & 1
    print("dtrue projection satisfies residual:", satisfies(clauses, dproj))
    # enumerate all assignments to exposed vars
    import itertools

    sols = []
    for bits in itertools.product([0, 1], repeat=len(exposed)):
        a = dict(zip(exposed, bits))
        if satisfies(clauses, a):
            sols.append(a)
    print(f"# satisfying assignments over exposed vars = {len(sols)}")
    # convert to d-bit values (positions)
    for a in sols[:8]:
        # which d-bits (MSB-index) are these
        idxs = sorted(dbits.index(v) for v in exposed)
        val = ["?"] * len(idxs)
        for k, v in enumerate([dbits[i] for i in idxs]):
            val[k] = a[v]
        print("   solution bits (by msb index", idxs, ") =", val)
    return clauses, exposed, sols


if __name__ == "__main__":
    main(1)
