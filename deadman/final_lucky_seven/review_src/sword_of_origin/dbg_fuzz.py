import sys, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")
import jacsat, sweep_sat as S, sweep_sat_test as T
rng = random.Random(202612271)
for trial in range(3):
    n = rng.randint(4, 22); planted = rng.randrange(1 << n); clauses=[]
    for _ in range(rng.randint(0, 8)):
        vs = rng.sample(range(n), 3)
        allowed = ((planted >> vs[0]) ^ (planted >> vs[1]) ^ (planted >> vs[2])) & 1
        clauses += T.xor_clauses(vs, 1 ^ allowed)
    for _ in range(rng.randint(0, 12)):
        z, u, v = rng.sample(range(n), 3)
        zu=(planted>>z)&1; uu=(planted>>u)&1; vv=(planted>>v)&1
        L=(z, zu==(uu&vv))
        clauses += [[(z, not L[1]), (u, bool(uu))],
                    [(z, not L[1]), (v, bool(vv))],
                    [L, (u, not bool(uu)), (v, not bool(vv))]]
    for _ in range(rng.randint(0, 20)):
        vs = rng.sample(range(n), rng.randint(1, min(5, n)))
        lit=[(v, bool(rng.randrange(2))) for v in vs]
        if not any(((planted>>v)&1)==int(s) for v,s in lit):
            lit[0]=(vs[0], bool((planted>>vs[0])&1))
        clauses.append(lit)
    w=T.satisfies(clauses, planted)
    print("trial", trial, "n", n, "planted_satisfies", w, "nclauses", len(clauses))
    if not w:
        for ci,cl in enumerate(clauses):
            if not any(bool((planted>>v)&1)==s for v,s in cl):
                print("first bad clause", ci, cl, "literals truth", [((planted>>v)&1, s) for v,s in cl]); break
