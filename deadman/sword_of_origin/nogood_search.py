import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
MAX_ATTEMPTS = int(sys.argv[2]) if len(sys.argv) > 2 else 100
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

BaseCNF = sha_mod.CNF
class CountingFactory(S.CountingCNF):
    last = None
    def __init__(self):
        super().__init__()
        CountingFactory.last = self
sha_mod.CNF = CountingFactory
circuit_mod.CNF = CountingFactory
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
sha_mod._ch = fast_ch
sha_mod._maj = fast_maj

t0 = time.time()
c = CountingFactory()
n = circuit_mod.N_ORDER
z = int(public[0]["z"], 16) if isinstance(public[0]["z"], str) else int(public[0]["z"])
rr = int(public[0]["r"], 16) if isinstance(public[0]["r"], str) else int(public[0]["r"])
ss = int(public[0]["s"], 16) if isinstance(public[0]["s"], str) else int(public[0]["s"])
z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
d_lits = [c.var() for _ in range(256)]
out, prev = sha_mod.nonce_cnf(c, d_lits, z_bits, rounds=ROUNDS, core="rfc6979",
                              index=0, return_prev=True, extra_bytes=None)
k_eff, sign, k_m = circuit_mod.effective_nonce(c, out, mask_bits=0, mask_mode="truncate")
r_inv = pow(rr, -1, n)
const_c = (ss * r_inv) % n
const_e = (-z * r_inv) % n
W = 515
T = circuit_mod.mul_const(c, k_eff, const_c, W)
T = circuit_mod.add_w(c, T, circuit_mod.const_word_lsb(const_e, W))
q = [c.var() for _ in range(257)]
Qn = circuit_mod.mul_const(c, q, n, W)
d_lsb = list(reversed(d_lits))
d_ext = d_lsb + [0] * (W - 256)
B = circuit_mod.add_w(c, Qn, d_ext)
for i in range(W):
    a = T[i]; b = B[i]
    c.add_clause([c.notl(a), b])
    c.add_clause([a, c.notl(b)])
nvars = c.n
total = c.clause_count
gates = list(c.all_gates) + list(c.fa_gates)
clauses = c.saved_clauses
print("built affine circuit t=%.1f vars=%d clauses=%d" % (time.time()-t0, nvars, total), flush=True)

first = array("i", [-1]) * (nvars + 1)
for i, cl in enumerate(clauses):
    for lit in cl:
        v = abs(lit)
        if v <= nvars and first[v] == -1:
            first[v] = i
last_rev = array("i", [-1]) * (nvars + 1)
for v in range(2, nvars + 1):
    if first[v] >= 0:
        last_rev[v] = total - 1 - first[v]
rev = list(reversed(clauses))

base = S.StreamingSword(nvars, last_rev, total, prefix_vars=set(abs(l) for l in d_lits),
                        full_clauses=rev, all_gates=gates)
FP, FN, GINC = base.full_pos, base.full_neg, base.gate_incidence
coef_by_var = {}
pb_rhs = [-const_e]
def add_pb_term(w, lit):
    if lit == 0: return
    if lit == 1:
        pb_rhs[0] -= w; return
    v = abs(lit)
    if lit > 0:
        coef_by_var[v] = coef_by_var.get(v, 0) + w
    else:
        pb_rhs[0] -= w
        coef_by_var[v] = coef_by_var.get(v, 0) - w
for j, lit in enumerate(k_eff): add_pb_term(const_c << j, lit)
for h, lit in enumerate(q): add_pb_term(-(n << h), lit)
for i, lit in enumerate(d_lsb): add_pb_term(-(1 << i), lit)
pb_terms = [(coef, v) for v, coef in coef_by_var.items() if coef != 0]
print("index built t=%.1f" % (time.time()-t0), flush=True)
exp_d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
nogoods = []
nogood_set = set()

t1 = time.time()
found = None
for attempt in range(1, MAX_ATTEMPTS + 1):
    ta = time.time()
    solver = S.StreamingSword(nvars, last_rev, total, prefix_vars=set(),
                              full_clauses=None, all_gates=None)
    solver.full_clauses = rev
    solver.full_pos = FP
    solver.full_neg = FN
    solver.gates = gates
    solver.gate_incidence = GINC
    solver.pb_terms = pb_terms
    solver.pb_rhs = pb_rhs[0]
    solver.ready_batch = 1
    solver.nogoods = list(nogoods)
    for cl in rev:
        solver.add_clause(cl)
        if solver.unsat:
            break
    model = None
    if not solver.unsat:
        try:
            model = solver.finish()
        except Exception as e:
            model = None
    ng_len = len(solver.decided_guesses)
    print("attempt %d t=%.1f idx=%d dec=%d guess=%d forced=%d common=%d asg=%d unsat=%s sat=%s ng_in=%d ng_out=%d" % (
        attempt, time.time()-ta, solver.clause_index, solver.decisions,
        solver.guess_decisions, solver.forced_decisions, solver.common_decisions,
        len(solver.assignments), solver.unsat, model is not None, len(nogoods), ng_len), flush=True)
    if model is not None:
        d = 0
        for lit in d_lits:
            d = (d << 1) | int(bool(model.get(abs(lit), False)))
        print("SAT attempt %d d_ok %s total=%.1f" % (attempt, d == exp_d, time.time()-t1), flush=True)
        found = (attempt, d)
        break
    if ng_len:
        ng = frozenset(solver.decided_guesses)
        if ng not in nogood_set:
            # skip if a stronger existing nogood is a subset
            if not any(existing <= ng for existing in nogood_set):
                nogoods.append(tuple(sorted(ng)))
                nogood_set.add(ng)
print("done attempts=%d t=%.1f found=%s nogoods=%d" % (
    attempt, time.time()-t1, found is not None, len(nogoods)), flush=True)
