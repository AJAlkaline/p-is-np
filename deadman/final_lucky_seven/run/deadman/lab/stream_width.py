"""Streaming min-scope bucket elimination with a hard width cap.

Keeps `d`-bits as boundary. Eliminates internal vars greedily by smallest
resulting scope (min-scope). Stops loudly if any eliminated scope would exceed
CAP. Reports the MAX scope ever materialized = the achievable sweep width.

Exact (sound) but only builds tables up to CAP bits -> fast when CAP is small.
This is the direct test of "the var count must reduce to 256, so never let it
climb past 256": if the min-scope order never needs scope > 256, the answer is
yes and we get the residual d-table.
"""
import sys, time, heapq
sys.path.insert(0, "/root/pinp/lab")

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
CAP = int(sys.argv[3]) if len(sys.argv) > 3 else 300
from rfc6979lab import corpus, circuit

t0 = time.time()
meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True,
                               core="libsecp", rounds=rounds)
inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                            pin_full=False, m=m, tail=True, counter_bits=5,
                            pin_counter=False)
cnf = inst["cnf"]
D = set(l - 1 for l in inst["d_lits"])
print(f"build {time.time()-t0:.1f}s clauses={len(cnf.clauses)}", flush=True)

# Relations: list of [scopeset_pythonint_table]. Represent a relation as
# (frozenset? no -> sorted list of vars, bigint table with bit index = bits in
# that var order). We keep a big list and union-find buckets.
# To avoid 6M python objects we work with clause arrays.
clauses = []
for cl in cnf.clauses:
    vs = tuple(abs(l) - 1 for l in cl)
    pos = tuple(l > 0 for l in cl)
    # table over sorted vs: a clause is satisfied unless all literals false
    order = tuple(sorted(vs))
    idx = {v: i for i, v in enumerate(order)}
    litrepr = [(idx[v], p) for v, p in zip(vs, pos)]
    tbl = 0
    for a in range(1 << len(order)):
        sat = False
        for i, p in litrepr:
            if ((a >> i) & 1) == (1 if p else 0):
                sat = True
                break
        if sat:
            tbl |= 1 << a
    clauses.append([order, tbl])

# We'll represent active relations by index; maintain var->set of rel indices.
from collections import defaultdict
var2rel = defaultdict(set)
for ri, (order, tbl) in enumerate(clauses):
    for v in order:
        var2rel[v].add(ri)

active = [True] * len(clauses)

def canon(order, tbl):
    # only minimal support kept (drop vars that don't matter)
    return order, tbl

max_scope = 0
elim = [v for v in range(max(max(var2rel), default=0) + 1) if v not in D and v in var2rel]
# greedy: repeatedly pick internal var with smallest neighbor-union scope-1
pending = set(elim)
import itertools

def scope_of(ris):
    s = set()
    for ri in ris:
        s.update(clauses[ri][0])
    return s

t1 = time.time()
steps = 0
while pending:
    # pick min-scope var (sample to keep it cheap): compute exact for all is O(V*deg); sample candidate set
    best_v = None; best_scope = None
    # cheap: prioritize vars with few neighbors; recompute scopes periodically
    cand = sorted(pending, key=lambda v: len(var2rel[v]))[:50]
    for v in cand:
        sc = scope_of(var2rel[v])
        w = len(sc) - 1
        if best_scope is None or w < best_scope:
            best_scope = w; best_v = v
            if w == 0: break
    v = best_v
    ris = var2rel[v]
    sc = scope_of(ris)
    out_scope = tuple(sorted(sc - {v}))
    w = len(out_scope)
    if w > max_scope: max_scope = w
    if w > CAP:
        print(f"STOP width>{CAP} at step {steps} var={v} out_scope={w}", flush=True)
        break
    # conjoin the tables on out_scope, then exists-eliminate v: exact
    # build combined table over `sc`
    order = tuple(sorted(sc))
    idx = {u: i for i, u in enumerate(order)}
    comb = [1] * (1 << len(order))  # 1 = allowed
    for ri in ris:
        ro, rt = clauses[ri]
        rpos = [idx[u] for u in ro]
        for a in range(1 << len(order)):
            ai = 0
            for j, p in enumerate(rpos):
                ai |= ((a >> p) & 1) << j
            if not ((rt >> ai) & 1):
                comb[a] = 0
    # project out v
    vbit = 1 << idx[v]
    proj = [0] * (1 << w)
    op = [idx[u] for u in out_scope]
    for a in range(1 << len(order)):
        if not comb[a]: continue
        oa = 0
        for j, p in enumerate(op):
            oa |= ((a >> p) & 1) << j
        proj[oa] = 1
    # also OR both v values into proj
    proj2 = [0] * (1 << w)
    for a in range(1 << len(order)):
        oa = 0
        for j, p in enumerate(op):
            oa |= ((a >> p) & 1) << j
        if comb[a]: proj2[oa] = 1
        b = a ^ vbit
        if comb[b]: proj2[oa] = 1
    # rebuild a new relation table over out_scope
    tbl = 0
    for oa in range(1 << w):
        if proj2[oa]: tbl |= 1 << oa
    # add new relation
    newidx = len(clauses)
    clauses.append([out_scope, tbl])
    active.append(True)
    for u in out_scope:
        var2rel[u].add(newidx)
    # remove old
    for ri in ris:
        active[ri] = False
        for u in clauses[ri][0]:
            var2rel[u].discard(ri)
    var2rel.pop(v, None)
    pending.discard(v)
    for u in out_scope:
        if u not in D:
            pending.add(u)
    steps += 1
    if steps % 200000 == 0:
        print(f"step {steps} remaining={len(pending)} max_scope={max_scope} t={time.time()-t1:.0f}s", flush=True)
    if time.time() - t1 > 250:
        print(f"TIMEOUT at step {steps} remaining={len(pending)} max_scope={max_scope}", flush=True)
        break

final_scope = set()
for ri in range(len(clauses)):
    if active[ri]:
        final_scope.update(clauses[ri][0])
d_left = [v for v in final_scope if v in D]
o_left = [v for v in final_scope if v not in D]
print(f"RESULT r={rounds} m={m} steps={steps} MAX_SCOPE={max_scope} final={len(final_scope)} d={len(d_left)} other={len(o_left)} t={time.time()-t0:.0f}s", flush=True)
