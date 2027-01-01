import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)

# replicate stream_solve_signed builder patches on the plain CNF class
class FastCNF(S.MinimalGates, sha_mod.CNF):
    pass

sha_mod.CNF = FastCNF
circuit_mod.CNF = FastCNF

orig = (sha_mod.CNF, circuit_mod.CNF, sha_mod._ch, sha_mod._maj, circuit_mod.add_tail)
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

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True,
    counter_bits=5, pin_counter=False)
print("build time", time.time() - t0, flush=True)
c = res["cnf"]
n = c.n
clauses = c.clauses
print("vars", n, "clauses", len(clauses), flush=True)

import sweep_sat
python_rows = []
t0 = time.time()
for cl in clauses:
    python_rows.append([(abs(l) - 1, l > 0) for l in cl])
del clauses
print("rows built", time.time() - t0, flush=True)

stats = {}
t0 = time.time()
model = sweep_sat.solve_rows(python_rows, n, method="auto",
                             max_table_bits=20, fallback=None, stats=stats)
print("solve time", time.time() - t0, flush=True)
print("stats", {k: v for k, v in stats.items() if k != "order"}, flush=True)
if model is None:
    print("UNSAT")
else:
    d_val = 0
    for lit in res["d_lits"]:
        d_val = (d_val << 1) | ((model >> (abs(lit) - 1)) & 1)
    expected = int(meta["d"], 16) if isinstance(meta["d"], str) else meta["d"]
    print("d_ok", d_val == expected)
