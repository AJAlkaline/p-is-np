import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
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
d_lits = list(res["d_lits"])
counting = CountingFactory.last
nvars = counting.n
clauses = counting.saved_clauses
gates = list(counting.all_gates) + list(counting.fa_gates)
total = len(clauses)
last_use = counting.last_use
print("built t=%.1f vars=%d clauses=%d" % (time.time()-t0, nvars, total), flush=True)

solver = S.StreamingSword(nvars, last_use, total, prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=clauses, all_gates=gates)
solver.decision_guess = False
solver.defer_decisions = True
tlast = time.time()
for i, cl in enumerate(clauses):
    solver.add_clause(cl)
    if time.time() - tlast > 20:
        tlast = time.time()
        print("t=%.0f idx=%d active=%d bnd=%d deferred=%d dec=%d comp=%d unsat=%s" % (
            time.time()-t0, i, len(solver.clauses), len(solver.boundary),
            len(solver.deferred), solver.decisions, solver.common_decisions,
            solver.unsat), flush=True)
    if solver.unsat:
        break
print("stream done t=%.1f idx=%d active=%d bnd=%d deferred=%d dec=%d forced=%d common=%d unsat=%s" % (
    time.time()-t0, solver.clause_index, len(solver.clauses), len(solver.boundary),
    len(solver.deferred), solver.decisions, solver.forced_decisions,
    solver.common_decisions, solver.unsat), flush=True)
if solver.unsat:
    print("unsat during stream", flush=True)
    sys.exit(0)

residual = [list(cl) for cl in solver.clauses.values()]
print("residual clauses=%d (t=%.1f)" % (len(residual), time.time()-t0), flush=True)
from pysat.solvers import Cadical195
t1 = time.time()
ps = Cadical195(bootstrap_with=residual)
sat = ps.solve()
print("cadical residual sat=%s in %.1fs" % (sat, time.time()-t1), flush=True)
if not sat:
    sys.exit(0)
pos = set(l for l in ps.get_model() if l > 0)
ps.delete()
model = {v: (v in pos) for v in range(2, nvars + 1)}
model.update(solver.assignments)
badlift = 0
for var, incident in reversed(solver.history):
    chosen = None
    for value in (False, True):
        model[var] = value
        if ls.verify(incident, model):
            chosen = value
            break
    if chosen is None:
        badlift += 1
    else:
        model[var] = chosen
print("lift failures:", badlift, flush=True)
bad = 0
for cl in clauses:
    if not any(model.get(abs(l), False) == (l > 0) for l in cl):
        bad += 1
        if bad > 5: break
print("verify bad clauses:", bad, flush=True)
d = 0
for lit in d_lits:
    d = (d << 1) | int(bool(model.get(abs(lit), False)))
expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
print("d_ok", d == expected, "t=%.1f" % (time.time()-t0), flush=True)
