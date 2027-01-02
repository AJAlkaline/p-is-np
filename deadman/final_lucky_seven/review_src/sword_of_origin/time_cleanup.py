import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import clause_cleanup as cc
import xor_consolidation as xc

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=0)
class FastCNF(S.MinimalGates, sha_mod.CNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
def fast_add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=None, width=524):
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
        c.add_clause([c.notl(a), b])
        c.add_clause([a, c.notl(b)])
    return 1, q
sha_mod._ch = fast_ch
sha_mod._maj = fast_maj
circuit_mod.add_tail = fast_add_tail
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=0,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
raw = [tuple(cl) for cl in c.clauses]
print("raw", len(raw), flush=True)

def step(name, fn):
    t = time.time()
    out = fn()
    print("%s: %.2fs -> %s" % (name, time.time() - t, len(out) if hasattr(out, "__len__") else out), flush=True)
    return out

r1 = step("canonicalize", lambda: cc.canonicalize(raw))
r2 = step("subsumption_reduce", lambda: cc.subsumption_reduce(r1))
r3 = step("self_subsume_resolution", lambda: cc.self_subsume_resolution(r2))
r4 = step("subsumption_reduce2", lambda: cc.subsumption_reduce(r3))
r5 = step("unit_propagate_clauses", lambda: cc.unit_propagate_clauses(r4))
r6 = step("binary_equivalence_substitution", lambda: cc.binary_equivalence_substitution(r5[0], c.n))
print("done")
