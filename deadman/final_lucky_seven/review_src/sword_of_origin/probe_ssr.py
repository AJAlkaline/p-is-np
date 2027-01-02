import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import clause_cleanup as cc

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
        c.add_clause([c.notl(a), b]); c.add_clause([a, c.notl(b)])
    return 1, q
sha_mod._ch = fast_ch; sha_mod._maj = fast_maj; circuit_mod.add_tail = fast_add_tail
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=0,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
raw = [tuple(cl) for cl in c.clauses]
t = time.time()
current = cc.subsumption_reduce(raw)
print("subsumption", time.time() - t, len(current), flush=True)

t = time.time()
literal_sets = [set(clause) for clause in current]
occurrences = {}
for index, literals in enumerate(literal_sets):
    for literal in literals:
        occurrences.setdefault(literal, []).append(index)
print("index", time.time() - t, "lits", sum(len(s) for s in literal_sets), "maxocc", max(len(v) for v in occurrences.values()), flush=True)

t = time.time()
shrinks = 0
for index, clause in enumerate(current):
    clause_set = literal_sets[index]
    shrink = None
    for literal in clause:
        if literal not in clause_set:
            continue
        without = clause_set - {literal}
        for other_index in occurrences.get(-literal, ()):
            if other_index == index:
                continue
            other_without = literal_sets[other_index] - {-literal}
            if other_without <= without:
                shrink = literal
                break
        if shrink is not None:
            break
    if shrink is not None:
        shrinks += 1
print("one pass", time.time() - t, "shrinks", shrinks, flush=True)
