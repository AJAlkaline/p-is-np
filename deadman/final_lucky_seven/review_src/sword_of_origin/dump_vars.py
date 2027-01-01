import sys
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus
from rfc6979lab import circuit as circuit_mod
from rfc6979lab import sha256_cnf as sha_mod

ROUNDS = 0

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)

roles = {}
create_idx = {}
order = []
_orig_init = streaming.CountingCNF.__init__
# Build a tracking counting factory
class Track(streaming.CountingCNF):
    def __init__(self):
        super().__init__()
        self.clause_log = []
    def var(self):
        v = super().var()
        roles[v] = "var"
        create_idx[v] = self.clause_count
        order.append(v)
        return v
    def _register_gate(self, kind, output, *inputs):
        roles[output] = kind
        return super()._register_gate(kind, output, *inputs)

orig_ch = getattr(sha_mod, "_ch", None)
orig_maj = getattr(sha_mod, "_maj", None)
orig_add_tail = getattr(circuit_mod, "add_tail", None)
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=524):
    if n is None:
        n = circuit_mod.N_ORDER
    d_lsb = list(reversed(d_lits_msb))
    print("tail start clause_count", getattr(c, "clause_count", None))
    A = circuit_mod.mul_const(c, k_eff_lsb, s, width)
    print("after A clause_count", getattr(c, "clause_count", None), "n", c.n)
    A = circuit_mod.add_w(c, A, circuit_mod.const_word_lsb(n * n, width))
    print("after A+const clause_count", getattr(c, "clause_count", None), "n", c.n)
    Rd = circuit_mod.mul_const(c, d_lsb, r, width)
    print("after Rd clause_count", getattr(c, "clause_count", None), "n", c.n)
    q = [c.var() for _ in range(258)]
    Qn = circuit_mod.mul_const(c, q, n, width)
    print("after Qn clause_count", getattr(c, "clause_count", None), "n", c.n)
    B = circuit_mod.add_w(c, Rd, Qn)
    print("after B1 clause_count", getattr(c, "clause_count", None), "n", c.n)
    B = circuit_mod.add_w(c, B, circuit_mod.const_word_lsb(z, width))
    print("after B2 clause_count", getattr(c, "clause_count", None), "n", c.n)
    for i in range(width):
        a = A[i]; b = B[i]
        c.add_clause([c.notl(a), b])
        c.add_clause([a, c.notl(b)])
    print("tail end clause_count", getattr(c, "clause_count", None), "n", c.n)
    return 1, q

sha_mod.CNF = Track
circuit_mod.CNF = Track
sha_mod._ch = fast_ch
sha_mod._maj = fast_maj
circuit_mod.add_tail = fast_add_tail
out = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True,
    counter_bits=5, pin_counter=False)
c = out["cnf"]
print("total vars", c.n, "clauses", c.clause_count)
print("number of d_lits vars etc: total order len", len(order))
for v in range(258, 360):
    print(v, "role=%s" % roles.get(v), "created@%d" % create_idx.get(v, -1), "last=%d" % c.last_use[v])
