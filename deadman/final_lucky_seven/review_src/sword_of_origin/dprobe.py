import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 16
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

class FastCNF(S.MinimalGates, sha_mod.CNF):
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
print("rounds=%d vars=%d clauses=%d" % (ROUNDS, c.n, len(clauses)), flush=True)

def probe(v0, val, cap=200000):
    assign = {v0: val}
    queue = [v0]
    nass = 1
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
            if not un: return True, nass
            if len(un) == 1:
                u = un[0]; uv = abs(u); uval = u > 0
                if uv in assign:
                    if assign[uv] != uval: return True, nass
                else:
                    assign[uv] = uval; nass += 1; queue.append(uv)
        if nass > cap:
            return False, nass
    return False, nass

d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
t0 = time.time()
big = []
for j in range(256):
    v = 2 + j  # d_lits msb->lsb
    r0 = probe(v, False)
    r1 = probe(v, True)
    planted = (d >> (255 - j)) & 1
    if max(r0[1], r1[1]) > 100 or r0[0] or r1[0]:
        big.append((j, v, planted, r0, r1))
print("d-bit probes with strong propagation or contradiction (%.1fs):" % (time.time()-t0))
for j, v, planted, r0, r1 in big:
    print("  bit_idx=%d var=%d planted=%d 0->(contra=%s,n=%d) 1->(contra=%s,n=%d)" % (
        j, v, planted, r0[0], r0[1], r1[0], r1[1]))
print("count strong:", len(big))
