import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman")
import sweep_sat as S, ecdsa_ladder as L
L.M_SIGS=1
inst=L.gen_instance(8)
cnf,_=L.build(8,1.0,inst)
n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
clauses=[tuple((v+1) if s else -(v+1) for v,s in cl) for cl in rows]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
lu=S._lastuse_order(rows,scopes,n); lu_set=set(lu); lu=lu+[v for v in range(n) if v not in lu_set]
from lab.rfc6979lab.bdd import BDDManager
def build(order, cap=500000):
    t=time.perf_counter()
    m=BDDManager(order)
    roots=list(m.from_cnf(n, clauses))
    root=1
    for i, r in enumerate(roots):
        root=m.and_(root, r)
        if m.node_count>cap:
            return m.node_count, time.perf_counter()-t, i
        if i%1000==0 and i:
            print("  i",i,"nodes",m.node_count,"t %.1f"%(time.perf_counter()-t), flush=True)
    return m.node_count, time.perf_counter()-t, len(roots)
print("numeric order...", flush=True)
print(build(list(range(n)), cap=300000))
print("lastuse order...", flush=True)
print(build(lu, cap=300000))
