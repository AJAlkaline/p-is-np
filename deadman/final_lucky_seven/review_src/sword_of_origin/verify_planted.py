import sys, time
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
clauses = counting.saved_clauses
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
for j, lit in enumerate(q_holder["q"]):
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
    iv = [litval(l) for l in ins]
    if any(x is None for x in iv):
        continue
    if kind == "xor3": o = iv[0] ^ iv[1] ^ iv[2]
    elif kind == "xor": o = iv[0] ^ iv[1]
    elif kind == "and": o = iv[0] & iv[1]
    elif kind == "or": o = iv[0] | iv[1]
    elif kind == "maj": o = 1 if sum(iv) >= 2 else 0
    elif kind == "mux": o = iv[1] if iv[0] else iv[2]
    else:
        continue
    val[abs(out)] = o
print("built+eval t=%.1f clauses=%d val=%d" % (time.time()-t0, len(clauses), len(val)), flush=True)
missing_vars = set()
for cl in clauses:
    for lit in cl:
        if abs(lit) not in val:
            missing_vars.add(abs(lit))
print("missing vars in clauses:", len(missing_vars), list(missing_vars)[:10], flush=True)
bad = 0
for cl in clauses:
    ok = False
    for lit in cl:
        v = val.get(abs(lit))
        if v is None:
            continue
        if v == (lit > 0):
            ok = True
            break
    if not ok:
        bad += 1
        if bad <= 5:
            print("  bad clause:", cl, flush=True)
print("bad clauses: %d of %d (t=%.1f)" % (bad, len(clauses), time.time()-t0), flush=True)
