import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import sweep_sat as S, ecdsa_ladder as L
for M in (1,2,3,4):
    L.M_SIGS=M
    inst=L.gen_instance(8)
    cnf,_=L.build(8,1.0,inst)
    rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
    n=cnf.nv; scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
    md=S._mindegree_order(scopes,n); wmd,_=S._induced_width(scopes,md)
    lu=S._lastuse_order(rows,scopes,n); wl,_=S._induced_width(scopes,lu)
    print(f"M={M} vars={n} cls={len(rows)} mindeg_width={wmd} lastuse_width={wl}", flush=True)
