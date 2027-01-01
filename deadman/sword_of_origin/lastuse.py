import sys,time
sys.path.insert(0,"/root/pinp/lab")
from collections import defaultdict
from rfc6979lab import corpus, circuit
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
# creation(order) = var id order. topological elimination: process vars in id order, but a var can only be eliminated after all its clauses seen -> do LAST-USE order by clause index, which for creation-order build == approx topological
# Build clause list; for each var, last clause index it appears in
last={}
clauses=[tuple(abs(l)-1 for l in cl) for cl in cnf.clauses]
for ci,vs in enumerate(clauses):
    for v in vs: last[v]=ci
# order internal vars by last occurrence ascending == eliminate as soon as fully "seen" == streaming
order=sorted((v for v in last if v not in D), key=lambda v:last[v])
print("vars",len(last),"internal",len(order),flush=True)
# adjacency (primal)
adj=defaultdict(set)
for vs in clauses:
    for i in range(len(vs)):
        for j in range(i+1,len(vs)):
            adj[vs[i]].add(vs[j]); adj[vs[j]].add(vs[i])
t1=time.time(); maxw=0
removed=set()
for k,v in enumerate(order):
    nb=adj[v]-removed-{v}
    w=len(nb)
    if w>maxw: maxw=w
    for u in nb:
        adj[u].update(nb-{u}); adj[u].discard(v)
    adj[v]=set(); removed.add(v)
    if k%300000==0: print("k",k,"maxw",maxw,"t",round(time.time()-t1),flush=True)
    if time.time()-t1>200: print("TIMEOUT k",k,"maxw",maxw,flush=True); break
print("LASTUSE_WIDTH",maxw,"processed",len(removed),flush=True)
