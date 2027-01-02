import sys, time
from array import array
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
import lucky_seven as ls

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
SEG_LEN = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
SOUND = len(sys.argv) > 3 and sys.argv[3] == "sound"
BUDGET = float(sys.argv[4]) if len(sys.argv) > 4 else 240.0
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
first = array("i", [-1]) * (nvars + 1)
last = array("i", [-1]) * (nvars + 1)
for i, cl in enumerate(clauses):
    for lit in cl:
        v = abs(lit)
        if first[v] == -1:
            first[v] = i
        last[v] = i
print("rounds=%d vars=%d clauses=%d seg_len=%d build=%.1fs" % (
    ROUNDS, nvars, total, SEG_LEN, time.time()-t0), flush=True)

def process_segment(a, b):
    # internal vars: all occurrences within [a,b)
    internal = set()
    seg_vars = set()
    for i in range(a, b):
        for lit in clauses[i]:
            seg_vars.add(abs(lit))
    for v in seg_vars:
        if first[v] >= a and last[v] < b:
            internal.add(v)
    interface = seg_vars - internal
    # try forward then backward
    for orient in ("fwd", "bwd"):
        lu = array("i", [-1]) * (nvars + 1)
        for v in internal:
            if orient == "fwd":
                lu[v] = last[v] - a
            else:
                lu[v] = (b - 1) - first[v]
        if orient == "fwd":
            seq = clauses[a:b]
        else:
            seq = list(reversed(clauses[a:b]))
        s = S.StreamingSword(nvars, lu, b - a, prefix_vars=set(), full_clauses=None)
        unsat = False
        for cl in seq:
            s.add_clause(cl)
            if s.unsat:
                unsat = True
                break
        if not unsat:
            return orient, s, interface
    return None, None, interface

segments = []
a = 0
while a < total:
    b = min(total, a + SEG_LEN)
    orient, s, interface = process_segment(a, b)
    if s is None:
        print("segment [%d,%d) failed both orientations at %.1fs" % (a, b, time.time()-t0), flush=True)
        stored = (a, b, orient, None, None, None, interface)
    else:
        stored = (a, b, orient, list(s.clauses.values()),
                  dict(s.assignments), list(s.history), interface)
    segments.append(stored)
    del s
    if time.time() - t0 > BUDGET:
        print("time budget hit at segment a=%d" % a)
        break
    a = b

failed = [seg for seg in segments if seg[3] is None]
print("segments=%d failed=%d total_time=%.1fs" % (len(segments), len(failed), time.time()-t0), flush=True)
if failed:
    print("first failed:", [(f[0], f[1]) for f in failed[:10]], flush=True)

# combine residuals
combined = []
for a, b, orient, residual, assign, hist, interface in segments:
    if residual is None:
        continue
    combined.extend(residual)
print("combined residual clauses=%d (%.1fs)" % (len(combined), time.time()-t0), flush=True)

if not combined:
    print("combined empty")
else:
    lc = array("i", [-1]) * (nvars + 1)
    for i, cl in enumerate(combined):
        for lit in cl:
            lc[abs(lit)] = i
    FORCED = {}
    PATH = []

    def decide(self, var):
        c0, f0 = self._probe_value(var, False)
        c1, f1 = self._probe_value(var, True)
        if var in FORCED:
            chosen = FORCED[var]
            forced = f1 if chosen else f0
            if chosen and c1:
                self.unsat = True; return True
            if (not chosen) and c0:
                self.unsat = True; return True
        else:
            if c0 and c1:
                self.unsat = True; return True
            if c0:
                chosen, forced = True, f1
            elif c1:
                chosen, forced = False, f0
            elif SOUND:
                return False
            elif len(f1) > len(f0):
                chosen, forced = True, f1
                PATH.append((var, True))
            else:
                chosen, forced = False, f0
                PATH.append((var, False))
        self.decisions += 1
        self._assign_variable(var, chosen)
        if self.unsat:
            return True
        for u, val in sorted(forced.items()):
            if u == var or u in self.assignments:
                continue
            if u in self.boundary:
                self._assign_variable(u, val)
                if self.unsat:
                    return True
        return True
    S.StreamingSword._decide_variable = decide

    model = None
    attempts = 0
    while attempts < (1 if SOUND else 200) and time.time() - t0 < BUDGET:
        attempts += 1
        FORCED.clear()
        for v, val in PATH:
            FORCED[v] = val
        sc = S.StreamingSword(nvars, lc, len(combined), prefix_vars=set(), full_clauses=None)
        for cl in combined:
            sc.add_clause(cl)
            if sc.unsat:
                break
        if attempts <= 5 or attempts % 10 == 0:
            print("combined attempt %d: unsat=%s dec=%d path=%d t=%.1f" % (
                attempts, sc.unsat, sc.decisions, len(PATH), time.time()-t0), flush=True)
        if not sc.unsat:
            try:
                model = sc.finish()
            except Exception as e:
                model = None
            if model is not None:
                print("COMBINED SAT attempt %d t=%.1f" % (attempts, time.time()-t0), flush=True)
                break
        while PATH:
            v, val = PATH[-1]
            if val is False:
                PATH[-1] = (v, True)
                break
            else:
                PATH.pop()
        else:
            print("combined exhausted at attempt", attempts)
            break
    if model is None:
        print("combined no model (attempts=%d)" % attempts, flush=True)
        sys.exit(0)
    model = dict(model)
    bad = 0
    for a, b, orient, residual, assign, hist, interface in segments:
        if residual is None:
            continue
        for v, val in assign.items():
            model[v] = val
        for var, incident in reversed(hist):
            chosen = None
            for value in (False, True):
                model[var] = value
                if ls.verify(incident, model):
                    chosen = value
                    break
            if chosen is None:
                bad += 1
                break
            model[var] = chosen
    for cl in clauses:
        if not any(model.get(abs(l), False) == (l > 0) for l in cl):
            bad += 1
            if bad > 10:
                break
    print("verify bad:", bad, "of", total, "t=%.1f" % (time.time()-t0), flush=True)
    d = 0
    for lit in d_lits:
        d = (d << 1) | int(bool(model.get(abs(lit), False)))
    expected = int(meta["d"], 16) if isinstance(meta["d"], str) else int(meta["d"])
    print("d_ok", d == expected, flush=True)
