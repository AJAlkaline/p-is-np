import sys, time, threading
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\skeleton_key")

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import sword_of_origin as so

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)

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

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True,
    counter_bits=5, pin_counter=False)
c = res["cnf"]
print("build", time.time() - t0, "vars", c.n, "clauses", len(c.clauses), flush=True)

solver = so.SwordOfOrigin(c.n, c.clauses)
state = {"solver": solver, "result": None, "err": None}
def target():
    try:
        state["result"] = solver.solve()
    except BaseException as e:
        state["err"] = repr(e)
th = threading.Thread(target=target, daemon=True)
th.start()
while th.is_alive() and time.time() - t0 < TIMEOUT:
    time.sleep(5.0)
    print("t=%.1f steps=%d introduced=%d residual=%s inactive=%d elim=%d maxnew=%d maxres=%d" % (
        time.time() - t0, getattr(solver, "steps", 0),
        solver.stats.introduced_steps, len(getattr(solver, "residual", ())),
        len(getattr(solver, "inactive", ())), solver.stats.eliminations,
        solver.stats.max_new_clauses, solver.stats.max_residual_clauses), flush=True)
if th.is_alive():
    print("TIMEOUT", TIMEOUT, flush=True)
    sys.exit(0)
print("DONE err=", state["err"], "time", time.time() - t0)
r = state["result"]
if r is not None:
    print("status", r.status)
    if r.model:
        from rfc6979lab.circuit import as_int
        dval = 0
        for lit in res["d_lits"]:
            dval = (dval << 1) | int(bool(r.model.get(abs(lit), False)))
        print("d_ok", dval == as_int(meta["d"]))
