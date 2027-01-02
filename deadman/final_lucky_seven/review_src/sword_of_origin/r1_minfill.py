import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import circuit, sweep_sat as S
random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=1,pin_d=False,m=1)
n=c["cnf"].n
rows=[[(abs(l)-1, l>0) for l in cl] for cl in c["cnf"].clauses]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
print("n",n,"clauses",len(rows), flush=True)
t=time.perf_counter(); o=S._minfill_order(scopes,n); dt=time.perf_counter()-t
print("minfill order time",dt, flush=True)
t=time.perf_counter(); w,cost,j=S._induced_width(scopes,o); print("minfill width",w,"join",j,"eval time",time.perf_counter()-t, flush=True)
