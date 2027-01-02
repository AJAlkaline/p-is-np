import sys, time, heapq
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import ecdsa_ladder as L

inst = L.gen_instance(8)
cnf, dv = L.build(8, 1.0, inst)
n = cnf.nv
adj=[set() for _ in range(n+1)]
for cl in cnf.cls:
    vs=[v+1 for v,s in cl]
    m=len(vs)
    for i in range(m):
        for j in range(i+1,m):
            a,b=vs[i],vs[j]
            if b not in adj[a]: adj[a].add(b); adj[b].add(a)
print("b8 vars",n,"clauses",len(cnf.cls),"edges",sum(len(a) for a in adj)//2, flush=True)
t=time.perf_counter()
heap=[(len(adj[v]),v) for v in range(1,n+1) if adj[v]]; heapq.heapify(heap)
done=bytearray(n+1); maxw=0; steps=0
while heap:
    d,v=heapq.heappop(heap)
    if done[v] or len(adj[v])!=d: continue
    done[v]=1; steps+=1; maxw=max(maxw,d)
    nb=list(adj[v])
    for u in nb: adj[u].discard(v)
    for u in nb:
        au=adj[u]; au.update(nb); au.discard(u)
        heapq.heappush(heap,(len(au),u))
    adj[v]=set()
    if steps%2000==0: print("step",steps,"maxw",maxw,"t",time.perf_counter()-t, flush=True)
print("mindegree done maxw",maxw,"time",time.perf_counter()-t, flush=True)
