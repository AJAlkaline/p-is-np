import sys,time
sys.path.insert(0,"/root/pinp/lab")
import heapq
rounds,m=int(sys.argv[1]),int(sys.argv[2])
from rfc6979lab import corpus, circuit
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
N=max(abs(l) for cl in cnf.clauses for l in cl)
adj=[0]*(N+1)
for cl in cnf.clauses:
    vs=[abs(l)-1 for l in cl]
    for i in range(len(vs)):
        mm=0
        for j in range(len(vs)):
            if i!=j: mm|=1<<vs[j]
        adj[vs[i]]|=mm
print(f"r={rounds} m={m} built adj vars={N}",flush=True)
remaining=set(range(N))-D
deg=[adj[v].bit_count() for v in range(N)]
heap=[(deg[v],v) for v in remaining]; heapq.heapify(heap)
t1=time.time(); maxw=0; done=0
while heap:
    d,v=heapq.heappop(heap)
    if v not in remaining: continue
    if d>deg[v]:
        heapq.heappush(heap,(deg[v],v)); continue
    nb=adj[v]&~(1<<v); w=nb.bit_count()
    if w>maxw: maxw=w
    mm=nb
    while mm:
        low=mm&-mm; u=low.bit_length()-1; mm^=low
        adj[u]|=nb; adj[u]&=~(1<<u); adj[u]&=~(1<<v)
    adj[v]=0; remaining.discard(v)
    mm=nb
    while mm:
        low=mm&-mm; u=low.bit_length()-1; mm^=low
        deg[u]=adj[u].bit_count()
        if u in remaining: heapq.heappush(heap,(deg[u],u))
    done+=1
    if done%300000==0: print("done",done,"maxw",maxw,"t",round(time.time()-t1),flush=True)
    if time.time()-t1>220: print("TIMEOUT done",done,"maxw",maxw,"remaining",len(remaining),flush=True); break
print(f"FINAL r={rounds} m={m} MINDEG_FILL_WIDTH={maxw} done={done} remain={len(remaining)}",flush=True)
