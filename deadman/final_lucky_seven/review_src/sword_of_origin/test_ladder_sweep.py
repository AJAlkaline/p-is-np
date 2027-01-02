import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import sweep_sat as S, ecdsa_ladder as L
L.M_SIGS=4
inst=L.gen_instance(8)
cnf,dv=L.build(8,1.0,inst)
args=L.pack(cnf.cls, cnf.nv)
st={}; t=time.perf_counter()
w=S.solve(*args, stats=st)
dt=time.perf_counter()-t
d_hat=L.extract_d_jacsat(w,8) if w is not None else None
print("ladder b8 via sweep_sat: sat=",w is not None,"d_match=",d_hat==inst[3],"time=%.2fs"%dt,"stats=",st)
