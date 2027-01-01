import sys, time, random, os
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
try:
    import psutil
    p = psutil.Process(os.getpid())
    rss = lambda: p.memory_info().rss/1e6
except Exception:
    rss = lambda: -1
for rounds in (9, 16):
    random.seed(1)
    d = random.randrange(1, 2**256); z = random.randrange(1, 2**256)
    t=time.time()
    c = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979", rounds=rounds, pin_d=False, m=1)
    cl = c["cnf"].clauses
    nv = max((abs(l) for x in cl for l in x), default=0)
    print(f"rounds={rounds} clauses={len(cl)} vars={nv} d={len(c['d_lits'])} time={time.time()-t:.1f}s rss={rss():.0f}MB", flush=True)
    del c, cl
    import gc; gc.collect()
