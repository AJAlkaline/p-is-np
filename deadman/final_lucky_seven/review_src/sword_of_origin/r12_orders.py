import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import circuit, sweep_sat as S
for r in (1,2):
    random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
    c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=r,pin_d=False,m=1)
    n=c["cnf"].n
    rows=[[(abs(l)-1, l>0) for l in cl] for cl in c["cnf"].clauses]
    scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
    for name,fn in [("mindegree",lambda:S._mindegree_order(scopes,n)),("lastuse",lambda:S._lastuse_order(rows,scopes,n))]:
        t=time.perf_counter(); o=fn(); dt=time.perf_counter()-t
        w,cost,j=S._induced_width(scopes,o)
        print(f"r{r} {name}: width={w} join={j} time_order={dt:.2f}s", flush=True)
