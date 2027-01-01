import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import sweep_sat as S, ecdsa_ladder as L
from rfc6979lab.bdd import BDDManager
L.M_SIGS=1; inst=L.gen_instance(8); cnf,_=L.build(8,1.0,inst)
n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
clauses=[tuple((v+1) if s else -(v+1) for v,s in cl) for cl in rows]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
order=S._lastuse_order(rows,scopes,n)
seen=set(order); order=order+[v for v in range(n) if v not in seen]
t=time.perf_counter(); m=BDDManager(order)
factors={}; nid=0; occ={}
for cl in clauses:
    r=m.from_clause(cl); sc=tuple(sorted({abs(lit)-1 for lit in cl}))
    factors[nid]=(r,sc); 
    for v in sc: occ.setdefault(v,set()).add(nid)
    nid+=1
print("clause roots built nodes",m.node_count,"t %.2f"%(time.perf_counter()-t), flush=True)
steps=[]; started=time.perf_counter()
for v in order:
    fids=[f for f in occ.pop(v,()) if f in factors]
    if not fids: continue
    root=1
    for f in fids: root=m.and_(root, factors[f][0])
    out=m.exists_var(root,v)
    steps.append((v, root))
    for f in fids: del factors[f]
    sc=tuple(sorted(m.support_vars(out)))
    factors[nid]=(out,sc)
    for u in sc: occ.setdefault(u,set()).add(nid)
    nid+=1
print("elim done nodes",m.node_count,"t %.2f"%(time.perf_counter()-started),"left factors",len(factors), flush=True)
# final constants
final_roots=[r for r,sc in factors.values() if not sc]
print("final roots",final_roots, flush=True)
sat = all(r!=0 for r in final_roots)
print("SAT" if sat else "UNSAT", flush=True)
if sat:
    assign={}
    for v, root in reversed(steps):
        assign[v]=False
        ok=m.evaluate(root, assign)
        if not ok:
            assign[v]=True
            assert m.evaluate(root, assign), ("no extension", v)
    # verify original clauses
    sat_ok=True
    for cl in rows:
        if not any(assign.get(v,False)==s for v,s in cl): sat_ok=False; break
    d_hat=sum((1<<j) for j in range(8) if assign.get(j,False))
    print("clauses_ok",sat_ok,"d_hat",d_hat,"d_true",inst[3],"match",d_hat==inst[3], flush=True)
