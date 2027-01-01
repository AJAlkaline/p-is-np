import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import orders_width as O
r = 9
t=time.time()
nv, d, gates = O.build_gates(r)
print("gates", len(gates), "nv", nv, f"{time.time()-t:.1f}s")
orders = {
 "reverse-index": list(range(nv,0,-1)),
 "reverse-nond-then-d": sorted(set(v for sc in gates for v in sc if v not in d), reverse=True),
}
for name, order in orders.items():
    t=time.time()
    mw, ml, fin = O.elim_width(nv, d, gates, order)
    print(f"[{name}] MAX_SCOPE={mw} MAX_LIVE={ml} final={fin} ({time.time()-t:.1f}s)")
