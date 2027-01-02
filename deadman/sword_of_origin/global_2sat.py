import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=0)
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
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=0,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
clauses = [tuple(cl) for cl in c.clauses]
pos = {}; neg = {}
for ci, cl in enumerate(clauses):
    for lit in cl:
        (pos if lit > 0 else neg).setdefault(abs(lit), []).append(ci)

assign = {}
t0 = time.time()
# units
units = [cl[0] for cl in clauses if len(cl) == 1]
queue = []
for u in units:
    v = abs(u); val = u > 0
    if v in assign:
        if assign[v] != val: print("unit conflict")
    else:
        assign[v] = val; queue.append(v)
print("seed units", len(units), "assigned", len(assign), flush=True)

def propagate_queue(queue):
    touched = set()
    while queue:
        v = queue.pop()
        val = assign[v]
        lids = neg.get(v, []) if val else pos.get(v, [])
        for ci in lids:
            cl = clauses[ci]
            un = []; sat = False
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None: un.append(lit)
                elif av == (lit > 0): sat = True; break
            if sat: continue
            if not un: return None, touched
            if len(un) == 1:
                u = un[0]; uv = abs(u); uv_val = u > 0
                if uv in assign:
                    if assign[uv] != uv_val: return None, touched
                else:
                    assign[uv] = uv_val; queue.append(uv)
            else:
                for lit in un: touched.add(abs(lit))
    return touched, touched

rounds = 0
while True:
    touched, _ = propagate_queue(queue)
    if touched is None:
        print("CONTRADICTION"); break
    # 2SAT closure on touched unassigned vars
    changed = False
    for v in sorted(touched):
        if v in assign: continue
        ids = set(pos.get(v, ())) | set(neg.get(v, ()))
        block = []; bad = False
        for ci in ids:
            cl = clauses[ci]
            un = []; sat = False
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None: un.append(lit)
                elif av == (lit > 0): sat = True; break
            if sat: continue
            if not un: print("empty"); bad = True; break
            if len(un) > 3: bad = True; break
            block.append(tuple(un))
        if bad or not block: continue
        try:
            fs, ts = ls.centered_block_sides(block, v)
        except ValueError:
            continue
        if not fs and not ts:
            print("2sat both unsat on", v); touched = None; break
        if fs != ts:
            assign[v] = ts; queue.append(v); changed = True
    if touched is None: break
    rounds += 1
    if not changed:
        break
    if rounds % 5 == 0:
        print("2sat round %d assigned %d t=%.1f" % (rounds, len(assign), time.time()-t0), flush=True)
print("GLOBAL 2SAT closure: assigned %d of %d vars, rounds %d, t=%.1f" % (
    len(assign), c.n, rounds, time.time()-t0), flush=True)
