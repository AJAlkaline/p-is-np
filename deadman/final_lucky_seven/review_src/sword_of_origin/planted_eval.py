import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=0)

ops = {}
maj_vars = []
class Rec(S.MinimalGates):
    def _reg(self, kind, o, inputs):
        if isinstance(o, int) and o > 1 and o not in inputs and o not in (-i for i in inputs):
            ops.setdefault(o, (kind, tuple(inputs)))
    def AND(self, a, b):
        o = super().AND(a, b); self._reg("and", o, (a,b)); return o
    def OR(self, a, b):
        o = super().OR(a, b); self._reg("or", o, (a,b)); return o
    def XOR(self, a, b):
        o = super().XOR(a, b); self._reg("xor", o, (a,b)); return o
    def MUX(self, s, a, b):
        o = super().MUX(s, a, b); self._reg("mux", o, (s,a,b)); return o
    def MAJ(self, a, b, c):
        o = super().MAJ(a, b, c)
        if isinstance(o, int) and o > 1 and o not in (a,b,c,-a,-b,-c):
            maj_vars.append(o)
        self._reg("maj", o, (a,b,c)); return o
    def XOR3(self, a, b, c):
        o = super().XOR3(a, b, c); self._reg("xor3", o, (a,b,c)); return o

class FastCNF(Rec, sha_mod.CNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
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

res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=0,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
d = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
k_eff = int(truth[0]["k_eff"], 16) if isinstance(truth[0]["k_eff"], str) else int(truth[0]["k_eff"])
r = int(public[0]["r"], 16) if isinstance(public[0]["r"], str) else int(public[0]["r"])
s = int(public[0]["s"], 16) if isinstance(public[0]["s"], str) else int(public[0]["s"])
z = int(public[0]["z"], 16) if isinstance(public[0]["z"], str) else int(public[0]["z"])
n = circuit_mod.N_ORDER
q = (s * k_eff + n * n - z - r * d) // n

# source assignment
src = {}
src[258] = 1 if truth[0]["flipped"] else 0
for j, lit in enumerate(res["d_lits"]):
    src[abs(lit)] = (d >> (256 - 1 - j)) & 1
# q literals are LSB-first list
for j, lit in enumerate(q_holder["q"]):
    src[abs(lit)] = (q >> j) & 1

val_cache = {}
def val(lit):
    if lit == 0: return 0
    if lit == 1: return 1
    v = abs(lit)
    if v in val_cache:
        b = val_cache[v]
    elif v in src:
        b = src[v]
        val_cache[v] = b
    else:
        kind, ins = ops[v]
        a = val(ins[0])
        if kind == "xor3":
            b = a ^ val(ins[1]) ^ val(ins[2])
        elif kind == "maj":
            b = 1 if (a + val(ins[1]) + val(ins[2])) >= 2 else 0
        elif kind == "xor":
            b = a ^ val(ins[1])
        elif kind == "and":
            b = a & val(ins[1])
        elif kind == "or":
            b = a | val(ins[1])
        elif kind == "mux":
            b = val(ins[1]) if a else val(ins[2])
        else:
            raise ValueError(kind)
        val_cache[v] = b
    return b if lit > 0 else 1 - b

# verify planted eval satisfies all clauses
clauses = c.clauses
bad = 0
for cl in clauses:
    if not any(val(l) for l in cl):
        bad += 1
print("clauses unsatisfied under planted eval:", bad, "of", len(clauses), flush=True)
# Check heuristic on selected carries: does the branch with more propagation match planted value?
# We already know propagation counts from probe_forcing2 (unit-only). Compute planted value for same indices.
nn = len(maj_vars)
for idx in (0, 1, 2, 10, 13694, 27388, 41082, 54727, 54757, 54767, 54774, 54775, 54776):
    if idx < nn:
        v = maj_vars[idx]
        print("maj[%d]=%d planted=%d" % (idx, v, val(v)), flush=True)
