import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import clause_cleanup as cc

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

class FastCNF(S.MinimalGates, sha_mod.CNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
def fast_ch(c, e, f, g):
    return [c.MUX(e[i], f[i], g[i]) for i in range(32)]
def fast_maj(c, a, b, c_):
    return [c.MAJ(a[i], b[i], c_[i]) for i in range(32)]
sha_mod._ch = fast_ch; sha_mod._maj = fast_maj

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
print("build %.2fs vars %d clauses %d" % (time.time()-t0, c.n, len(c.clauses)), flush=True)
raw = [tuple(cl) for cl in c.clauses]

def step(name, fn):
    t = time.time()
    out = fn()
    n = len(out) if hasattr(out, "__len__") else out
    print("%s: %.2fs -> %s" % (name, time.time() - t, n), flush=True)
    return out

r1 = step("canonicalize", lambda: cc.canonicalize(raw))
r2 = step("subsumption_reduce", lambda: cc.subsumption_reduce(r1))
r3 = step("self_subsume_resolution", lambda: cc.self_subsume_resolution(r2))
r4 = step("subsumption_reduce2", lambda: cc.subsumption_reduce(r3))
r5 = step("unit_propagate", lambda: cc.unit_propagate_clauses(r4))
print("done", flush=True)
