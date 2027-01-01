import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
WIDTH = int(sys.argv[2]) if len(sys.argv) > 2 else 524

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

def naf_digits(k):
    digits = []
    i = 0
    while k:
        if k & 1:
            d = 2 - (k & 3)
            if d == -1:
                k += 1
            digits.append((i, d))
            k >>= 1
        else:
            k >>= 1
        i += 1
    return digits

orig_mul = circuit_mod.mul_const
def naf_mul(c, x, k, width):
    digits = naf_digits(k)
    if not digits:
        return [0] * width
    rows = []
    const = 0
    for pos, sign in digits:
        row = [0] * width
        if sign == 1:
            for j, b in enumerate(x):
                if j + pos < width:
                    row[j + pos] = b
        else:
            for j in range(width - pos):
                b = x[j] if j < len(x) else 0
                row[j + pos] = c.notl(b)
            const = (const + (1 << pos)) & ((1 << width) - 1)
        rows.append(row)
    if const:
        rows.append(circuit_mod.const_word_lsb(const, width))
    acc = rows[0]
    for row in rows[1:]:
        acc = circuit_mod.add_w(c, acc, row)
    return acc

# quick correctness test of naf_mul on small width with concrete literals
def test_small():
    from rfc6979lab.sha256_cnf import CNF
    for width in (8, 12):
        for k in range(1, 1 << (width // 2)):
            for xval in (0, 1, 3, (1 << (width // 2)) - 1):
                xbits = [(xval >> i) & 1 for i in range(width // 2)]
                c = CNF()
                out = naf_mul(c, xbits, k, width)
                model = {abs(l): (True if l > 0 else False) for l in []}
                # evaluate constants only by plugging xbits
                assign = {}
                for i, b in enumerate(xbits):
                    pass
                # evaluate circuit with constants 0/1 and vars represented as ints; simpler: treat xbits as 0/1 constants
                # naf_mul only uses notl on constants -> returns 0/1
                vals = []
                v = 0
                for i, lit in enumerate(out):
                    bit = 1 if lit == 1 else 0
                    v |= bit << i
                assert v == (k * xval) % (1 << width), (width, k, xval, v, (k*xval) % (1 << width))
    print("naf_mul small test OK", flush=True)
test_small()

circuit_mod.mul_const = naf_mul

class FastCNF(S.MinimalGates, sha_mod.CNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=WIDTH):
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
print("NAF build", time.time() - t0, "vars", res["cnf"].n, "clauses", len(res["cnf"].clauses), flush=True)

# sanity: evaluate planted assignment against clauses
c = res["cnf"]
d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
k_eff = int(truth[0]["k_eff"], 16) if isinstance(truth[0]["k_eff"], str) else int(truth[0]["k_eff"])
r = int(public[0]["r"], 16) if isinstance(public[0]["r"], str) else int(public[0]["r"])
s = int(public[0]["s"], 16) if isinstance(public[0]["s"], str) else int(public[0]["s"])
z = int(public[0]["z"], 16) if isinstance(public[0]["z"], str) else int(public[0]["z"])
n = circuit_mod.N_ORDER
q = (s * k_eff + n * n - z - r * d) // n
assert (s * k_eff + n * n - z - r * d) % n == 0
# build assignment by re-evaluating? We don't have per-var values; instead check via the builder's structure: not trivial.
# At least confirm the equality arithmetic holds at the planted point.
print("planted residual check:", s * k_eff + n * n == z + r * d + q * n)
print("q bits", q.bit_length())
