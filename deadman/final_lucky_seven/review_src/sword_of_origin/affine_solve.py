import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
MODE = sys.argv[2] if len(sys.argv) > 2 else ""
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
print("constants: c bits=%d, e bits=%d" % (const_c.bit_length(), const_e.bit_length()), flush=True)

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
print("built affine circuit t=%.1f vars=%d clauses=%d gates=%d" % (
    time.time()-t0, nvars, total, len(gates)), flush=True)
clauses = c.saved_clauses
last_use = c.last_use

t1 = time.time()
solver = S.StreamingSword(nvars, last_use, total, prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=clauses, all_gates=gates)
if MODE == "scc":
    solver.use_binary_scc = True
if MODE == "sound":
    solver.decision_guess = False
if MODE == "prefix":
    solver.prefer_prefix = True
if MODE == "batch1":
    solver.ready_batch = 1
if MODE == "climb":
    solver.ready_batch = 1
    solver.decision_limit = 8
if MODE == "batch1s":
    solver.ready_batch = 1
    solver.decision_guess = False

# algebra-aware PB constraint: c*k + e = q*n + d (LSB-first bit lists)
coef_by_var = {}
pb_rhs = [-const_e]
def add_pb_term(w, lit):
    if lit == 0:
        return
    if lit == 1:
        pb_rhs[0] -= w
        return
    v = abs(lit)
    if lit > 0:
        coef_by_var[v] = coef_by_var.get(v, 0) + w
    else:
        pb_rhs[0] -= w
        coef_by_var[v] = coef_by_var.get(v, 0) - w
for j, lit in enumerate(k_eff):
    add_pb_term(const_c << j, lit)
for h, lit in enumerate(q):
    add_pb_term(-(n << h), lit)
for i, lit in enumerate(d_lsb):
    add_pb_term(-(1 << i), lit)
solver.pb_terms = [(coef, v) for v, coef in coef_by_var.items() if coef != 0]
solver.pb_rhs = pb_rhs[0]
print("pb terms=%d" % len(solver.pb_terms), flush=True)
print("solver init t=%.1f mode=%s" % (time.time()-t1, MODE), flush=True)
tlast = time.time()
for i, cl in enumerate(clauses):
    solver.add_clause(cl)
    if time.time() - tlast > 20:
        tlast = time.time()
        print("t=%.0f idx=%d active=%d bnd=%d dec=%d g=%d f=%d c=%d asg=%d unsat=%s" % (
            time.time()-t1, i, len(solver.clauses), len(solver.boundary),
            solver.decisions, solver.guess_decisions, solver.forced_decisions,
            solver.common_decisions, len(solver.assignments), solver.unsat), flush=True)
    if solver.unsat:
        break
print("stream done t=%.1f idx=%d active=%d bnd=%d dec=%d guess=%d forced=%d common=%d asg=%d unsat=%s" % (
    time.time()-t1, solver.clause_index, len(solver.clauses), len(solver.boundary),
    solver.decisions, solver.guess_decisions, solver.forced_decisions,
    solver.common_decisions, len(solver.assignments), solver.unsat), flush=True)
if not solver.unsat:
    try:
        model = solver.finish()
    except Exception as e:
        model = None
        print("finish exc", repr(e), flush=True)
    print("model none:", model is None, flush=True)
    if model is not None:
        d = 0
        for lit in d_lits:
            d = (d << 1) | int(bool(model.get(abs(lit), False)))
        exp_d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
        print("SAT! d_ok", d == exp_d, flush=True)
        bad = 0
        for cl in clauses:
            if not any(model.get(abs(l), False) == (l > 0) for l in cl):
                bad += 1
                if bad > 5: break
        print("verify bad", bad, flush=True)
