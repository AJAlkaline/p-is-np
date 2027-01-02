import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
MAX_ATTEMPTS = int(sys.argv[2]) if len(sys.argv) > 2 else 100
TIME_LIMIT = float(sys.argv[3]) if len(sys.argv) > 3 else 300.0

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

t_build = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
d_lits = list(res["d_lits"])
nvars = c.n
clauses = [tuple(cl) for cl in c.clauses]
del c, res
total = len(clauses)
first = array("i", [-1]) * (nvars + 1)
for i, cl in enumerate(clauses):
    for lit in cl:
        v = abs(lit)
        if v <= nvars and first[v] == -1:
            first[v] = i
last_use_rev = array("i", [-1]) * (nvars + 1)
for v in range(2, nvars + 1):
    if first[v] >= 0:
        last_use_rev[v] = total - 1 - first[v]
rev = list(reversed(clauses))
prefix = set(abs(l) for l in d_lits)

full_pos = {}
full_neg = {}
for idx, cl in enumerate(rev):
    for lit in cl:
        if lit > 0:
            full_pos.setdefault(lit, []).append(idx)
        else:
            full_neg.setdefault(-lit, []).append(idx)
print("rounds=%d build+index %.1fs vars=%d clauses=%d" % (
    ROUNDS, time.time()-t_build, nvars, total), flush=True)

FORCED = {}
PATH = []

def decide(self, var):
    c0, f0 = self._probe_value(var, False)
    c1, f1 = self._probe_value(var, True)
    if var in FORCED:
        chosen = FORCED[var]
        forced = f1 if chosen else f0
        if chosen and c1:
            self.unsat = True; return True
        if (not chosen) and c0:
            self.unsat = True; return True
    else:
        if c0 and c1:
            self.unsat = True; return True
        if c0:
            chosen, forced = True, f1
        elif c1:
            chosen, forced = False, f0
        elif len(f1) > len(f0):
            chosen, forced = True, f1
            PATH.append((var, True))
        else:
            chosen, forced = False, f0
            PATH.append((var, False))
    self.decisions += 1
    self._assign_variable(var, chosen)
    if self.unsat:
        return True
    for u, val in sorted(forced.items()):
        if u == var or u in self.assignments:
            continue
        if u in self.boundary:
            self._assign_variable(u, val)
            if self.unsat:
                return True
    return True
S.StreamingSword._decide_variable = decide

def new_solver():
    s = S.StreamingSword(nvars, last_use_rev, total, prefix_vars=prefix, full_clauses=None)
    s.full_clauses = rev
    s.full_pos = full_pos
    s.full_neg = full_neg
    return s

t0 = time.time()
attempts = 0
while attempts < MAX_ATTEMPTS and time.time() - t0 < TIME_LIMIT:
    attempts += 1
    FORCED.clear()
    for v, val in PATH:
        FORCED[v] = val
    solver = new_solver()
    for cl in rev:
        solver.add_clause(cl)
        if solver.unsat:
            break
    model = None
    err = None
    if not solver.unsat:
        try:
            model = solver.finish()
        except Exception as e:
            err = repr(e)
    if model is not None:
        d = 0
        for lit in d_lits:
            d = (d << 1) | int(bool(model.get(abs(lit), False)))
        expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
        print("SUCCESS attempt %d t=%.1f path=%d d_ok=%s" % (
            attempts, time.time()-t0, len(PATH), d == expected), flush=True)
        sys.exit(0)
    if attempts <= 20 or attempts % 20 == 0:
        print("attempt %d t=%.1f unsat=%s err=%s dec=%d path=%d bnd=%d" % (
            attempts, time.time()-t0, solver.unsat, err, solver.decisions,
            len(PATH), len(solver.boundary)), flush=True)
    while PATH:
        v, val = PATH[-1]
        if val is False:
            PATH[-1] = (v, True)
            break
        else:
            PATH.pop()
    else:
        print("exhausted search at attempt", attempts)
        break
print("done attempts=%d t=%.1f" % (attempts, time.time()-t0), flush=True)
