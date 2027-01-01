import sys, time
sys.path.insert(0, "/root/pinp/lab")
log = open("/root/pinp/bdd_growth.log", "w")
def note(s):
    print(s, file=log, flush=True)

t0 = time.time()
note("start import")
from rfc6979lab import corpus, circuit
from rfc6979lab.bdd import BDDManager, _and_roots
from rfc6979lab import consolidation as C
note(f"imported {time.time()-t0:.1f}s")

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True,
                               core="libsecp", rounds=rounds)
note(f"corpus.make {time.time()-t0:.1f}s")
inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                            pin_full=False, m=m, tail=True, counter_bits=5,
                            pin_counter=False)
cnf = inst["cnf"]
D = set(l - 1 for l in inst["d_lits"])
nv = max(abs(l) for cl in cnf.clauses for l in cl)
note(f"build {time.time()-t0:.1f}s nv={nv}")
rel = C.cnf_factors(nv, [list(cl) for cl in cnf.clauses])
note(f"factors {time.time()-t0:.1f}s nrel={len(rel)}")

# FAST order: min-degree (heap) over non-d vars, d kept. O(E log V).
from collections import defaultdict
import heapq
adj = defaultdict(set)
for r in rel:
    sc = r.scope
    for i in range(len(sc)):
        a = adj[sc[i]]
        for j in range(len(sc)):
            if i != j:
                a.add(sc[j])
note(f"adj built {time.time()-t0:.1f}s")
remaining = set(adj.keys()) - D
deg = {v: len(adj[v]) for v in adj}
heap = [(deg[v], v) for v in remaining]
heapq.heapify(heap)
order = []
t1 = time.time()
while heap:
    d, v = heapq.heappop(heap)
    if v not in remaining:
        continue
    if d != len(adj[v]):
        heapq.heappush(heap, (len(adj[v]), v))
        continue
    nb = adj[v] - {v}
    for u in nb:
        adj[u].update(nb - {u})
        adj[u].discard(v)
    adj[v] = set()
    remaining.discard(v)
    order.append(v)
    for u in nb:
        if u in remaining:
            heapq.heappush(heap, (len(adj[u]), u))
note(f"order computed {time.time()-t1:.1f}s len={len(order)}")

mgr = BDDManager(tuple(order))
roots = [mgr.from_relation(r) for r in rel]
active = [(rt, set(mgr.support_vars(rt))) for rt in roots]
width = 0
t = time.time()
pos = {v: i for i, v in enumerate(order)}
for k, var in enumerate(order):
    idxs = [i for i, (rt, sc) in enumerate(active) if var in sc]
    if not idxs:
        continue
    combined = _and_roots(mgr, [active[i][0] for i in idxs])
    out = mgr.exists_var(combined, var)
    osc = set(mgr.support_vars(out))
    width = max(width, len(osc))
    chosen = set(idxs)
    active = [p for i, p in enumerate(active) if i not in chosen]
    active.append((out, osc))
    if k % 50000 == 0 or k == len(order) - 1:
        note(f"k={k}/{len(order)} nodes={mgr.node_count()} width={width} t={time.time()-t:.0f}s")
    if time.time() - t > 150:
        note("TIMEOUT")
        break
note(f"DONE r={rounds} m={m} nodes={mgr.node_count()} maxwidth={width} t={time.time()-t:.0f}s")
note(f"active factors left={len(active)} shows_d_kept={sum(1 for _,sc in active if sc & D)}")
log.close()
