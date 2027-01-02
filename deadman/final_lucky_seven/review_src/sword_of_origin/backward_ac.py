import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 64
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
total = len(clauses)
gates = list(counting.all_gates) + list(counting.fa_gates)
print("built vars=%d clauses=%d gates=%d t=%.1f" % (nvars, total, len(gates), time.time()-t0), flush=True)
del res

t = time.time()
first = array("i", [-1]) * (nvars + 1)
for i, cl in enumerate(clauses):
    for lit in cl:
        v = abs(lit)
        if first[v] == -1:
            first[v] = i
last_rev = array("i", [-1]) * (nvars + 1)
for v in range(2, nvars + 1):
    if first[v] >= 0:
        last_rev[v] = total - 1 - first[v]
rev = list(reversed(clauses))
print("prep %.1fs" % (time.time()-t), flush=True)

t = time.time()
solver = S.StreamingSword(nvars, last_rev, total, prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=rev, all_gates=gates)
print("solver init %.1fs" % (time.time()-t), flush=True)

t = time.time()
for cl in rev:
    solver.add_clause(cl)
    if solver.unsat:
        break
print("stream %.1fs idx=%d active=%d bnd=%d dec=%d asg=%d guess=%d forced=%d common=%d unsat=%s" % (
    time.time()-t, solver.clause_index, len(solver.clauses), len(solver.boundary),
    solver.decisions, len(solver.assignments), solver.guess_decisions,
    solver.forced_decisions, solver.common_decisions, solver.unsat), flush=True)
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
        expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
        print("d_ok", d == expected, flush=True)
print("total %.1fs" % (time.time()-t0), flush=True)
