import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab.sha256_cnf import CNF
from rfc6979lab import consolidation as C
import jacsat, unified_sat as U
import ecdsa_ladder as L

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

def packed_from_dimacs(n,clauses):
    cls=[]
    for cl in clauses:
        d=[]; seen=set()
        for l in cl:
            v=abs(l)-1; s=l>0
            if v in seen: continue
            seen.add(v); d.append((v,s))
        cls.append(d)
    return jacsat.pack_cols(cls, n)

def bench(name,n,clauses, do_uni=True):
    t=time.perf_counter(); r=C.solve_cnf(n,clauses); tc=time.perf_counter()-t
    pos,neg,all_c,nn=packed_from_dimacs(n,clauses)
    t=time.perf_counter(); wj=jacsat.solve(pos,neg,all_c,nn); tj=time.perf_counter()-t
    tu=-1; wu=None
    if do_uni:
        t=time.perf_counter()
        try: wu=U.solve_unified(pos,neg,all_c,nn,max_window_bits=16,max_chunks=300000)
        except Exception as e: wu="ERR:%s"%type(e).__name__
        tu=time.perf_counter()-t
    okj = (wj is not None)==r.sat
    print(f"{name:12s} n={n:6d} cls={len(clauses):7d} sat={r.sat} w={r.width:3d} "
          f"cons={tc:8.3f}s jac={tj:8.3f}s uni={tu:8.3f}s okj={okj}", flush=True)

for nm,b in [("adder32",lambda:mk_adder(32)),("adder64",lambda:mk_adder(64)),("adder128",lambda:mk_adder(128)),
             ("parity256",lambda:mk_parity(256)),("arx16",lambda:mk_arx(16)),("arx24",lambda:mk_arx(24)),
             ("sha_r2",lambda:mk_sha(2)),("sha_r4",lambda:mk_sha(4))]:
    n,cl=b(); bench(nm,n,cl)
