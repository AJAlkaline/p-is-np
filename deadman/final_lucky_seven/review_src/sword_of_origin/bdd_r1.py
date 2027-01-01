import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import circuit, sweep_sat as S
from rfc6979lab.bdd import BDDManager
random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=1,pin_d=False,m=1)
n=c["cnf"].n; clauses=[tuple(cl) for cl in c["cnf"].clauses]
rows=[[(abs(l)-1, l>0) for l in cl] for cl in clauses]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
order=S._lastuse_order(rows,scopes,n); seen=set(order); order=order+[v for v in range(n) if v not in seen]
print("n",n,"clauses",len(clauses),"order",len(order), flush=True)
t=time.perf_counter(); m=BDDManager(order); cap=3000000
factors={}; nid=0; occ={}
for cl in clauses:
    r=m.from_clause(cl); sc=tuple(sorted({abs(lit)-1 for lit in cl}))
    factors[nid]=(r,sc)
    for v in sc: occ.setdefault(v,set()).add(nid)
    nid+=1
print("roots built nodes",m.node_count,"t %.1f"%(time.perf_counter()-t), flush=True)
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
        print(f"CAP step {step}/{len(order)} nodes={m.node_count} t={time.perf_counter()-started:.1f}s", flush=True); break
    if step%2000==0:
        print("step",step,"nodes",m.node_count,"t %.1f"%(time.perf_counter()-started), flush=True)
print("done nodes",m.node_count,"left",len(factors),"t %.1f"%(time.perf_counter()-started), flush=True)
