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
circuit_mod.mul_const = naf_mul

def xor3_direct(c, a, b, d):
    o = c.var()
    for av in (0, 1):
        for bv in (0, 1):
            for dv in (0, 1):
                parity = av ^ bv ^ dv
                wrong = parity ^ 1
                lits = []
                lits.append(c.notl(a) if av else a)
                lits.append(c.notl(b) if bv else b)
                lits.append(c.notl(d) if dv else d)
                lits.append(c.notl(o) if wrong else o)
                c.add_clause(lits)
    return o

class DirectGates(S.MinimalGates):
    def FA(self, a, b, c):
        # fold constants / equalities like the binary XOR3/MAJ would
        for x, y, z in ((a, b, c), (b, a, c), (c, a, b)):
            pass
        if a == 0:
            return self.XOR(b, c), self.AND(b, c)
        if b == 0:
            return self.XOR(a, c), self.AND(a, c)
        if c == 0:
            return self.XOR(a, b), self.AND(a, b)
        if a == 1:
            return self.notl(self.XOR(b, c)), self.OR(b, c)
        if b == 1:
            return self.notl(self.XOR(a, c)), self.OR(a, c)
        if c == 1:
            return self.notl(self.XOR(a, b)), self.OR(a, b)
        if a == b:
            return c, a
        if a == -b:
            return self.notl(c), c
        if a == c:
            return b, a
        if a == -c:
            return self.notl(b), b
        if b == c:
            return a, b
        if b == -c:
            return self.notl(a), a
        s = xor3_direct(self, a, b, c)
        carry = self.MAJ(a, b, c)
        return s, carry

# Counting CNF using DirectGates
class CountingDirect(DirectGates, S.CountingCNF):
    pass

# use the same builder patches as naf_exp
class FastCNF(DirectGates, sha_mod.CNF):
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
print("DIRECT+NAF build", time.time() - t0, "vars", res["cnf"].n, "clauses", len(res["cnf"].clauses), flush=True)
