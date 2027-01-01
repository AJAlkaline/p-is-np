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

def minfill_order(n, clauses):
    adj=[set() for _ in range(n+1)]; present=set()
    for cl in clauses:
        vs=[abs(l) for l in cl]; present.update(vs); m=len(vs)
        for i in range(m):
            for j in range(i+1,m):
                a,b=vs[i],vs[j]
                if b not in adj[a]: adj[a].add(b); adj[b].add(a)
    def fill(v):
        nb=list(adj[v]); miss=0
        for i,u in enumerate(nb):
            au=adj[u]
            for w in nb[i+1:]:
                if w not in au: miss+=1
        return miss
    heap=[]
    for v in present:
        heap.append((fill(v), len(adj[v]), v))
    heapq.heapify(heap)
    done=bytearray(n+1); order=[]; maxw=0
    while heap:
        f,d,v=heapq.heappop(heap)
        if done[v]: continue
        if len(adj[v])!=d: continue
        f2=fill(v)
        if f2!=f:
            heapq.heappush(heap,(f2,d,v)); continue
        done[v]=1; order.append(v); maxw=max(maxw,d)
        nb=list(adj[v])
        for u in nb: adj[u].discard(v)
        affected=set(nb)
        for u in nb:
            au=adj[u]; au.update(nb); au.discard(u)
            affected.update(au)
        for u in nb:
            suff=adj[u]; affected.update(suff)
        for u in affected:
            if not done[u] and u!=v:
                heapq.heappush(heap,(fill(u), len(adj[u]), u))
        adj[v]=set()
    return order, maxw

for r in (1,2):
    n,cl=build_sha(r); t=time.perf_counter(); order,w=minfill_order(n,cl); print("sha r",r,"n",n,"minfill width",w,"t",time.perf_counter()-t, flush=True)
