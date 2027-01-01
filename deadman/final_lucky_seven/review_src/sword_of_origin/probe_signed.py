import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import corpus, circuit
for m in (1,2):
    t=time.time()
    meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True, core="libsecp", rounds=16)
    inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=16, pin_full=False, m=m, tail=True, counter_bits=5, pin_counter=False)
    cl = inst["cnf"].clauses
    nv = max((abs(l) for c in cl for l in c), default=0)
    print(f"m={m} rounds=16 build_signed libsecp+tail: vars={nv} clauses={len(cl)} time={time.time()-t:.1f}s", flush=True)
    print("  counters", truth[0]["c"], truth[1]["c"] if m>1 else None, "d", str(meta["d"])[:12])
