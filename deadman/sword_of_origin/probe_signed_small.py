import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import corpus, circuit
for r in (1,2,4):
    t=time.time()
    meta,pub,truth=corpus.make(seed=0,m=1,mask_bits=0,grind=False,low_s=True,core="rfc6979",rounds=r)
    inst=circuit.build_signed(meta,pub,truth,core="rfc6979",rounds=r,pin_d=False,pin_full=False,m=1,tail=True)
    c=inst["cnf"]
    print(f"r={r} vars={c.n} clauses={len(c.clauses)} build={time.time()-t:.1f}s", flush=True)
