import sys, time, heapq
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab.sha256_cnf import CNF, IV, _compress_py, compress
def build_sha(rounds):
    block=[(0x6A09E667+32*i)&0xFFFFFFFF for i in range(16)]
    h=[[(x>>i)&1 for i in range(32)] for x in IV]
    c=CNF(); msg=[[c.var() for _ in range(32)] for _ in range(16)]
    out=compress(c,h,msg,rounds=rounds)
    exp=_compress_py(IV,block,rounds=rounds)
    for wi,word in enumerate(out):
        for bi,lit in enumerate(word):
            want=(exp[wi]>>bi)&1
            if lit in (0,1): continue
            c.add_clause([lit if want else -lit])
    return c.n,c.clauses
def mindeg(n,clauses):
    adj=[set() for _ in range(n+1)]
    for cl in clauses:
        vs=[abs(l) for l in cl]; m=len(vs)
        for i in range(m):
            for j in range(i+1,m):
                a,b=vs[i],vs[j]
                if b not in adj[a]: adj[a].add(b); adj[b].add(a)
    heap=[(len(adj[v]),v) for v in range(1,n+1) if adj[v]]; heapq.heapify(heap)
    done=bytearray(n+1); maxw=0
    while heap:
        d,v=heapq.heappop(heap)
        if done[v] or len(adj[v])!=d: continue
        done[v]=1; maxw=max(maxw,d); nb=list(adj[v])
        for u in nb: adj[u].discard(v)
        for u in nb:
            au=adj[u]; au.update(nb); au.discard(u); heapq.heappush(heap,(len(au),u))
        adj[v]=set()
    return maxw
for r in (1,2,4):
    n,cl=build_sha(r); t=time.perf_counter(); w=mindeg(n,cl); print("sha r",r,"n",n,"mindeg width",w,"t",time.perf_counter()-t, flush=True)
