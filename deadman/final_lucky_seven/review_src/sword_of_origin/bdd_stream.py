import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.bdd import BDDManager

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
NODE_CAP = int(sys.argv[2]) if len(sys.argv) > 2 else 300_000
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

BaseCNF = sha_mod.CNF
class FastCNF(S.MinimalGates, BaseCNF):
    pass
sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF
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

class CountingFactory(S.CountingCNF):
    last = None
    def __init__(self):
        super().__init__()
        CountingFactory.last = self

t0 = time.time()
sha_mod.CNF = CountingFactory
circuit_mod.CNF = CountingFactory
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True,
    counter_bits=5, pin_counter=False)
d_lits = list(res["d_lits"])
counting = CountingFactory.last
del res
n = counting.n
last_use = counting.last_use
clauses = counting.saved_clauses
total = counting.clause_count
print("rounds=%d counting: vars=%d clauses=%d (%.1fs)" % (
    ROUNDS, n, total, time.time()-t0), flush=True)

mode = sys.argv[3] if len(sys.argv) > 3 else "lastuse"
vars_sorted = sorted(
    (v for v in range(2, n + 1) if v < len(last_use) and last_use[v] >= 0),
    key=lambda v: (last_use[v], v),
)
if mode == "creation":
    bdd_vars = sorted(v for v in range(2, n + 1) if v < len(last_use) and last_use[v] >= 0)
elif mode == "reverse":
    bdd_vars = sorted((v for v in range(2, n + 1) if v < len(last_use) and last_use[v] >= 0), reverse=True)
else:
    bdd_vars = vars_sorted
order = [v - 1 for v in bdd_vars]
manager = BDDManager(order)
print("bdd manager vars=%d (%.1fs)" % (len(order), time.time()-t0), flush=True)

def lu(v):
    return last_use[vars_sorted[v]] if False else last_use[v]

def reachable_count(manager, r):
    seen = set()
    stack = [abs(r)]
    nodes_arr = manager._nodes
    while stack:
        e = stack.pop()
        if e in seen or e <= 1:
            continue
        seen.add(e)
        _lvl, lo, hi = nodes_arr[e]
        stack.append(abs(lo)); stack.append(abs(hi))
    return len(seen)

root = 1
record = []
ptr = 0
nv = len(vars_sorted)
aborted = False
for i, cl in enumerate(clauses):
    root = manager.and_(root, manager.from_clause(cl))
    while ptr < nv and last_use[vars_sorted[ptr]] <= i:
        v0 = vars_sorted[ptr] - 1
        record.append((v0, root))
        root = manager.exists_var(root, v0)
        ptr += 1
    if root == 0:
        print("UNSAT at clause", i, "(%.1fs)" % (time.time()-t0), flush=True)
        break
    nodes = manager.node_count
    if i % 5000 == 0 or nodes > NODE_CAP:
        sup = len(manager.support_levels(root)) if root not in (0, 1) else 0
        reach = reachable_count(manager, root) if root not in (0, 1) else 1
        print("i=%d root=%d nodes=%d reach=%d support=%d pending=%d t=%.1f" % (
            i, root, nodes, reach, sup, nv - ptr, time.time()-t0), flush=True)
        if nodes > NODE_CAP:
            print("ABORT node cap", NODE_CAP)
            aborted = True
            break
if not aborted and root != 0:
    while ptr < nv:
        v0 = vars_sorted[ptr] - 1
        record.append((v0, root))
        root = manager.exists_var(root, v0)
        ptr += 1
    print("done root=%d nodes=%d t=%.1f" % (root, manager.node_count, time.time()-t0), flush=True)
    if root != 0:
        model = manager.model(root) or {}
        for v0, rb in reversed(record):
            m0 = dict(model); m0[v0] = False
            model[v0] = False if manager.evaluate(rb, m0) else True
        bad = 0
        for cl in clauses:
            ok = False
            for lit in cl:
                v0 = abs(lit) - 1
                val = model.get(v0, False)
                if val == (lit > 0):
                    ok = True; break
            if not ok:
                bad += 1
        d = 0
        for lit in d_lits:
            d = (d << 1) | int(bool(model.get(abs(lit) - 1, False)))
        expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
        print("verify bad clauses:", bad, "d_ok", d == expected, flush=True)
