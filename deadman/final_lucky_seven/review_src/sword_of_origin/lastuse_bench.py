import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab.sha256_cnf import CNF
from rfc6979lab import consolidation as Cs
import jacsat

def ripple(c,a,b):
    carry=0; out=[]
    for x,y in zip(a,b):
        xy=c.XOR(x,y); out.append(c.XOR(xy,carry)); carry=c.OR(c.AND(x,y), c.AND(carry,xy))
    return out

def mk_adder(nbits):
    c=CNF(); A=[c.var() for _ in range(nbits)]; B=[c.var() for _ in range(nbits)]
    s=ripple(c,A,B)
    for i in range(nbits): c.add_clause([s[i] if ((0xA5A5A5A5>>i)&1) else -s[i]])
    return c.n,c.clauses

def mk_parity(nbits):
    c=CNF(); xs=[c.var() for _ in range(nbits)]; acc=xs[0]
    for x in xs[1:]: acc=c.XOR(acc,x)
    c.add_clause([acc]); return c.n,c.clauses

def mk_arx(width):
    c=CNF(); a=[c.var() for _ in range(width)]; b=[c.var() for _ in range(width)]
    s=ripple(c,a,b); rot=[s[(i-3)%width] for i in range(width)]
    out=[c.XOR(rot[i], b[(i-1)%width]) for i in range(width)]
    for i in range(width): c.add_clause([out[i] if ((0xA5>>i)&1) else -out[i]])
    return c.n,c.clauses

def mk_sha(rounds):
    from rfc6979lab.sha256_cnf import IV,_compress_py,compress
    block=[(0x6A09E667+32*i)&0xFFFFFFFF for i in range(16)]
    h=[[(x>>i)&1 for i in range(32)] for x in IV]
    c=CNF(); msg=[[c.var() for _ in range(32)] for _ in range(16)]
    out=compress(c,h,msg,rounds=rounds)
    exp=_compress_py(IV,block,rounds=rounds)
    for wi,word in enumerate(out):
        for bi,lit in enumerate(word):
            want=(exp[wi]>>bi)&1
            if lit in (0,1):
                assert (lit==1)==bool(want); continue
            c.add_clause([lit if want else -lit])
    return c.n,c.clauses

def lastuse_order(n, clauses, relevant):
    last={}
    for i,cl in enumerate(clauses):
        for l in cl:
            last[abs(l)]=i
    return [v for v in sorted(relevant, key=lambda v: (last.get(v, -1), v))]

def bench(name,n,clauses):
    t=time.perf_counter()
    factors=Cs.cnf_factors(n,clauses)
    relevant={v for rel in factors for v in rel.scope}
    order=lastuse_order(n,clauses,relevant)
    tf=time.perf_counter()-t
    t=time.perf_counter(); r=Cs.solve(factors, nvars=n, order=order); tc=time.perf_counter()-t
    print(f"{name:10s} n={n:5d} cls={len(clauses):6d} sat={r.sat} w={r.width:3d} "
          f"fac={tf:.3f}s solve={tc:.3f}s", flush=True)

for nm,b in [("adder8",lambda:mk_adder(8)),("adder32",lambda:mk_adder(32)),("adder64",lambda:mk_adder(64)),
             ("parity24",lambda:mk_parity(24)),("parity256",lambda:mk_parity(256)),
             ("arx8",lambda:mk_arx(8)),("arx16",lambda:mk_arx(16)),("arx24",lambda:mk_arx(24)),
             ("sha_r1",lambda:mk_sha(1)),("sha_r2",lambda:mk_sha(2))]:
    n,cl=b(); bench(nm,n,cl)
