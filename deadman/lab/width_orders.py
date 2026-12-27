"""Memory-lean bucket-elim width probe. Writes width_result.txt progressively.
Stores scopes as int-tuples (not frozensets), frees circuit after extracting.
"""
import sys, time, gc
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit, random
from collections import defaultdict
OUT = r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\width_result.txt"

def log(s):
    print(s, flush=True)
    with open(OUT, "a") as f: f.write(s + "\n")

def elim_width(scopes, order):
    occ = defaultdict(set)
    for fi, sc in enumerate(scopes):
        for v in sc: occ[v].add(fi)
    alive = bytearray(b'\x01') * len(scopes)
    sc = list(scopes)
    maxw = 0; maxvar = None; widths = []
    for var in order:
        bucket = [fi for fi in occ[var] if alive[fi]]
        if not bucket: continue
        scope = set()
        for fi in bucket: scope.update(sc[fi])
        scope.discard(var)
        for fi in bucket: alive[fi] = 0
        nf = tuple(scope); nid = len(sc); sc.append(nf); alive.append(1)
        for v in nf: occ[v].add(nid)
        w = len(scope); widths.append(w)
        if w > maxw: maxw = w; maxvar = var
    med = sorted(widths)[len(widths)//2] if widths else 0
    return maxw, maxvar, med

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
random.seed(1)
d = random.randrange(1, 2**256); z = random.randrange(1, 2**256)
open(OUT, "w").close()
log(f"=== width probe rounds={rounds} ===")
t = time.time()
c = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979", rounds=rounds, pin_d=False, m=1)
dset = set(c["d_lits"])
clauses = c["cnf"].clauses
nv = max((abs(l) for cl in clauses for l in cl), default=0)
# extract scopes as tuples, then free clauses
scopes = [tuple(abs(l) for l in cl) for cl in clauses]
del clauses, c; gc.collect()
log(f"built+extracted in {time.time()-t:.1f}s: vars={nv} scopes={len(scopes)} d_lits={len(dset)}")
nond = [v for v in range(1, nv+1) if v not in dset]
orders = {
  "d-last (derived-first)": nond + sorted(dset),
  "d-first (affine)":       sorted(dset) + nond,
}
for name, order in orders.items():
    t = time.time()
    mw, mv, med = elim_width(scopes, order)
    log(f"  [{name}] max_scope(width)={mw} at var {mv}, median={med}  ({time.time()-t:.1f}s)")
    gc.collect()
log("=== done ===")
