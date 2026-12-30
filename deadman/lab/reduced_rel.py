"""Build the true reduced relation under min-degree elimination capped at width W,
and inspect the STRUCTURE of what survives at the d-boundary.

Goal: after eliminating the gate layer at width ~7, the boundary relation over
d-bits (and the handful of carry frontier vars) should be a chain / low-treewidth
object -> solvable by DP in poly time. We report:
  - max frontier (true, from real tables)
  - the boundary: which vars remain, how they interconnect (treewidth proxy)
  - whether the residual factors into independent components
"""
import sys, time, heapq
sys.path.insert(0, "/root/pinp/lab")
from collections import defaultdict
from rfc6979lab import corpus, circuit, consolidation as C

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
W = int(sys.argv[3]) if len(sys.argv) > 3 else 10

t0 = time.time()
meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True,
                               core="libsecp", rounds=rounds)
inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                            pin_full=False, m=m, tail=True, counter_bits=5,
                            pin_counter=False)
cnf = inst["cnf"]; D = set(l - 1 for l in inst["d_lits"])
print(f"build {time.time()-t0:.1f}s clauses={len(cnf.clauses)}", flush=True)

# exact streaming elimination with min-degree, real truth tables, cap W on the
# *scope created*. We keep relations as (scope tuple, bigint).
store = C.RelationStore()
from rfc6979lab.circuit import CNF
# build relation list
rels = []  # index -> (scope tuple, table int)
var2rel = defaultdict(set)
for cl in cnf.clauses:
    vs = tuple(abs(l) - 1 for l in cl)
    pos = tuple(l > 0 for l in cl)
    order = tuple(sorted(vs))
    idx = {v: i for i, v in enumerate(order)}
    lits = [(idx[v], p) for v, p in zip(vs, pos)]
    tbl = 0
    for a in range(1 << len(order)):
        ok = False
        for i, p in lits:
            if ((a >> i) & 1) == (1 if p else 0):
                ok = True; break
        if ok: tbl |= 1 << a
    ri = len(rels)
    rels.append([order, tbl])
    for v in order: var2rel[v].add(ri)

alive = [True] * len(rels)
deg_key = {v: len(var2rel[v]) for v in var2rel}
heap = [(deg_key[v], v) for v in var2rel if v not in D]
heapq.heapify(heap)
max_fr = 0
elim = 0
t1 = time.time()
while heap:
    d, v = heapq.heappop(heap)
    if v in D or v not in var2rel: continue
    cur = len(var2rel[v])
    if d != cur:
        heapq.heappush(heap, (cur, v)); continue
    ris = [r for r in var2rel[v] if alive[r]]
    sc = set()
    for r in ris: sc.update(rels[r][0])
    sc.discard(v)
    w = len(sc)
    if w > max_fr: max_fr = w
    if w > W:
        heapq.heappush(heap, (cur + 10**6, v))  # defer this var; try others first
        # if everything is deferred, break
        # crude: check if min remaining also deferred
        if heap and heap[0][0] > 10**6:
            break
        continue
    # conjoin ris over sc, project v out
    order = tuple(sorted(sc | {v}))
    idx = {u: i for i, u in enumerate(order)}
    comb = (1 << (1 << len(order))) - 1
    for r in ris:
        ro, rt = rels[r]
        rpos = [idx[u] for u in ro]
        newcomb = 0
        for a in range(1 << len(order)):
            ai = 0
            for j, p in enumerate(rpos):
                ai |= ((a >> p) & 1) << j
            if (rt >> ai) & 1:
                newcomb |= 1 << a
        comb &= newcomb
        if comb == 0: break
    # project out v
    out_order = tuple(sorted(sc))
    op = [idx[u] for u in out_order]
    vbit = 1 << idx[v]
    tbl = 0
    for a in range(1 << len(order)):
        if not ((comb >> a) & 1): continue
        oa = 0
        for j, p in enumerate(op): oa |= ((a >> p) & 1) << j
        tbl |= 1 << oa
    ni = len(rels)
    rels.append([out_order, tbl]); alive.append(True)
    for r in ris:
        alive[r] = False
        for u in rels[r][0]: var2rel[u].discard(r)
    for u in out_order: var2rel[u].add(ni)
    var2rel.pop(v, None)
    elim += 1
    for u in out_order:
        if u not in D:
            heapq.heappush(heap, (len(var2rel[u]), u))
    if elim % 100000 == 0:
        print(f"elim {elim} max_fr {max_fr} t={time.time()-t1:.0f}s", flush=True)
    if time.time() - t1 > 200: 
        print("TIMEOUT", flush=True); break

# boundary structure
bset = set()
for ri in range(len(rels)):
    if alive[ri]: bset.update(rels[ri][0])
# treewidth proxy: max vars co-occurring in any surviving rel = max rel scope
maxrel = max((len(rels[ri][0]) for ri in range(len(rels)) if alive[ri]), default=0)
nact = sum(1 for x in alive if x)
dleft = sum(1 for v in bset if v in D)
print(f"RESULT r={rounds} m={m} W={W} eliminated={elim} MAX_FRONTIER={max_fr} "
      f"active_rels={nact} boundary_vars={len(bset)} d_bits={dleft} "
      f"other={len(bset)-dleft} max_rel_scope={maxrel} t={time.time()-t0:.0f}s", flush=True)
