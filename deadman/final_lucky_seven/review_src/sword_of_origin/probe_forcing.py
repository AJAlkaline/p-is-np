import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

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

# occurrence lists
pos = {}
neg = {}
for ci, cl in enumerate(clauses):
    for lit in cl:
        if lit > 0:
            pos.setdefault(lit, []).append(ci)
        else:
            neg.setdefault(-lit, []).append(ci)

def propagate(var, value):
    # returns (contradiction, num_assigned)
    assign = {var: value}
    trail = [(var, value)]
    qi = 0
    contradiction = False
    while qi < len(trail):
        v, val = trail[qi]; qi += 1
        # clauses where literal is false: (v, not val)
        lids = neg.get(v, []) if val else pos.get(v, [])
        for ci in lids:
            cl = clauses[ci]
            unassigned = []
            sat = False
            for lit in cl:
                av = assign.get(abs(lit))
                if av is None:
                    unassigned.append(lit)
                elif av == (lit > 0):
                    sat = True; break
            if sat:
                continue
            if not unassigned:
                return (True, len(assign))
            if len(unassigned) == 1:
                u = unassigned[0]
                uv = abs(u)
                if uv in assign:
                    if assign[uv] != (u > 0):
                        return (True, len(assign))
                else:
                    assign[uv] = (u > 0)
                    trail.append((uv, u > 0))
    return (contradiction, len(assign))

print("maj vars sample first:", maj_vars[:3], "last:", maj_vars[-3:], flush=True)
# unit propagation from the equality units: count with no seed
# find unit clauses
units = [cl[0] for cl in clauses if len(cl) == 1]
print("unit clauses:", len(units), flush=True)

# test probes on a selection of carry vars
n = len(maj_vars)
idxs = sorted(set([0, 1, 2, 10, n//4, n//2, 3*n//4, n-1, n-2, n-3, n-10, n-20, n-50]))
for idx in idxs:
    if idx < 0 or idx >= n: continue
    v = maj_vars[idx]
    r0 = propagate(v, False)
    r1 = propagate(v, True)
    print("maj[%d]=var %d: set0 -> contradiction=%s assigned=%d ; set1 -> contradiction=%s assigned=%d" % (
        idx, v, r0[0], r0[1], r1[0], r1[1]), flush=True)
