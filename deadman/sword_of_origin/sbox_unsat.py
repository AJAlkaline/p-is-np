import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import jacsat, sweep_sat as S, unified_sat as U

def mk_sbox(layers, bits=3, seed=1, wrong=False):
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
    if wrong: x ^= 1
    for j in range(bits): clauses.append([-(j+1)])  # pin input bits to 0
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
for L in (8,10,12):
    n,cl=mk_sbox(L, wrong=True); args=packed(n,cl)
    t=time.perf_counter(); st={}; w=S.solve(*args, stats=st); ts=time.perf_counter()-t
    t=time.perf_counter(); wj=jacsat.solve(*args); tj=time.perf_counter()-t
    t=time.perf_counter()
    try: wu=U.solve_unified(*args,max_window_bits=12,max_chunks=200000)
    except Exception: wu="ERR"
    tu=time.perf_counter()-t
    print(f"UNSAT L={L} sweep={ts:.4f}s(w={st.get('width')}) jac={tj:.4f}s uni={tu:.4f}s allNone={w is None and wj is None}", flush=True)
# SAT longer chains vs unified
for L in (16,20):
    n,cl=mk_sbox(L); args=packed(n,cl)
    t=time.perf_counter(); st={}; w=S.solve(*args, stats=st); ts=time.perf_counter()-t
    t=time.perf_counter()
    try: wu=U.solve_unified(*args,max_window_bits=12,max_chunks=200000)
    except Exception: wu="ERR"
    tu=time.perf_counter()-t
    print(f"SAT L={L} sweep={ts:.4f}s(w={st.get('width')}) uni={tu:.4f}s sat={w is not None}", flush=True)
