import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab.sha256_cnf import CNF
from rfc6979lab import consolidation as C
import jacsat, unified_sat as U

def ripple_sum(c,a,b):
    carry=0; out=[]
    for x,y in zip(a,b):
        xy=c.XOR(x,y); out.append(c.XOR(xy,carry)); carry=c.OR(c.AND(x,y), c.AND(carry,xy))
    return out

def build_adder(nbits,target):
    c=CNF(); a=[[None]]*0
    A=[c.var() for _ in range(nbits)]; B=[c.var() for _ in range(nbits)]
    s=ripple_sum(c,A,B)
    for i in range(nbits): c.add_clause([s[i] if ((target>>i)&1) else -s[i]])
    return c.n,c.clauses

def build_parity(nbits):
    c=CNF(); xs=[c.var() for _ in range(nbits)]; acc=xs[0]
    for x in xs[1:]: acc=c.XOR(acc,x)
    c.add_clause([acc]); return c.n,c.clauses

def build_arx(width):
    c=CNF(); a=[c.var() for _ in range(width)]; b=[c.var() for _ in range(width)]
    s=ripple_sum(c,a,b); rot=[s[(i-3)%width] for i in range(width)]
    out=[c.XOR(rot[i], b[(i-1)%width]) for i in range(width)]
    for i in range(width): c.add_clause([out[i] if ((0xA5>>i)&1) else -out[i]])
    return c.n,c.clauses

def build_sha256_round1():
    from rfc6979lab.sha256_cnf import IV,_compress_py,compress
    block=[(0x6A09E667+32*i)&0xFFFFFFFF for i in range(16)]
    h_lits=[[(x>>i)&1 for i in range(32)] for x in IV]
    c=CNF(); msg=[[c.var() for _ in range(32)] for _ in range(16)]
    out=compress(c,h_lits,msg,rounds=1)
    expected=_compress_py(IV,block,rounds=1)
    for wi,word in enumerate(out):
        for bi,lit in enumerate(word):
            want=(expected[wi]>>bi)&1
            if lit in (0,1):
                assert (lit==1)==bool(want); continue
            c.add_clause([lit if want else -lit])
    return c.n,c.clauses

def to_packed(n, clauses):
    cls=[]
    for cl in clauses:
        d=[]; seen=set()
        for l in cl:
            v=abs(l)-1; s=l>0
            if v in seen: continue
            seen.add(v); d.append((v,s))
        cls.append(d)
    nv=max([v for c in cls for v,_ in c], default=-1)+1
    return jacsat.pack_cols(cls, n)

def bench(name,n,clauses):
    # consolidation via CNF factors
    t=time.perf_counter()
    r=C.solve_cnf(n, clauses)
    tc=time.perf_counter()-t
    pos,neg,all_c,nn=to_packed(n,clauses)
    t=time.perf_counter()
    wj=jacsat.solve(pos,neg,all_c,nn)
    tj=time.perf_counter()-t
    t=time.perf_counter()
    try:
        wu=U.solve_unified(pos,neg,all_c,nn, max_window_bits=16, max_chunks=200000)
    except Exception as e:
        wu="ERR:%s"%type(e).__name__
    tu=time.perf_counter()-t
    print(f"{name:10s} n={n:5d} cls={len(clauses):6d} sat={r.sat} width={r.width} "
          f"cons={tc:7.3f}s jac={tj:7.3f}s uni={tu:7.3f}s satj={wj is not None} satU={wu is not None if not isinstance(wu,str) else wu}", flush=True)

for nm,builder in [("adder8",lambda:build_adder(8,0x5A)),("adder12",lambda:build_adder(12,0xA5A5)),
                   ("parity24",lambda:build_parity(24)),("arx8",lambda:build_arx(8)),
                   ("sha256r1",build_sha256_round1)]:
    n,cl=builder(); bench(nm,n,cl)
