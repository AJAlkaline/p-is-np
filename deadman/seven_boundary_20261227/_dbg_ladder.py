import sys
sys.dont_write_bytecode = True
sys.path.insert(0, "../lab")
from rfc6979lab.sha256_cnf import CNF, nonce_cnf, rfc6979_rounds_py
from collections import defaultdict
import time

dtrue = 0x1234567890abcdef112233445566778899aabbccddeeff0011223344556677
msg = 0x1234
zb = msg.to_bytes(32, "big")

for R in (1, 2, 4, 8, 16):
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
    factors = []
    for cl in c.clauses:
        vs = frozenset(abs(l) for l in cl)
        factors.append(vs)
    facs = list(factors)
    live = [True] * len(facs)
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for v in f:
            occ[v].add(i)
    maxfront = 0
    t = time.time()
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
        newf = frozenset(scope)
        ni = len(facs)
        facs.append(newf)
        live.append(True)
        for i in fs:
            live[i] = False
            for w in facs[i]:
                occ[w].discard(i)
        for w in newf:
            occ[w].add(ni)
    fin = [facs[i] for i in range(len(facs)) if live[i] and len(facs[i]) > 0]
    deg = defaultdict(int)
    for f in fin:
        for v in f:
            deg[v] += 1
    support = set()
    for f in fin:
        support |= f
    print(
        f"R={R:2d}: vars={c.n} maxfront={maxfront} "
        f"residual_boundary_vars={len(support)} "
        f"residual_factors={len(fin)} "
        f"max_deg_per_boundary={max(deg.values()) if deg else 0} "
        f"all_in_d={support <= dset} time={time.time()-t:.1f}s"
    )
