import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import sweep_sat as S, ecdsa_ladder as L
from rfc6979lab import bdd as B
L.M_SIGS=1
inst=L.gen_instance(8)
cnf,_=L.build(8,1.0,inst)
n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
clauses=[tuple((v+1) if s else -(v+1) for v,s in cl) for cl in rows]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
# relevant = vars appearing
relevant=set(v for sc in scopes for v in sc)
lu=[v for v in S._lastuse_order(rows,scopes,n) if v in relevant]
print("n",n,"relevant",len(relevant),"order",len(lu), flush=True)
t=time.perf_counter()
r=B.solve_bdd_cnf(n, clauses, order=lu, verify=False)
print("bdd solved sat=",r.sat,"nodes=",r.node_count,"width=",r.width,"time=%.2fs"%(time.perf_counter()-t), flush=True)
if r.sat:
    model=r.model; print("model len",len(model) if model else None, flush=True)
    if model:
        d=sum((1<<j) for j in range(8) if model[j])
        print("d_hat",d,"d_true",inst[3],"match",d==inst[3], flush=True)
