import sys, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import jacsat, sweep_sat as S

def brute(n, clauses):
    return [x for x in range(1<<n) if all(any(bool((x>>v)&1)==s for v,s in cl) for cl in clauses)]
rng=random.Random(1234)
sat=uns=0
for t in range(400):
    n=rng.randint(1,7)
    clauses=[]
    for _ in range(rng.randint(0, 4*n+3)):
        k=min(rng.choice([0,1,1,2,2,3,3,4]), n)
        vs=rng.sample(range(n), k)
        clauses.append([(v, bool(rng.randrange(2))) for v in vs])
    models=brute(n, clauses)
    w=S.solve(*jacsat.pack_cols(clauses,n), stats={})
    if models:
        assert w is not None, (t, "false UNSAT", clauses)
        assert all(any(bool((w>>v)&1)==s for v,s in cl) for cl in clauses), (t,"bad witness",w)
        sat+=1
    else:
        assert w is None, (t,"false SAT", w)
        uns+=1
print("random small oracle ok", sat, "sat", uns, "unsat")
# sbox chain L=12
exec(open(r"C:\Users\AJAlk\AppData\Local\Temp\opencode\sbox_scale.py").read().split("for L in")[0])
import time
n,cl=build_sbox_chain(12)
t=time.perf_counter(); st={}; w=S.solve(*packed(n,cl), stats=st); dt=time.perf_counter()-t
print("sbox L=12:", "SAT" if w is not None else "UNSAT", "time", round(dt,3), st)
