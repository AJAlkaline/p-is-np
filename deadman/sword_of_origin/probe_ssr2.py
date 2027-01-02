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
sha_mod._ch = fast_ch; sha_mod._maj = fast_maj
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=0,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
raw = [tuple(cl) for cl in c.clauses]
current = cc.subsumption_reduce(raw)
print("reduced", len(current), flush=True)
t = time.time()
literal_sets = [set(clause) for clause in current]
occurrences = {}
for index, literals in enumerate(literal_sets):
    for literal in literals:
        occurrences.setdefault(literal, []).append(index)
print("index %.2f maxocc %d" % (time.time()-t, max(len(v) for v in occurrences.values())), flush=True)

t = time.time()
shrinks = 0
for index, clause in enumerate(current):
    clause_set = literal_sets[index]
    shrink = None
    for literal in clause:
        if literal not in clause_set:
            continue
        without = clause_set - {literal}
        cprime = without | {-literal}
        for other_index in occurrences.get(-literal, ()):
            if other_index == index:
                continue
            other_set = literal_sets[other_index]
            if len(other_set) > len(clause_set):
                continue
            if other_set <= cprime:
                shrink = literal
                break
        if shrink is not None:
            break
    if shrink is not None:
        shrinks += 1
print("one pass %.2f shrinks %d" % (time.time()-t, shrinks), flush=True)
