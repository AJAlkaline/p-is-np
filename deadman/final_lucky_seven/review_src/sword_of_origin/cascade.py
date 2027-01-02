import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

M = int(sys.argv[1]) if len(sys.argv) > 1 else 1
TIMELIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
meta, public, truth = corpus.make(seed=0, m=M, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=0)
maj_vars = []
class Rec(S.MinimalGates):
    def MAJ(self, a, b, c):
        o = super().MAJ(a, b, c)
        if o > 1 and o not in (a, b, c, -a, -b, -c):
            maj_vars.append(o)
        return o
class FastCNF(Rec, sha_mod.CNF):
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

def probe(var, value, base):
    assign = dict(base)
    if var in assign:
        return (False, {}) if assign[var] == value else (True, {})
    assign[var] = value
    added = {var: value}
    queue = [var]
    touched = set()
    budget = 3000
    def propagate():
        nonlocal budget
        while queue:
            w = queue.pop()
            wv = assign[w]
            ids = neg.get(w, []) if wv else pos.get(w, [])
            for ci in ids:
                budget -= 1
                if budget <= 0: return "budget"
                cl = clauses[ci]
                un = []; sat = False
                for lit in cl:
                    av = assign.get(abs(lit))
                    if av is None: un.append(lit)
                    elif av == (lit > 0): sat = True; break
                if sat: continue
                if not un: return "contra"
                if len(un) == 1:
                    u = un[0]; uv = abs(u); uval = u > 0
                    if uv in assign:
                        if assign[uv] != uval: return "contra"
                    else:
                        assign[uv] = uval; added[uv] = uval; queue.append(uv)
                else:
                    for lit in un: touched.add(abs(lit))
        return "ok"
    st = propagate()
    if st == "contra": return True, added
    if st == "budget": return False, added
    changed = True
    while changed and budget > 0:
        changed = False
        for u in list(touched):
            if u in assign: continue
            budget -= 1
            if budget <= 0: return False, added
            ids = set(pos.get(u, ())) | set(neg.get(u, ()))
            block = []; ok = True
            for ci in ids:
                cl = clauses[ci]
                s = []; sat = False
                for lit in cl:
                    av = assign.get(abs(lit))
                    if av is None: s.append(lit)
                    elif av == (lit > 0): sat = True; break
                if sat: continue
                if not s: return True, added
                if len(s) > 3: ok = False; break
                block.append(tuple(s))
            if not ok or not block: continue
            try:
                fs, ts = ls.centered_block_sides(block, u)
            except ValueError:
                continue
            if not fs and not ts: return True, added
            if fs != ts:
                assign[u] = ts; added[u] = ts; touched.discard(u)
                queue.append(u); changed = True
                st = propagate()
                if st == "contra": return True, added
                if st == "budget": return False, added
    return False, added

# global assignment seed from units
assign = {}
for cl in clauses:
    if len(cl) == 1:
        lit = cl[0]
        v = abs(lit); val = lit > 0
        if v in assign and assign[v] != val:
            print("unit conflict"); sys.exit()
        assign[v] = val
print("units", len(assign), flush=True)
# global propagation via probes? do a first closure with a unit probe? just proceed.
t0 = time.time()
forced_events = 0
probed = 0
order = sorted(set(maj_vars), reverse=True)
for v in order:
    if time.time() - t0 > TIMELIMIT:
        break
    if v in assign:
        continue
    probed += 1
    c0, a0 = probe(v, False, assign)
    c1, a1 = probe(v, True, assign)
    if c0 and c1:
        print("both contra on", v); break
    if c0:
        assign.update(a1); forced_events += 1
    elif c1:
        assign.update(a0); forced_events += 1
    if probed % 2000 == 0:
        print("probed %d assigned %d forced %d t=%.1f" % (probed, len(assign), forced_events, time.time()-t0), flush=True)
print("DONE probed %d assigned %d forced_events %d t=%.1f" % (
    probed, len(assign), forced_events, time.time()-t0), flush=True)
