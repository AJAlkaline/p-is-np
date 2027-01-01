"""Greedy min-degree induced-width probe on the gate hypergraph (memory-lean).

Builds the primal graph from primitive gates (one triangle per AND/XOR gate)
and performs classic min-degree elimination with fill-in.  Reports the maximum
neighbour count (= max new factor scope) and the elimination width.

This tests the other order knob: a global greedy order can in principle beat
the streaming last-use order.
"""
import sys, os, time, heapq

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from orders_width import build_gates


def min_degree_width(nv, gates):
    adj = [set() for _ in range(nv + 1)]
    for sc in gates:
        m = len(sc)
        for i in range(m):
            a = sc[i]
            for j in range(i + 1, m):
                b = sc[j]
                if b not in adj[a]:
                    adj[a].add(b); adj[b].add(a)
    heap = [(len(adj[v]), v) for v in range(1, nv + 1) if adj[v]]
    heapq.heapify(heap)
    done = bytearray(nv + 1)
    maxw = 0
    steps = 0
    while heap:
        d, v = heapq.heappop(heap)
        if done[v]:
            continue
        if len(adj[v]) != d:
            continue
        nb = adj[v]
        w = d
        if w > maxw:
            maxw = w
        done[v] = 1
        nb_list = list(nb)
        for u in nb_list:
            adj[u].discard(v)
        for u in nb_list:
            au = adj[u]
            au.update(nb_list)
            au.discard(u)
            heapq.heappush(heap, (len(au), u))
        adj[v] = set()
        steps += 1
    return maxw, steps


if __name__ == "__main__":
    r = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    t0 = time.time()
    nv, d_lits, gates = build_gates(r)
    print(f"rounds={r} nv={nv} gates={len(gates)} build={time.time()-t0:.1f}s",
          flush=True)
    t1 = time.time()
    mw, steps = min_degree_width(nv, gates)
    print(f"rounds={r} MIN_DEGREE_WIDTH={mw} elim_vars={steps} "
          f"({time.time()-t1:.1f}s)", flush=True)
