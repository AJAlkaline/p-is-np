import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import orders_width as O
nv, d, gates = O.build_gates(16)
t=time.time()
mw, ml, fin = O.elim_width(nv, d, gates, list(range(nv,0,-1)))
print(f"r16 [reverse-index] MAX_SCOPE={mw} final={fin} ({time.time()-t:.1f}s)")
