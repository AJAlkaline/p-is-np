import sys, random, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
from collections import defaultdict
def scopes_of(cnf): return [frozenset(abs(l) for l in cl) for cl in cnf.clauses]
def elim_width(scopes, order):
    occ=defaultdict(set)
    for fi,sc in enumerate(scopes):
        for v in sc: occ[v].add(fi)
    alive=[True]*len(scopes); sc=list(scopes); maxw=0; maxvar=None
    for var in order:
        bucket=[fi for fi in occ[var] if alive[fi]]
        if not bucket: continue
        scope=set()
        for fi in bucket: scope|=sc[fi]
        scope.discard(var)
        for fi in bucket: alive[fi]=False
        nf=frozenset(scope); nid=len(sc); sc.append(nf); alive.append(True)
        for v in nf: occ[v].add(nid)
        w=len(scope)
        if w>maxw: maxw=w; maxvar=var
    return maxw,maxvar
random.seed(1)
d=random.randrange(1,2**256); z=random.randrange(1,2**256)
for rounds in [9,16]:
    c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=rounds,pin_d=False,m=1)
    cnf=c["cnf"]; nv=max((abs(l) for cl in cnf.clauses for l in cl),default=0)
    dset=set(c["d_lits"]); scopes=scopes_of(cnf)
    nond=[v for v in range(1,nv+1) if v not in dset]
    t=time.time(); mw,mv=elim_width(scopes, nond+sorted(dset))
    print(f"rounds={rounds} vars={nv}: D-LAST max_scope={mw} at {mv} ({time.time()-t:.1f}s)",flush=True)
