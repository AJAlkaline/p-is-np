import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

ROUNDS = 0
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

maj_vars = []
class RecGates(S.MinimalGates):
    def MAJ(self, a, b, c):
        o = super().MAJ(a, b, c)
        if o > 1 and o not in (a, b, c, -a, -b, -c):
            maj_vars.append(o)
        return o

class FastCNF(RecGates, sha_mod.CNF):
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

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
clauses = [tuple(cl) for cl in c.clauses]
print("build %.2fs vars %d clauses %d maj_vars %d" % (
    time.time() - t0, c.n, len(clauses), len(maj_vars)), flush=True)
print("maj sample first:", maj_vars[:3], "op:", maj_vars[len(maj_vars)//2], "last:", maj_vars[-3:], flush=True)

pos = {}
neg = {}
for ci, cl in enumerate(clauses):
    for lit in cl:
        if lit > 0:
            pos.setdefault(lit, []).append(ci)
        else:
            neg.setdefault(-lit, []).append(ci)

def simplify_clause(cl, assign):
    out = []
    for lit in cl:
        av = assign.get(abs(lit))
        if av is None:
            out.append(lit)
        elif av == (lit > 0):
            return None  # satisfied
    return tuple(out)

def propagate_with_2sat(var, value):
    assign = {var: value}
    queue = [var]
    qset = set([var])
    touched = set()
    contradictions = 0
    while queue:
        v = queue.pop()
        qset.discard(v)
        val = assign[v]
        lids = neg.get(v, []) if val else pos.get(v, [])
        for ci in lids:
            cl = clauses[ci]
            un = []
            sat = False
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None:
                    un.append(lit)
                elif av == (lit > 0):
                    sat = True; break
            if sat:
                continue
            if not un:
                return (True, assign, "unit")
            if len(un) == 1:
                u = un[0]; uv = abs(u); uv_val = u > 0
                if uv in assign:
                    if assign[uv] != uv_val:
                        return (True, assign, "unit")
                else:
                    assign[uv] = uv_val
                    queue.append(uv)
                    qset.add(uv)
            else:
                for lit in un:
                    touched.add(abs(lit))
    # 2SAT closure over touched unassigned vars
    changed = True
    while changed:
        changed = False
        for v in sorted(touched):
            if v in assign:
                continue
            ids = set(pos.get(v, ())) | set(neg.get(v, ()))
            block = []
            bad = False
            for ci in ids:
                s = simplify_clause(clauses[ci], assign)
                if s is None:
                    continue
                if not s:
                    return (True, assign, "2sat-empty")
                if len(s) > 3:
                    bad = True
                    break
                block.append(s)
            if bad or not block:
                continue
            try:
                fs, ts = ls.centered_block_sides(block, v)
            except ValueError:
                continue
            if not fs and not ts:
                return (True, assign, "2sat-both-unsat")
            if fs != ts:
                val = ts
                assign[v] = val
                queue.append(v)
                touched.discard(v)
                # unit propagate this new assignment
                lids = neg.get(v, []) if val else pos.get(v, [])
                queue_work = [v]
                while queue_work:
                    w = queue_work.pop()
                    wv = assign[w]
                    wlids = neg.get(w, []) if wv else pos.get(w, [])
                    for ci in wlids:
                        cl = clauses[ci]
                        un = []; sat = False
                        for lit in cl:
                            av = assign.get(abs(lit))
                            if av is None:
                                un.append(lit)
                            elif av == (lit > 0):
                                sat = True; break
                        if sat:
                            continue
                        if not un:
                            return (True, assign, "2sat-unit-contra")
                        if len(un) == 1:
                            u = un[0]; uv = abs(u); uv_val = u > 0
                            if uv in assign:
                                if assign[uv] != uv_val:
                                    return (True, assign, "2sat-unit-contra")
                            else:
                                assign[uv] = uv_val
                                queue_work.append(uv)
                                touched.add(uv)
                        else:
                            for lit in un:
                                touched.add(abs(lit))
                changed = True
    return (False, assign, "ok")

n = len(maj_vars)
idxs = sorted(set([0, 1, 2, 10, n//4, n//2, 3*n//4, n-1, n-2, n-3, n-10, n-20, n-50, n-100]))
for idx in idxs:
    if idx < 0 or idx >= n: continue
    v = maj_vars[idx]
    t = time.time()
    r0 = propagate_with_2sat(v, False)
    r1 = propagate_with_2sat(v, True)
    print("maj[%d]=%d: 0->(contra=%s,%s,n=%d) 1->(contra=%s,%s,n=%d) t=%.3f" % (
        idx, v, r0[0], r0[2], len(r0[1]), r1[0], r1[2], len(r1[1]), time.time()-t), flush=True)
