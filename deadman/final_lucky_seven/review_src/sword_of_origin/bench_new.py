import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab.sha256_cnf import CNF, IV, _compress_py, compress
import jacsat, sweep_sat as S, unified_sat as U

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
def mk_arx(w):
    c=CNF(); a=[c.var() for _ in range(w)]; b=[c.var() for _ in range(w)]
    s=ripple(c,a,b); rot=[s[(i-3)%w] for i in range(w)]
    out=[c.XOR(rot[i], b[(i-1)%w]) for i in range(w)]
    for i in range(w): c.add_clause([out[i] if ((0xA5>>i)&1) else -out[i]])
    return c.n,c.clauses
def mk_sha(rounds):
    block=[(0x6A09E667+32*i)&0xFFFFFFFF for i in range(16)]
    h=[[(x>>i)&1 for i in range(32)] for x in IV]
    c=CNF(); msg=[[c.var() for _ in range(32)] for _ in range(16)]
    out=compress(c,h,msg,rounds=rounds); exp=_compress_py(IV,block,rounds=rounds)
    for wi,word in enumerate(out):
        for bi,lit in enumerate(word):
            want=(exp[wi]>>bi)&1
            if lit in (0,1): continue
            c.add_clause([lit if want else -lit])
    return c.n,c.clauses
def mk_sbox(layers, bits=3, seed=1):
    rng=random.Random(seed); perms=[]
    for _ in range(layers):
        p=list(range(1<<bits)); rng.shuffle(p); perms.append(p)
    nv=bits*(layers+1); clauses=[]
    for li,p in enumerate(perms):
        iv=li*bits; ov=(li+1)*bits
        for a in range(1<<bits):
            o=p[a]
            for b in range(1<<bits):
                if b==o: continue
                lits=[]
                for j in range(bits): lits.append(-(iv+j+1) if ((a>>j)&1) else (iv+j+1))
                for j in range(bits): lits.append(-(ov+j+1) if ((b>>j)&1) else (ov+j+1))
                clauses.append(lits)
    x=0
    for li in range(layers): x=perms[li][x]
    for j in range(bits): clauses.append([-(j+1)])
    for j in range(bits):
        vid=layers*bits+j+1
        clauses.append([vid if ((x>>j)&1) else -vid])
    return nv, clauses
def packed(n, clauses):
    cls=[]
    for cl in clauses:
        d=[]; seen=set()
        for l in cl:
            v=abs(l)-1; s=l>0
            if v in seen: continue
            seen.add(v); d.append((v,s))
        cls.append(d)
    return jacsat.pack_cols(cls,n)

print("family        n     cls    sweep(s/width/order)   jacsat     unified", flush=True)
for nm,b in [("sbox_L4",lambda:mk_sbox(4)),("sbox_L8",lambda:mk_sbox(8)),("sbox_L10",lambda:mk_sbox(10)),("sbox_L12",lambda:mk_sbox(12)),
             ("adder64",lambda:mk_adder(64)),("adder128",lambda:mk_adder(128)),("arx16",lambda:mk_arx(16)),
             ("sha_r1",lambda:mk_sha(1))]:
    n,cl=b()
    args=packed(n,cl)
    t=time.perf_counter(); st={}; w=S.solve(*args, stats=st); ts=time.perf_counter()-t
    t=time.perf_counter(); wj=jacsat.solve(*args); tj=time.perf_counter()-t
    t=time.perf_counter(); wu=U.solve_unified(*args, max_window_bits=12, max_chunks=200000); tu=time.perf_counter()-t
    assert (w is None)==(wj is None)==(wu is None)
    print(f"{nm:12s} {n:5d} {len(cl):6d}  {ts:8.4f}s w={st.get('width')}/{st.get('order')}  {tj:8.4f}s  {tu:8.4f}s", flush=True)
