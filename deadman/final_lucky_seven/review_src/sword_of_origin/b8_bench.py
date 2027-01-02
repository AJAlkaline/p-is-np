import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
from rfc6979lab import consolidation as C
import jacsat, unified_sat as U
import ecdsa_ladder as L

inst = L.gen_instance(8)
cnf, dv = L.build(8, 1.0, inst)
clauses = [[(v+1) if s else -(v+1) for v,s in cl] for cl in cnf.cls]
n = cnf.nv
print("b8 vars", n, "clauses", len(clauses), flush=True)
t=time.perf_counter(); r=C.solve_cnf(n, clauses); tc=time.perf_counter()-t
print(f"consolidation sat={r.sat} width={r.width} time={tc:.3f}s", flush=True)
args=cnf and jacsat.pack_cols(cnf.cls, n)
t=time.perf_counter(); wj=jacsat.solve(*args); tj=time.perf_counter()-t
print(f"jacsat sat={wj is not None} time={tj:.3f}s", flush=True)
