import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab import consolidation as C
import jacsat

def build_sbox_chain(layers, bits=3, seed=1):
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
    for j in range(bits): clauses.append([(j+1) if False else -(j+1)])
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

for L in (10,12,14,16):
    n,cl=build_sbox_chain(L)
    t=time.perf_counter(); r=C.solve_cnf(n,cl); tc=time.perf_counter()-t
    pos,neg,all_c,nn=packed(n,cl)
    t=time.perf_counter(); wj=jacsat.solve(pos,neg,all_c,nn); tj=time.perf_counter()-t
    print(f"L={L} n={n} cons={tc:.3f}s jac={tj:.3f}s sat={r.sat}", flush=True)
