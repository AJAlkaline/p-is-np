import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
M = int(sys.argv[2]) if len(sys.argv) > 2 else 2
MODE = sys.argv[3] if len(sys.argv) > 3 else ""
PIN_SIGN = not (len(sys.argv) > 4 and sys.argv[4] == "nopin")
meta, public, truth = corpus.make(seed=0, m=M, mask_bits=0, grind=False, low_s=True,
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
d_lits = [c.var() for _ in range(256)]
d_lsb = list(reversed(d_lits))
W = 515
d_ext = d_lsb + [0] * (W - 256)
n_inv = None
for i in range(M):
    z = int(public[i]["z"], 16) if isinstance(public[i]["z"], str) else int(public[i]["z"])
    rr = int(public[i]["r"], 16) if isinstance(public[i]["r"], str) else int(public[i]["r"])
    ss = int(public[i]["s"], 16) if isinstance(public[i]["s"], str) else int(public[i]["s"])
    z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
    out, prev = sha_mod.nonce_cnf(c, d_lits, z_bits, rounds=ROUNDS, core="rfc6979",
                                  index=0, return_prev=True, extra_bytes=None)
    k_eff, sign, k_m = circuit_mod.effective_nonce(c, out, mask_bits=0, mask_mode="truncate")
    if PIN_SIGN:
        val = bool(truth[i]["flipped"])
        c.add_clause([sign if val else -sign])
    r_inv = pow(rr, -1, n)
    const_c = (ss * r_inv) % n
    const_e = (-z * r_inv) % n
    T = circuit_mod.mul_const(c, k_eff, const_c, W)
    T = circuit_mod.add_w(c, T, circuit_mod.const_word_lsb(const_e, W))
    q = [c.var() for _ in range(257)]
    Qn = circuit_mod.mul_const(c, q, n, W)
    B = circuit_mod.add_w(c, Qn, d_ext)
    for k in range(W):
        a = T[k]; b = B[k]
        c.add_clause([c.notl(a), b])
        c.add_clause([a, c.notl(b)])
    print("  sig %d built t=%.1f vars=%d clauses=%d" % (i, time.time()-t0, c.n, c.clause_count), flush=True)

nvars = c.n
total = c.clause_count
gates = list(c.all_gates) + list(c.fa_gates)
clauses = c.saved_clauses
print("built m=%d affine circuit t=%.1f vars=%d clauses=%d gates=%d" % (
    M, time.time()-t0, nvars, total, len(gates)), flush=True)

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

solver = S.StreamingSword(nvars, last_rev, total,
                          prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=rev, all_gates=gates)
if MODE == "batch1":
    solver.ready_batch = 1
if MODE == "scc":
    solver.use_binary_scc = True
if MODE == "sound":
    solver.decision_guess = False
if MODE == "climb":
    solver.ready_batch = 1
    solver.decision_limit = 8
print("solver init t=%.1f mode=%s" % (time.time()-t0, MODE), flush=True)

t1 = time.time()
tlast = time.time()
for i, cl in enumerate(rev):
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
