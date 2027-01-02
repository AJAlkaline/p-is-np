import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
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

t0 = time.time()
res = circuit_mod.build_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS,
    pin_d=False, pin_full=False, m=len(public), tail=True, counter_bits=5, pin_counter=False)
c = res["cnf"]
d_lits = list(res["d_lits"])
nvars = c.n
clauses = [tuple(cl) for cl in c.clauses]
del c, res
total = len(clauses)
print("rounds=%d vars=%d clauses=%d build=%.1fs" % (ROUNDS, nvars, total, time.time()-t0), flush=True)

def side_model(segment, label=""):
    last = array("i", [-1]) * (nvars + 1)
    vars_in = set()
    for i, cl in enumerate(segment):
        for lit in cl:
            v = abs(lit)
            last[v] = i
            vars_in.add(v)
    s = S.StreamingSword(nvars, last, len(segment), prefix_vars=set(), full_clauses=None)
    for cl in segment:
        s.add_clause(cl)
        if s.unsat:
            return None, vars_in, "unsat dec=%d" % s.decisions
    try:
        model = s.finish()
    except Exception as e:
        return None, vars_in, "exc %r" % (e,)
    if model is None:
        return None, vars_in, "nomodel"
    return model, vars_in, "sat dec=%d" % s.decisions

def try_compose(cuts):
    bounds = [0] + list(cuts) + [total]
    segs = [clauses[bounds[i]:bounds[i+1]] for i in range(len(bounds)-1)]
    # for each segment collect sat candidates in both orientations
    cands = []
    for si, seg in enumerate(segs):
        opts = []
        m, vs, note = side_model(seg, "seg%d-fwd" % si)
        if m is not None:
            opts.append((m, vs, "fwd:" + note))
        m, vs, note = side_model(list(reversed(seg)), "seg%d-bwd" % si)
        if m is not None:
            opts.append((m, vs, "bwd:" + note))
        cands.append(opts)
    results = []
    # cartesian product (small number of segments)
    import itertools
    for combo in itertools.product(*cands):
        if not combo:
            continue
        merged = {}
        conflict = 0
        for m, vs, note in combo:
            for v in vs:
                if v in merged:
                    if merged[v] != m.get(v, False):
                        conflict += 1
                else:
                    merged[v] = m.get(v, False)
        bad = 0
        for cl in clauses:
            if not any(merged.get(abs(l), False) == (l > 0) for l in cl):
                bad += 1
                if bad > 5:
                    break
        results.append((conflict, bad, [n for _, _, n in combo]))
    return results

# try single cuts at several fractions
fractions = [0.002, 0.01, 0.05, 0.2, 0.5, 0.8, 0.9, 0.99, 0.998]
for frac in fractions:
    cut = int(total * frac)
    if cut < 1 or cut >= total:
        continue
    t1 = time.time()
    results = try_compose([cut])
    if not results:
        print("cut=%d (%.1f%%): no sat orientation (%.1fs)" % (cut, 100*frac, time.time()-t1), flush=True)
    else:
        for conflict, bad, notes in results:
            print("cut=%d conflict=%d bad=%d %s (%.1fs)" % (
                cut, conflict, bad, notes, time.time()-t1), flush=True)
    if time.time() - t0 > 110:
        print("time budget reached", flush=True)
        break
