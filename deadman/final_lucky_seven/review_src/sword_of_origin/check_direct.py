import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit

def direct(rounds):
    random.seed(1)
    d = random.randrange(1, 2**256); z = random.randrange(1, 2**256)
    c = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979", rounds=rounds, pin_d=False, m=1)
    clauses = c["cnf"].clauses
    D = set(c["d_lits"])
    # last-use
    last = {}
    for i, cl in enumerate(clauses):
        for l in cl:
            last[abs(l)] = i
    internal = sorted((v for v in last if v not in D), key=lambda v: (last[v], v))
    factors = {}
    occ = {}
    refc = {}
    nxt = [0]
    maxw = 0; maxlive = 0
    def add(scope):
        fid = nxt[0]; nxt[0] += 1
        factors[fid] = scope
        for v in scope:
            refc[v] = refc.get(v, 0) + 1
            occ.setdefault(v, set()).add(fid)
        return fid
    def rem(fid):
        for v in factors[fid]:
            occ[v].discard(fid)
            refc[v] -= 1
            if refc[v] == 0:
                del refc[v]; del occ[v]
        del factors[fid]
    def elim(v):
        nonlocal maxw, maxlive
        fids = occ.get(v)
        if not fids: return
        sc = set()
        for fid in fids: sc.update(factors[fid])
        sc.discard(v)
        for fid in list(fids): rem(fid)
        new = tuple(sorted(sc))
        if new: add(new)
        maxw = max(maxw, len(new))
        maxlive = max(maxlive, len(refc))
    ptr = 0
    for k, cl in enumerate(clauses):
        add(tuple(abs(l) for l in cl))
        while ptr < len(internal) and last[internal[ptr]] <= k:
            elim(internal[ptr]); ptr += 1
    while ptr < len(internal):
        elim(internal[ptr]); ptr += 1
    print(f"direct rounds={rounds}: clauses={len(clauses)} MAX_SCOPE={maxw} MAX_LIVE={maxlive} final={len(refc)}")

for r in (2, 3, 4):
    direct(r)
