import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab import consolidation as C
import jacsat, unified_sat as U

def build_sbox_chain(layers, bits=3, seed=1):
    rng=random.Random(seed)
    perms=[]
    for _ in range(layers):
        p=list(range(1<<bits)); rng.shuffle(p); perms.append(p)
    nv=bits*(layers+1)
    clauses=[]
    for li,p in enumerate(perms):
        iv=li*bits; ov=(li+1)*bits
        for a in range(1<<bits):
            o=p[a]
            for b in range(1<<bits):
                if b==o: continue
                lits=[]
                for j in range(bits):
                    lits.append(-(iv+j+1) if ((a>>j)&1) else (iv+j+1))
                for j in range(bits):
                    lits.append(-(ov+j+1) if ((b>>j)&1) else (ov+j+1))
                clauses.append(lits)
    # pin initial input to 0 and final output to p_last[...]
    x=0
    for li in range(layers): x=perms[li][x]
    for j in range(bits):
        clauses.append([iv0 := (0*bits+j+1) if not ((0>>j)&1) else -(0*bits+j+1)])
    for j in range(bits):
        lit=(layers*bits+j+1) if not ((x>>j)&1) else -(layers*bits+j+1)
        clauses.append([lit] if False else [-(layers*bits+j+1) if ((x>>j)&1) else (layers*bits+j+1)])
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

for L in (2,3,4,5):
    n,cl=build_sbox_chain(L)
    t=time.perf_counter(); r=C.solve_cnf(n,cl); tc=time.perf_counter()-t
    pos,neg,all_c,nn=packed(n,cl)
    t=time.perf_counter(); wj=jacsat.solve(pos,neg,all_c,nn); tj=time.perf_counter()-t
    t=time.perf_counter()
    try: wu=U.solve_unified(pos,neg,all_c,nn,max_window_bits=12,max_chunks=200000)
    except Exception as e: wu="ERR"
    tu=time.perf_counter()-t
    print(f"L={L} n={n} cls={len(cl)} cons={tc:.4f}s(w={r.width}) jac={tj:.4f}s uni={tu:.4f}s sat={r.sat} okj={(wj is not None)==r.sat}", flush=True)
