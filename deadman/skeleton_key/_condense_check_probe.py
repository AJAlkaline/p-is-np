import itertools
import random
from collections import defaultdict, Counter

def brute(rows, n):
    return any(all(any(bits[v] == (1 if s else 0) for v, s in cl) for cl in rows)
               for bits in itertools.product([0, 1], repeat=n))

def var_val(d, w):
    return d[w]

def relation_uv(touch, u, v, lv):
    # exists assignment of lv (others) making all 'touch' clauses true, for given (a,b)?
    R = set()
    for a in (0, 1):
        for b in (0, 1):
            ok = False
            for bits in itertools.product([0, 1], repeat=len(lv)):
                val = dict(zip(lv, bits))
                val[u] = a
                val[v] = b
                if all(any(val[w] == (1 if s else 0) for w, s in c) for c in touch):
                    ok = True
                    break
            if ok:
                R.add((a, b))
    return R

def solve(rows, thr=7, check=True):
    cls = [list(r) for r in rows]
    occ = defaultdict(set)
    for i, c in enumerate(cls):
        for v, s in c:
            occ[v].add(i)
    alive = set(v for c in cls for v, s in c)
    livec = set(range(len(cls)))

    def cnt(v):
        return len([i for i in occ[v] if i in livec])

    while len(alive) > 1:
        over = [v for v in alive if cnt(v) > thr]
        if over:
            v = over[0]
            inv = [i for i in occ[v] if i in livec]
            nb = set()
            for i in inv:
                nb |= {u for u, s in cls[i]}
            nb.discard(v)
            nb &= alive
            if nb:
                u = min(nb, key=cnt)
                if check:
                    touch = [cls[i] for i in livec
                             if any(w in (u, v) for w, s in cls[i])]
                    lv = sorted(set(w for c in touch for w, s in c) - {u, v})
                    if len(lv) <= 12:
                        R = relation_uv(touch, u, v, lv)
                        # condensing forces u==v; if neither diagonal is locally realizable,
                        # the merge cannot hold in any model -> UNSAT
                        if (0, 0) not in R and (1, 1) not in R:
                            return ('UNSAT-merge', len(lv))
                uinv = [i for i in occ[u] if i in livec]
                for i in uinv:
                    cls[i] = [(v if w == u else w, s) for w, s in cls[i]]
                    occ[u].discard(i)
                    occ[v].add(i)
                alive.discard(u)
                continue
        v = min(alive, key=cnt)
        inv = [i for i in occ[v] if i in livec]
        sc = set()
        for i in inv:
            sc |= {u for u, s in cls[i]}
        nb = list(sc - {v})
        livec.difference_update(inv)
        if len(nb) > 18:
            return ('WIDE', len(nb), None)
        forb = []
        for bits in itertools.product([0, 1], repeat=len(nb)):
            good = False
            for vv in (0, 1):
                val = dict(zip(nb, bits))
                val[v] = vv
                if all(any(val[u] == (1 if s else 0) for u, s in cls[i]) for i in inv):
                    good = True
                    break
            if not good:
                forb.append(bits)
        if len(forb) == (1 << len(nb)):
            return ('UNSAT-block', len(nb))
        for fb in forb:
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
    rows2 = [[(w, s) for w, s in cls[i]] for i in livec]
    A = sorted(alive)
    for bits in itertools.product([0, 1], repeat=len(A)):
        val = dict(zip(A, bits))
        if all(any(val[w] == (1 if s else 0) for w, s in cl) for cl in rows2):
            return ('SAT', len(A))
    return ('UNSAT-final', len(A))


if __name__ == "__main__":
    r = random.Random(5)
    bad = 0
    tot = 0
    tal = Counter()
    lvmax = 0
    for t in range(400):
        n = r.randint(3, 10)
        m = r.randint(n, 4 * n)
        rows = [[(v, r.random() < 0.5) for v in r.sample(range(n), 3)] for _ in range(m)]
        res = solve(rows)
        status = res[0]
        if status == 'UNSAT-merge':
            lvmax = max(lvmax, res[1])
        b = brute(rows, n)
        tot += 1
        asat = not status.startswith('UNSAT')
        tal[(status.split('-')[0], 'SAT' if b else 'UNSAT')] += 1
        if asat != b and status != 'WIDE':
            bad += 1
            if bad <= 5:
                print('MISMATCH', status, 'brute', b, 'n', n, rows)
    print('tally', dict(tal))
    print(f'exactness (excl WIDE): {bad} mismatches / {tot}, max local-vars at merge check {lvmax}')
