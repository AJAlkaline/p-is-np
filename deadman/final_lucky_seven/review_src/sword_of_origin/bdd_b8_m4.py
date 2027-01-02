import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import sweep_sat as S, ecdsa_ladder as L
from rfc6979lab.bdd import BDDManager

def bdd_bucket(M, b=8, cap=4000000):
    L.M_SIGS=M
    inst=L.gen_instance(b); cnf,_=L.build(b,1.0,inst)
    n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
    clauses=[tuple((v+1) if s else -(v+1) for v,s in cl) for cl in rows]
    scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
    order=S._lastuse_order(rows,scopes,n); seen=set(order); order=order+[v for v in range(n) if v not in seen]
    t=time.perf_counter(); m=BDDManager(order)
    factors={}; nid=0; occ={}
    for cl in clauses:
        r=m.from_clause(cl); sc=tuple(sorted({abs(lit)-1 for lit in cl}))
        factors[nid]=(r,sc)
        for v in sc: occ.setdefault(v,set()).add(nid)
        nid+=1
    steps=[]; started=time.perf_counter()
    for step,v in enumerate(order):
        fids=[f for f in occ.pop(v,()) if f in factors]
        if not fids: continue
        root=1
        for f in fids: root=m.and_(root, factors[f][0])
        out=m.exists_var(root,v); steps.append((v,root))
        for f in fids: del factors[f]
        sc=tuple(sorted(m.support_vars(out)))
        factors[nid]=(out,sc)
        for u in sc: occ.setdefault(u,set()).add(nid)
        nid+=1
        if m.node_count>cap:
            print(f"b={b} M={M}: CAP at step {step}/{len(order)} nodes={m.node_count} t={time.perf_counter()-started:.1f}s", flush=True); return None
    final=[r for r,sc in factors.values() if not sc]
    print(f"b={b} M={M}: nodes={m.node_count} final={final} time={time.perf_counter()-started:.1f}s", flush=True)
    return final, steps, m, inst, rows
print("M=4 b=8:"); r=bdd_bucket(4)
