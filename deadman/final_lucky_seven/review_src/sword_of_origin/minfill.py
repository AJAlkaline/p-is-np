import sys,time
sys.path.insert(0,"/root/pinp/lab")
import numpy as np
from collections import defaultdict
from rfc6979lab import corpus, circuit
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
# Build adjacency as python sets (bitset via int) for speed
N=max(abs(l) for cl in cnf.clauses for l in cl)  # 1-based max
adj=[0]*(N+1)  # bitset over var ids 0..N
for cl in cnf.clauses:
    vs=[abs(l)-1 for l in cl]
    for i in range(len(vs)):
        mask=0
        for j in range(len(vs)):
            if i!=j: mask|=1<<vs[j]
        adj[vs[i]]|=mask
print("built adj",flush=True)
# min-FILL greedy elimination (SamIam/MCS-lite): pick var minimizing fill among those with small degree; use degree-based candidates to bound cost
import heapq
remaining=set(range(N))-D
deg={v:adj[v].bit_count() for v in range(N)}
heap=[(deg[v],v) for v in remaining]; heapq.heapify(heap)
t1=time.time(); maxw=0; done=0
def fill_of(v):
    nb=adj[v]; c=0; x=nb
    # count missing edges among neighbors: pairs in nb not adjacent. approximate via sum of (|nb| - deg_within)
    n=bx=0
    m=nb
    while m:
        low=m&-m; u=low.bit_length()-1; m^=low
        within=(adj[u]&nb).bit_count()
        c+= (nb.bit_count()-1 - within)
    return c//2
while heap:
    d,v=heapq.heappop(heap)
    if v not in remaining: continue
    if d>deg.get(v,0):
        heapq.heappush(heap,(deg[v],v)); continue
    nb=adj[v]&~ (1<<v)
    w=nb.bit_count()
    if w>maxw: maxw=w
    # fill
    m=nb
    while m:
        low=m&-m; u=low.bit_length()-1; m^=low
        adj[u]|=nb; adj[u]&=~(1<<u); adj[u]&=~(1<<v)
    adj[v]=0
    remaining.discard(v)
    # push updated degrees of neighbors
    m=nb
    while m:
        low=m&-m; u=low.bit_length()-1; m^=low
        deg[u]=adj[u].bit_count()
        if u in remaining: heapq.heappush(heap,(deg[u],u))
    done+=1
    if done%300000==0: print("done",done,"maxw",maxw,"t",round(time.time()-t1),flush=True)
    if time.time()-t1>210: print("TIMEOUT done",done,"maxw",maxw,flush=True); break
print("MINDEG_FILL_WIDTH",maxw,"done",done,flush=True)
