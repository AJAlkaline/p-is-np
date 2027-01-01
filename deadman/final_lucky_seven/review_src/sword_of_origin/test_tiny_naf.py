import sys
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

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

def xor3_direct(c, a, b, d):
    o = c.var()
    for av in (0, 1):
        for bv in (0, 1):
            for dv in (0, 1):
                parity = av ^ bv ^ dv
                wrong = parity ^ 1
                lits = [c.notl(a) if av else a, c.notl(b) if bv else b,
                        c.notl(d) if dv else d, c.notl(o) if wrong else o]
                c.add_clause(lits)
    return o

class DirectGates(S.MinimalGates):
    def FA(self, a, b, c):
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
        return xor3_direct(self, a, b, c), self.MAJ(a, b, c)

class Tiny(DirectGates, sha_mod.CNF):
    pass

nb = 5
width = 12
for k in (1, 2, 3, 5, 7, 11, 13, 17, 19):
    for xval in range(1 << nb):
        c = Tiny()
        x = [c.var() for _ in range(nb)]
        out = naf_mul(c, x, k, width)
        for j in range(nb):
            c.add_clause([x[j] if ((xval >> j) & 1) else -x[j]])
        model = ls.dpll_solve(c.clauses, {})
        assert model is not None
        v = 0
        for i, lit in enumerate(out):
            if isinstance(lit, int) and lit in (0, 1):
                bit = lit
            else:
                var = abs(lit)
                val = model.get(var, False)
                bit = int(val == (lit > 0)) if var in model else 0
            v |= bit << i
        expect = (k * xval) % (1 << width)
        assert v == expect, (k, xval, v, expect)
print("naf_mul + direct FA small variable test OK")
