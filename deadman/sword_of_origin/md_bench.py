import sys, time, heapq
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab.sha256_cnf import CNF
from rfc6979lab import consolidation as C
import jacsat

def ripple(c,a,b):
    carry=0; out=[]
    for x,y in zip(a,b):
        xy=c.XOR(x,y); out.append(c.XOR(xy,carry)); carry=c.OR(c.AND(x,y), c.AND(carry,xy))
    return out
def mk_adder(n):
    c=CNF(); A=[c.var() for _ in range(n)]; B=[c.var() for _ in range(n)]
    s=ripple(c,A,B)
    for i in range(n): c.add_clause([s[i] if ((0xA5A5A5A5>>i)&1) else -s[i]])
    return c.n,c.clauses
def mk_arx(width):
    c=CNF(); a=[c.var() for _ in range(width)]; b=[c.var() for _ in range(width)]
    s=ripple(c,a,b); rot=[s[(i-3)%width] for i in range(width)]
    out=[c.XOR(rot[i], b[(i-1)%width]) for i in range(width)]
    for i in range(width): c.add_clause([out[i] if ((0xA5>>i)&1) else -out[i]])
    return c.n,c.clauses

def fast_mindegree(factors, n):
    adj=[set() for _ in range(n+1)]; present=set()
    for rel in factors:
        sc=rel.scope; present.update(sc)
        for i,v in enumerate(sc):
            for u in sc[i+1:]:
                if u not in adj[v]: adj[v].add(u); adj[u].add(v)
    heap=[(len(adj[v]),v) for v in present]; heapq.heapify(heap)
    done=bytearray(n+1); order=[]; maxw=0
    while heap:
        d,v=heapq.heappop(heap)
        if done[v] or len(adj[v])!=d: continue
        done[v]=1; order.append(v)
        nb=list(adj[v]); maxw=max(maxw,d)
        for u in nb: adj[u].discard(v)
        for u in nb:
            au=adj[u]; au.update(nb); au.discard(u)
            heapq.heappush(heap,(len(au),u))
        adj[v]=set()
    return order, maxw

for nm,b in [("adder64",lambda:mk_adder(64)),("arx16",lambda:mk_arx(16))]:
    n,cl=b(); factors=C.cnf_factors(n,cl)
    t=time.perf_counter(); order,mw=fast_mindegree(factors,n); to=time.perf_counter()-t
    t=time.perf_counter(); r=C.solve(factors,nvars=n,order=order); te=time.perf_counter()-t
    print(f"{nm} n={n} mindeg_order={to:.3f}s maxdeg={mw} solve={te:.3f}s width={r.width} sat={r.sat}", flush=True)
