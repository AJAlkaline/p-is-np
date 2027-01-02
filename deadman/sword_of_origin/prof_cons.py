import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import consolidation as C
from rfc6979lab.sha256_cnf import CNF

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
n,cl=mk_adder(64)
t=time.perf_counter(); factors=C.cnf_factors(n,cl); print("cnf_factors", time.perf_counter()-t)
t=time.perf_counter(); order=C.choose_order(factors); print("choose_order", time.perf_counter()-t, len(order))
t=time.perf_counter(); r=C.solve(factors, nvars=n, order=order); print("elim", time.perf_counter()-t, r.width)
