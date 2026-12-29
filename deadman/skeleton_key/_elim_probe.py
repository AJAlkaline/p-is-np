import itertools
import random
from collections import defaultdict


def _elim(rows, pick):
    cls = [list(r) for r in rows]
    occ = defaultdict(set)
    for i, c in enumerate(cls):
        for v, s in c:
            occ[v].add(i)
    alive = set(v for c in cls for v, s in c)
    livec = set(range(len(cls)))

    def cnt(v):
        return len([i for i in occ[v] if i in livec])

    maxw = 0
    while alive:
        v = pick(alive, cnt)
        inv = [i for i in occ[v] if i in livec]
        sc = set()
        for i in inv:
            sc |= {u for u, s in cls[i]}
        nb = list(sc - {v})
        maxw = max(maxw, len(nb))
        livec.difference_update(inv)
        forbidden = []
        for bits in itertools.product([0, 1], repeat=len(nb)):
            good = False
            for vv in (0, 1):
                val = dict(zip(nb, bits))
                val[v] = vv
                if all(any(val[u] == (1 if s else 0) for u, s in cls[i]) for i in inv):
                    good = True
                    break
            if not good:
                forbidden.append(bits)
        for fb in forbidden:
            c = [(u, not bool(b)) for u, b in zip(nb, fb)]
            ni = len(cls)
            cls.append(c)
            livec.add(ni)
            for u, s in c:
                occ[u].add(ni)
        for i in inv:
            for u, s in cls[i]:
                occ[u].discard(i)
        alive.discard(v)
    return maxw


def pick_minfill_mincount(alive, cnt):
    return min(alive, key=lambda x: cnt(x))


def pick_over_first(alive, cnt, thr=7):
    over = [v for v in alive if cnt(v) > thr]
    return over[0] if over else min(alive, key=lambda x: cnt(x))


if __name__ == "__main__":
    r = random.Random(0)
    print("compare elimination policies (max factor width):")
    print(" n    min-fill  over-7-first")
    for n in (30, 60, 120, 240):
        m = int(4.26 * n)
        rows = [[(v, r.random() < 0.5) for v in r.sample(range(n), 3)] for _ in range(m)]
        w1 = _elim(rows, pick_minfill_mincount)
        w2 = _elim(rows, pick_over_first)
        print(f" {n:4d}   {w1:6d}    {w2:6d}")
