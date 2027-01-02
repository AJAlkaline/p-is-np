import sys,time,heapq
sys.path.insert(0,"/root/pinp/lab")
from collections import defaultdict
rounds,m=int(sys.argv[1]),int(sys.argv[2])
from rfc6979lab import corpus, circuit
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
adj=defaultdict(set)
for cl in cnf.clauses:
    vs=[abs(l)-1 for l in cl]
    for i in range(len(vs)):
        a=adj[vs[i]]
        for j in range(len(vs)):
            if i!=j: a.add(vs[j])
print(f"r={rounds} m={m} adj vars={len(adj)}",flush=True)
remaining=set(adj.keys())-D
deg={v:len(adj[v]) for v in adj}
heap=[(deg[v],v) for v in remaining]; heapq.heapify(heap)
t1=time.time(); maxw=0; done=0
while heap:
    d,v=heapq.heappop(heap)
    if v not in remaining: continue
    if d!=len(adj[v]):
        heapq.heappush(heap,(len(adj[v]),v)); continue
    nb=adj[v]-{v}; w=len(nb)
    if w>maxw: maxw=w
    for u in nb:
        adj[u].update(nb-{u}); adj[u].discard(v)
    adj[v]=set(); remaining.discard(v)
    for u in nb:
        if u in remaining: heapq.heappush(heap,(len(adj[u]),u))
    done+=1
    if done%400000==0: print("done",done,"maxw",maxw,"t",round(time.time()-t1),flush=True)
    if time.time()-t1>200: print("TIMEOUT done",done,"maxw",maxw,flush=True); break
print(f"FINAL r={rounds} m={m} MINDEG_FILL_WIDTH={maxw} done={done}",flush=True)
