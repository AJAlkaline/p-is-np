import sys, time, heapq
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import sweep_sat as S
import ecdsa_ladder as L
import jacsat

def width_mindeg(n, clauses):
    scopes=[]
    for cl in clauses:
        scopes.append(tuple(sorted({v for v,s in cl})))
    order=S._mindegree_order(scopes, n)
    w,cost=S._induced_width(scopes, order)
    return w
for b in (8,10,12):
    try:
        inst=L.gen_instance(b)
    except Exception as e:
        print("b",b,"gen fail",e); continue
    for M in (1,2,4):
        L.M_SIGS=M
        try:
            cnf,_=L.build(b,1.0,inst)
        except Exception as e:
            print("b",b,"M",M,"build fail",e); continue
        n=cnf.nv; cls=cnf.cls
        w=width_mindeg(n+1, cls)
        print(f"b={b} M={M} vars={n} clauses={len(cls)} mindeg_width={w}", flush=True)
