import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = 64
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)
BaseCNF = sha_mod.CNF
class FastCNF(S.MinimalGates, BaseCNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=515):
    if n is None:
        n = circuit_mod.N_ORDER
    d_lsb = list(reversed(d_lits_msb))
    A = circuit_mod.mul_const(c, k_eff_lsb, s, width)
    A = circuit_mod.add_w(c, A, circuit_mod.const_word_lsb(n * n, width))
    Rd = circuit_mod.mul_const(c, d_lsb, r, width)
    q = [c.var() for _ in range(258)]
    Qn = circuit_mod.mul_const(c, q, n, width)
    B = circuit_mod.add_w(c, Rd, Qn)
    B = circuit_mod.add_w(c, B, circuit_mod.const_word_lsb(z, width))
    for i in range(width):
        a = A[i]; b = B[i]
        c.add_clause([c.notl(a), b]); c.add_clause([a, c.notl(b)])
    return 1, q
sha_mod._ch = fast_ch; sha_mod._maj = fast_maj; circuit_mod.add_tail = fast_add_tail

res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
clauses = [tuple(cl) for cl in c.clauses]
pos = {}; neg = {}
for ci, cl in enumerate(clauses):
    for lit in cl:
        (pos if lit > 0 else neg).setdefault(abs(lit), []).append(ci)
print("built vars=%d clauses=%d" % (c.n, len(clauses)), flush=True)

def close(base):
    assign = dict(base)
    queue = list(base)
    while queue:
        v = queue.pop()
        vv = assign[v]
        lids = neg.get(v, ()) if vv else pos.get(v, ())
        for ci in lids:
            cl = clauses[ci]
            un = []; sat = False
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None: un.append(lit)
                elif av == (lit > 0): sat = True; break
            if sat: continue
            if not un: return None
            if len(un) == 1:
                u = un[0]; uv = abs(u); uval = u > 0
                if uv in assign:
                    if assign[uv] != uval: return None
                else:
                    assign[uv] = uval; queue.append(uv)
    return assign

def probe_count(assign, var, val):
    if var in assign:
        return 0 if assign[var] != val else len(assign)
    a2 = dict(assign); a2[var] = val
    queue = [var]
    n = len(a2)
    while queue:
        v = queue.pop(); vv = a2[v]
        lids = neg.get(v, ()) if vv else pos.get(v, ())
        for ci in lids:
            cl = clauses[ci]
            un = []; sat = False
            for lit in cl:
                av = a2.get(abs(lit))
                if av is None: un.append(lit)
                elif av == (lit > 0): sat = True; break
            if sat: continue
            if not un: return -1
            if len(un) == 1:
                u = un[0]; uv = abs(u); uval = u > 0
                if uv in a2:
                    if a2[uv] != uval: return -1
                else:
                    a2[uv] = uval; queue.append(uv); n += 1
    return n - len(assign)

base = close({2: True})
print("base after d_msb=1: closure size", len(base) if base else None, flush=True)
if base is not None:
    strong = []
    t = time.time()
    for j in range(1, 256):
        v = 2 + j
        if v in base: continue
        n0 = probe_count(base, v, False)
        n1 = probe_count(base, v, True)
        if max(n0, n1) > 100 or n0 < 0 or n1 < 0:
            strong.append((j, v, n0, n1))
    print("strong d bits given d_msb=1 (%.1fs):" % (time.time()-t), flush=True)
    for s in strong[:40]:
        print("  bit_idx=%d var=%d 0->%d 1->%d" % s)
    print("count strong:", len(strong), flush=True)
