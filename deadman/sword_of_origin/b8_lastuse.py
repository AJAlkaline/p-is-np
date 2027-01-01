import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import sweep_sat as S, ecdsa_ladder as L
inst=L.gen_instance(8); cnf,_=L.build(8,1.0,inst)
clauses=[[ (v, s) for v,s in cl] for cl in cnf.cls]
n=cnf.nv; rows=clauses
scopes=[]; 
for cl in rows:
    vs=sorted({v for v,s in cl}); scopes.append(tuple(vs))
t=time.perf_counter()
last=S._lastuse_order(rows, scopes, n); t1=time.perf_counter()
w,c=S._induced_width(scopes,last); t2=time.perf_counter()
print("b8 lastuse width",w,"order_t",t1-t,"width_t",t2-t1, flush=True)
