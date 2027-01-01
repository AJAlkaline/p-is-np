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
q_holder = {}
def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=515):
    if n is None:
        n = circuit_mod.N_ORDER
    d_lsb = list(reversed(d_lits_msb))
    A = circuit_mod.mul_const(c, k_eff_lsb, s, width)
    A = circuit_mod.add_w(c, A, circuit_mod.const_word_lsb(n * n, width))
    Rd = circuit_mod.mul_const(c, d_lsb, r, width)
    q = [c.var() for _ in range(258)]
    q_holder["q"] = q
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
sign_lits = list(res["sign_lits"])
counting = CountingFactory.last
nvars = counting.n
clauses = counting.saved_clauses
total = len(clauses)
gates = list(counting.all_gates) + list(counting.fa_gates)
q_lits = q_holder["q"]
print("built t=%.1f vars=%d clauses=%d gates=%d" % (time.time()-t0, nvars, total, len(gates)), flush=True)

# evaluate planted assignment
d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
k_eff = int(truth[0]["k_eff"], 16) if isinstance(truth[0]["k_eff"], str) else int(truth[0]["k_eff"])
rr = int(public[0]["r"], 16) if isinstance(public[0]["r"], str) else int(public[0]["r"])
ss = int(public[0]["s"], 16) if isinstance(public[0]["s"], str) else int(public[0]["s"])
z = int(public[0]["z"], 16) if isinstance(public[0]["z"], str) else int(public[0]["z"])
n = circuit_mod.N_ORDER
q = (ss * k_eff + n * n - z - rr * d) // n
val = {}
for j, lit in enumerate(d_lits):
    val[abs(lit)] = (d >> (255 - j)) & 1
for j, lit in enumerate(q_lits):
    val[abs(lit)] = (q >> j) & 1
for lit in sign_lits:
    if lit not in (0, 1):
        val[abs(lit)] = 1 if truth[0]["flipped"] else 0
def litval(l):
    if l == 0: return 0
    if l == 1: return 1
    v = val.get(abs(l))
    if v is None: return None
    return v if l > 0 else 1 - v
for kind, out, ins in counting.all_gates:
    if kind in ("xor3", "xor", "and", "or", "maj", "mux"):
        iv = [litval(l) for l in ins]
        if any(x is None for x in iv):
            continue
        if kind == "xor3": o = iv[0] ^ iv[1] ^ iv[2]
        elif kind == "xor": o = iv[0] ^ iv[1]
        elif kind == "and": o = iv[0] & iv[1]
        elif kind == "or": o = iv[0] | iv[1]
        elif kind == "maj": o = 1 if sum(iv) >= 2 else 0
        elif kind == "mux": o = iv[1] if iv[0] else iv[2]
        val[abs(out)] = o
print("evaluated %d vars of %d" % (len(val), nvars), flush=True)

GUESSES = []
_orig = S.StreamingSword._decide_variable
def dec(self, var):
    g0 = self.guess_decisions
    r = _orig(self, var)
    if self.guess_decisions > g0:
        GUESSES.append((var, self.assignments.get(var)))
    return r
S.StreamingSword._decide_variable = dec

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
solver = S.StreamingSword(nvars, last_rev, total, prefix_vars=set(abs(l) for l in d_lits),
                          full_clauses=rev, all_gates=gates)
solver.guess_hint = val
print("solver init t=%.1f" % (time.time()-t0), flush=True)
for cl in rev:
    solver.add_clause(cl)
    if solver.unsat:
        break
print("stream done t=%.1f idx=%d unsat=%s dec=%d guess=%d forced=%d common=%d" % (
    time.time()-t0, solver.clause_index, solver.unsat, solver.decisions,
    solver.guess_decisions, solver.forced_decisions, solver.common_decisions), flush=True)
if not solver.unsat:
    try:
        model = solver.finish()
    except Exception as e:
        model = None
        print("finish exc", repr(e), flush=True)
    print("model none:", model is None, flush=True)
    if model is not None:
        dval = 0
        for lit in d_lits:
            dval = (dval << 1) | int(bool(model.get(abs(lit), False)))
        print("SAT model! d_ok", dval == d, flush=True)
        # check model against all stored clauses
        bad = 0
        for cl in clauses:
            if not any(model.get(abs(l), False) == (l > 0) for l in cl):
                bad += 1
                if bad > 5: break
        print("verify bad clauses:", bad, flush=True)
wrong = 0
missing = 0
cats = {"chose_true_more": [0, 0], "chose_false_more": [0, 0], "tie": [0, 0]}
log = solver.guess_log
for var, chosen, n0, n1 in log:
    tv = val.get(var)
    if tv is None:
        missing += 1
        continue
    ok = bool(chosen) == bool(tv)
    if not ok:
        wrong += 1
    if n1 > n0:
        cats["chose_true_more"][0 if ok else 1] += 1
    elif n0 > n1:
        cats["chose_false_more"][0 if ok else 1] += 1
    else:
        cats["tie"][0 if ok else 1] += 1
print("guesses=%d wrong_vs_planted=%d missing=%d" % (len(log), wrong, missing), flush=True)
guess_vars = set(v for v, _, _, _ in log)
nonguess_bad = 0
nonguess_checked = 0
for v, chosen in solver.assignments.items():
    if v in guess_vars:
        continue
    tv = val.get(v)
    if tv is None:
        continue
    nonguess_checked += 1
    if bool(chosen) != bool(tv):
        nonguess_bad += 1
print("non-guess assignments checked=%d mismatch_vs_planted=%d" % (nonguess_checked, nonguess_bad), flush=True)
for k, v in cats.items():
    print("  %s: right=%d wrong=%d" % (k, v[0], v[1]), flush=True)
print("also: planted True count among guesses:", sum(1 for _,_,_,_ in log if val.get(_, None) is not None), flush=True)
pt = sum(1 for var,_,_,_ in log if val.get(var) == 1)
print("planted true among guesses:", pt, "of", len(log), flush=True)
# breakdown by margin n1-n0 values
from collections import Counter
marg = Counter()
for var, chosen, n0, n1 in log:
    tv = val.get(var)
    if tv is None: continue
    ok = bool(chosen) == bool(tv)
    marg[(n1 - n0, ok)] += 1
for k in sorted(marg):
    print("  margin", k, marg[k], flush=True)
