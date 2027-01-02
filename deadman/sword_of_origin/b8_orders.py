import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import sweep_sat as S, ecdsa_ladder as L
L.M_SIGS=1; inst=L.gen_instance(8); cnf,_=L.build(8,1.0,inst)
n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
for name,fn in [("mindegree",lambda:S._mindegree_order(scopes,n)),("lastuse",lambda:S._lastuse_order(rows,scopes,n)),("minfill",lambda:S._minfill_order(scopes,n))]:
    t=time.perf_counter(); o=fn(); dt=time.perf_counter()-t
    w,c,j=S._induced_width(scopes,o)
    print(name,"time_order=%.2f"%dt,"width",w,"join",j,"cost~2^%.0f"%(w if w<60 else 60), flush=True)
