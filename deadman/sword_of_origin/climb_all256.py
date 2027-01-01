import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab import crypto

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
REV = len(sys.argv) > 2 and sys.argv[2] == "rev"
N = crypto.N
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
z = int(public[0]["z"], 16) if isinstance(public[0]["z"], str) else int(public[0]["z"])
rr = int(public[0]["r"], 16) if isinstance(public[0]["r"], str) else int(public[0]["r"])
ss = int(public[0]["s"], 16) if isinstance(public[0]["s"], str) else int(public[0]["s"])
z32 = z.to_bytes(32, "big")
z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
d_lits = [c.var() for _ in range(256)]
out, prev = sha_mod.nonce_cnf(c, d_lits, z_bits, rounds=ROUNDS, core="rfc6979",
                              index=0, return_prev=True, extra_bytes=None)
k_eff, sign, k_m = circuit_mod.effective_nonce(c, out, mask_bits=0, mask_mode="truncate")
r_inv = pow(rr, -1, N)
const_c = (ss * r_inv) % N
const_e = (-z * r_inv) % N
W = 515
T = circuit_mod.mul_const(c, k_eff, const_c, W)
T = circuit_mod.add_w(c, T, circuit_mod.const_word_lsb(const_e, W))
q = [c.var() for _ in range(257)]
Qn = circuit_mod.mul_const(c, q, N, W)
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
last_use = c.last_use
print("built affine circuit t=%.1f vars=%d clauses=%d" % (time.time()-t0, nvars, total), flush=True)

full_source = list(reversed(clauses)) if REV else clauses
solver = S.StreamingSword(nvars, last_use, total, prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=full_source, all_gates=gates)
# PB constraint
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
for h, lit in enumerate(q): add_pb_term(-(N << h), lit)
for i, lit in enumerate(d_lsb): add_pb_term(-(1 << i), lit)
solver.pb_terms = [(coef, v) for v, coef in coef_by_var.items() if coef != 0]
solver.pb_rhs = pb_rhs[0]
print("solver ready t=%.1f" % (time.time()-t0), flush=True)

d_vars = [abs(l) for l in (list(reversed(d_lits)) if REV else d_lits)]
assign = {}
solver.assignments = assign
stats = {"nodes": 0, "backtracks": 0, "maxdepth": 0}

def leaf_check():
    dval = 0
    for lit in d_lits:
        v = abs(lit)
        if v not in assign:
            return False
        dval = (dval << 1) | (1 if assign[v] else 0)
    ob = next(crypto.rfc6979_stream(dval, z32))
    km = int.from_bytes(ob, "big")
    rhs = (z + rr * dval) % N
    k_eff0 = km % N
    k_eff1 = (N - km) % N
    return ((ss * k_eff0 - rhs) % N == 0) or ((ss * k_eff1 - rhs) % N == 0)

def dfs(index):
    stats["nodes"] += 1
    while index < 256 and d_vars[index] in assign:
        index += 1
    if index > stats["maxdepth"]:
        stats["maxdepth"] = index
    if index == 256:
        return leaf_check()
    v = d_vars[index]
    solver.assignments = assign
    c0, f0 = solver._probe_value(v, False)
    c1, f1 = solver._probe_value(v, True)
    opts = []
    if not c0: opts.append((False, f0))
    if not c1: opts.append((True, f1))
    if not opts:
        stats["backtracks"] += 1
        return False
    opts.sort(key=lambda t: -len(t[1]))
    for val, forced in opts:
        added = []
        for k, vv in forced.items():
            if k not in assign:
                assign[k] = vv
                added.append(k)
        if v not in assign:
            assign[v] = val
            added.append(v)
        if dfs(index + 1):
            return True
        for k in added:
            del assign[k]
        stats["backtracks"] += 1
        if time.time() - t0 > 600:
            return False
    return False

t1 = time.time()
ok = dfs(0)
print("DFS done ok=%s t=%.1f nodes=%d backtracks=%d maxdepth=%d" % (
    ok, time.time()-t1, stats["nodes"], stats["backtracks"], stats["maxdepth"]), flush=True)
if ok:
    dval = 0
    for lit in d_lits:
        dval = (dval << 1) | (1 if assign[abs(lit)] else 0)
    exp = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
    print("d_ok", dval == exp, flush=True)
