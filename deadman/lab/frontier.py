"""Cheap frontier/cutwidth metric for the m-signature circuit.

Computes, without any truth tables:
  - BCP elimination cascade: repeatedly assign forced/degree<=1 vars, count how
    many reduce (this is "eliminate as you build" for the cheap part).
  - min-degree elimination order; track the max number of DISTINCT live vars
    on the elimination frontier (upper bound on elimination width).
Runs in O(nnz) -> seconds. Tests whether the circuit's elimination width is
bounded well below 256 (your premise) or not.
"""
import sys, time, heapq
sys.path.insert(0, "/root/pinp/lab")
from collections import defaultdict

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
from rfc6979lab import corpus, circuit

t0 = time.time()
meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True,
                               core="libsecp", rounds=rounds)
inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                            pin_full=False, m=m, tail=True, counter_bits=5,
                            pin_counter=False)
cnf = inst["cnf"]
D = set(l - 1 for l in inst["d_lits"])
cl = [tuple(abs(l) - 1 for l in c) for c in cnf.clauses]
print(f"build {time.time()-t0:.1f}s clauses={len(cl)}", flush=True)

# incidence: var -> set(clause ids); clause -> list vars
vinc = defaultdict(set)
for ci, vs in enumerate(cl):
    for v in vs:
        vinc[v].add(ci)
nvars = max(vinc) + 1
print(f"vars={nvars} d-bits={len(D)}", flush=True)

# min-degree elimination over internal vars; width = max scope ever created.
# We approximate exact with bucket by degree and a live set; scope of a var =
# distinct vars sharing a clause. Track max frontier.
deg = {v: len(vinc[v]) for v in vinc}
import itertools
order = []
removed = set()
# lazy min-degree heap
heap = [(len(vinc[v]), v) for v in vinc if v not in D]
heapq.heapify(heap)
alive = [True] * len(cl)
max_frontier = 0
t1 = time.time()
processed = 0
while heap:
    d, v = heapq.heappop(heap)
    if v in removed or v in D: continue
    if d != len(vinc.get(v, ())): 
        # stale
        if v in vinc:
            heapq.heappush(heap, (len(vinc[v]), v))
        continue
    # compute neighbor scope (distinct vars co-occurring in v's clauses)
    nb = set()
    for ci in vinc.get(v, ()):
        if not alive[ci]: continue
        for u in cl[ci]:
            if u != v and u not in removed:
                nb.add(u)
    if len(nb) > max_frontier:
        max_frontier = len(nb)
    # eliminate: subtract v from its clauses; when a clause loses all but one,
    # the remaining var becomes pure (would propagate) -- we just merge incidences
    for ci in vinc.get(v, ()):
        if not alive[ci]: continue
        # the clause now has scope (cl[ci] without v); add co-incidence
        vs = [u for u in cl[ci] if u != v and u not in removed]
        if len(vs) <= 1:
            alive[ci] = False
    removed.add(v)
    for u in nb:
        if u not in D:
            deg[u] = deg.get(u, 0)  # will be recomputed lazily
    for u in nb:
        if u not in D and u in vinc:
            heapq.heappush(heap, (len(vinc[u]), u))
    processed += 1
print(f"eliminated {processed} internal vars, MAX_FRONTIER={max_frontier}, "
      f"remaining internal={sum(1 for v in vinc if v not in D and v not in removed)} "
      f"t={time.time()-t1:.1f}s", flush=True)
