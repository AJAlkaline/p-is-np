import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman")
import sweep_sat as S
import ecdsa_ladder as L
L.M_SIGS=1
inst=L.gen_instance(8)
cnf,_=L.build(8,1.0,inst)
n=cnf.nv; rows=[[(v,s) for v,s in cl] for cl in cnf.cls]
scopes=[tuple(sorted({v for v,s in cl})) for cl in rows]
lu=S._lastuse_order(rows,scopes,n)
missing=[v for v in range(n) if v not in set(lu)]
order=lu+missing
print("n",n,"clauses",len(rows),"order len",len(order), flush=True)
from proof_attempt_20261227.prefix_oracle import ResidualPrefixOracle
clauses=[tuple((v+1) if s else -(v+1) for v,s in cl) for cl in rows]
t=time.perf_counter()
oracle=ResidualPrefixOracle(n, clauses, order)
print("BDD built in %.2fs"%(time.perf_counter()-t), "allocated", oracle.stats.allocated_nodes, "residual", oracle.stats.residual_nodes, flush=True)
t=time.perf_counter(); model=oracle.witness()
print("witness in %.2fs"%(time.perf_counter()-t), "sat", model is not None, flush=True)
# extract d bits: vars 0..7 are d bits (low bits? build uses dv vars 0..b-1)
d_hat=sum((1<<j) for j in range(8) if model[j]) if model else None
print("d_hat", d_hat, "d_true", inst[3], "match", d_hat==inst[3], flush=True)
