import sys,time
sys.path.insert(0,"/root/pinp/lab")
from collections import defaultdict
from rfc6979lab import corpus, circuit
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
# primal graph adjacency
adj=defaultdict(set)
for cl in cnf.clauses:
    vs=[abs(l)-1 for l in cl]
    for i in range(len(vs)):
        for j in range(i+1,len(vs)):
            adj[vs[i]].add(vs[j]); adj[vs[j]].add(vs[i])
print("vars",len(adj),"avgdeg",sum(len(a) for a in adj.values())/len(adj),flush=True)
# greedy min-fill elimination; track width = max(current neighbor count) over internal vars
import heapq
def missing(v, adjv):
    nb=list(adjv); cnt=0
    for i in range(len(nb)):
        ai=adj[nb[i]]
        for j in range(i+1,len(nb)):
            if nb[j] not in ai: cnt+=1
    return cnt
remaining=set(adj.keys())-D
t1=time.time(); maxw=0; done=0
# use min-degree as cheap proxy (exact min-fill too slow at this size); report resulting width
heap=[(len(adj[v]),v) for v in remaining]; heapq.heapify(heap)
while heap:
    d,v=heapq.heappop(heap)
    if v not in remaining: continue
    if d!=len(adj.get(v,())): 
        if v in remaining: heapq.heappush(heap,(len(adj.get(v,())),v))
        continue
    nb=adj[v]-{v}
    w=len(nb)
    if w>maxw: maxw=w
    # fill: connect neighbors
    for u in nb:
        adj[u].update(nb-{u})
        adj[u].discard(v)
    adj[v]=set()
    remaining.discard(v)
    for u in nb:
        if u in remaining: heapq.heappush(heap,(len(adj[u]),u))
    done+=1
    if done%200000==0: print("done",done,"maxw",maxw,"t",round(time.time()-t1),flush=True)
    if time.time()-t1>200: print("TIMEOUT done",done,"maxw",maxw,flush=True); break
print("MINDEGREE_WIDTH(elems over internal vars, excluding d)",maxw,"done",done,flush=True)
