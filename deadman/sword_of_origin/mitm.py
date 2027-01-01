import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
CUT = int(sys.argv[2]) if len(sys.argv) > 2 else None
MODE = sys.argv[3] if len(sys.argv) > 3 else "guess"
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

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
d_lits = list(res["d_lits"])
nvars = c.n
clauses = [tuple(cl) for cl in c.clauses]
del c, res
total = len(clauses)
if CUT is None:
    CUT = total // 2
print("rounds=%d vars=%d clauses=%d cut=%d mode=%s (build %.1fs)" % (
    ROUNDS, nvars, total, CUT, MODE, time.time()-t0), flush=True)

last_fwd = array("i", [-1]) * (nvars + 1)
first_fwd = array("i", [-1]) * (nvars + 1)
for i, cl in enumerate(clauses):
    for lit in cl:
        v = abs(lit)
        if v > nvars:
            continue
        last_fwd[v] = i
        if first_fwd[v] == -1:
            first_fwd[v] = i
last_rev = array("i", [-1]) * (nvars + 1)
for v in range(2, nvars + 1):
    if first_fwd[v] >= 0:
        last_rev[v] = total - 1 - first_fwd[v]

prefix_vars = set(abs(l) for l in d_lits)

def make_solver(last_use):
    s = S.StreamingSword(nvars, last_use, total, prefix_vars=prefix_vars, full_clauses=None)
    if MODE == "sound":
        s.decision_guess = False
    return s

# forward side
sF = make_solver(last_fwd)
tlast = time.time()
for j, cl in enumerate(clauses[:CUT]):
    sF.add_clause(cl)
    if time.time() - tlast > 3:
        tlast = time.time()
        print("  F progress j=%d active=%d bnd=%d dec=%d asg=%d" % (
            j, len(sF.clauses), len(sF.boundary), sF.decisions, len(sF.assignments)), flush=True)
    if sF.unsat:
        break
print("F done t=%.1f idx=%d active=%d bnd=%d dec=%d asg=%d unsat=%s" % (
    time.time()-t0, sF.clause_index, len(sF.clauses), len(sF.boundary),
    sF.decisions, len(sF.assignments), sF.unsat), flush=True)
if sF.unsat:
    sys.exit(0)

# backward side
sB = make_solver(last_rev)
rev_clauses = list(reversed(clauses))
for cl in rev_clauses[:total - CUT]:
    sB.add_clause(cl)
    if sB.unsat:
        break
print("B done t=%.1f idx=%d active=%d bnd=%d dec=%d asg=%d unsat=%s" % (
    time.time()-t0, sB.clause_index, len(sB.clauses), len(sB.boundary),
    sB.decisions, len(sB.assignments), sB.unsat), flush=True)
if sB.unsat:
    sys.exit(0)

# check assignment conflicts
conflict = [v for v in sF.assignments if v in sB.assignments and sF.assignments[v] != sB.assignments[v]]
if conflict:
    print("assignment conflict vars:", len(conflict), conflict[:10], flush=True)
    sys.exit(0)

combined = list(sF.clauses.values()) + list(sB.clauses.values())
print("combined residual clauses=%d f_bnd=%d b_bnd=%d" % (
    len(combined), len(sF.boundary), len(sB.boundary)), flush=True)

if not combined:
    model = {}
else:
    last_c = array("i", [-1]) * (nvars + 1)
    for i, cl in enumerate(combined):
        for lit in cl:
            v = abs(lit)
            if v <= nvars:
                last_c[v] = i
    sC = S.StreamingSword(nvars, last_c, len(combined), prefix_vars=set(), full_clauses=None)
    if MODE == "sound":
        sC.decision_guess = False
    for cl in combined:
        sC.add_clause(cl)
        if sC.unsat:
            break
    print("C done t=%.1f active=%d bnd=%d dec=%d asg=%d unsat=%s" % (
        time.time()-t0, len(sC.clauses), len(sC.boundary), sC.decisions,
        len(sC.assignments), sC.unsat), flush=True)
    if sC.unsat:
        sys.exit(0)
    try:
        model = sC.finish()
    except Exception as e:
        print("C finish exception", repr(e), flush=True)
        model = None

if model is None:
    print("no model", flush=True)
    sys.exit(0)
model = dict(model)
model.update(sF.assignments)
model.update(sB.assignments)
for var, incident in reversed(sF.history):
    chosen = None
    for value in (False, True):
        model[var] = value
        if ls.verify(incident, model):
            chosen = value
            break
    if chosen is None:
        print("F lift failed", var, flush=True); sys.exit(0)
    model[var] = chosen
for var, incident in reversed(sB.history):
    chosen = None
    for value in (False, True):
        model[var] = value
        if ls.verify(incident, model):
            chosen = value
            break
    if chosen is None:
        print("B lift failed", var, flush=True); sys.exit(0)
    model[var] = chosen

bad = 0
for cl in clauses:
    if not any(model.get(abs(l), False) == (l > 0) for l in cl):
        bad += 1
print("verify bad clauses:", bad, "of", total, flush=True)
d = 0
for lit in d_lits:
    d = (d << 1) | int(bool(model.get(abs(lit), False)))
expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
print("d_ok", d == expected, "t=%.1f" % (time.time()-t0), flush=True)
