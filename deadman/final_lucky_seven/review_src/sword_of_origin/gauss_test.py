import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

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
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = CountingFactory.last
t0 = time.time()
rows = []
for kind, out, inputs in c.all_gates:
    if kind not in ("xor", "xor3"):
        continue
    lits = [out] + list(inputs)
    mask = 0
    rhs = 0
    for l in lits:
        if l == 0 or l == 1:
            rhs ^= l
            continue
        mask ^= 1 << (abs(l) - 1)
        if l < 0:
            rhs ^= 1
    rows.append((mask, rhs))
print("xor rows", len(rows), flush=True)
# gaussian elimination, pivot = highest set bit
basis = {}
t = time.time()
maxw = 0
totalw = 0
for mask, rhs in rows:
    while mask:
        p = mask.bit_length() - 1
        br = basis.get(p)
        if br is None:
            basis[p] = (mask, rhs)
            w = mask.bit_count()
            if w > maxw: maxw = w
            totalw += w
            break
        mask ^= br[0]
        rhs ^= br[1]
    else:
        if rhs:
            print("INCONSISTENT", flush=True)
            break
print("basis size", len(basis), "elim %.1fs maxw %d avgw %.1f" % (
    time.time()-t, maxw, totalw / max(1, len(basis))), flush=True)
