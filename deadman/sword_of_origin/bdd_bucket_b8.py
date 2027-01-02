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
# pad any missing
seen=set(order); order=order+[v for v in range(n) if v not in seen]
t=time.perf_counter(); m=BDDManager(order)
froots=[]; fscope=[]
for cl in clauses:
    r=m.from_clause(cl)
    # support from clause vars
    vs=tuple(sorted({abs(lit)-1 for lit in cl}))
    froots.append(r); fscope.append(vs)
print("clause roots built nodes",m.node_count,"t %.2f"%(time.perf_counter()-t), flush=True)
factors={i:(froots[i], fscope[i]) for i in range(len(froots))}
occ={}
for i,(r,sc) in enumerate(factors.values()):
    for v in sc: occ.setdefault(v,set()).add(i)
nid=len(froots); started=time.perf_counter(); maxnodes=0
for step,v in enumerate(order):
    fids=[f for f in occ.pop(v,()) if f in factors]
    if not fids: continue
    roots=[factors[f][0] for f in fids]
    root=1
    for r in roots: root=m.and_(root,r)
    out=m.exists_var(root,v)
    for f in fids: del factors[f]
    sc=tuple(sorted(m.support_vars(out)))
    factors[nid]=(out,sc); 
    for u in sc: occ.setdefault(u,set()).add(nid)
    nid+=1
    if m.node_count>maxnodes: maxnodes=m.node_count
    if step%100==0 or m.node_count>3000000:
        print("step",step,"/",len(order),"nodes",m.node_count,"factors",len(factors),"t %.1f"%(time.perf_counter()-started), flush=True)
    if m.node_count>3000000:
        print("CAP"); break
print("done step",step,"nodes",m.node_count,"max",maxnodes,"t %.1f"%(time.perf_counter()-started), flush=True)
