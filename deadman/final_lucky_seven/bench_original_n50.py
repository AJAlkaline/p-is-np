import sys
import time
import random
from itertools import combinations, product

sys.path.insert(0, "review_src/sword_of_origin")
import sword_of_origin as so


def random_exact3(nvars, count, rng):
    pool = [
        tuple(v if s else -v for v, s in zip(vs, ss))
        for vs in combinations(range(1, nvars + 1), 3)
        for ss in product((False, True), repeat=3)
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


rng = random.Random(7)
clauses = random_exact3(50, 213, rng)
t = time.time()
r = so.solve_sword_of_origin(50, clauses)
print("original n=50 m=213:", r.status, "time %.2fs" % (time.time() - t))
