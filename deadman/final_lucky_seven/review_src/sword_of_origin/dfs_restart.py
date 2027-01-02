import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 0
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)

FORCED = {}
PATH = []      # list of (var, val) guesses on current path
LOG = []

def decide(self, var):
    c0, f0 = self._probe_value(var, False)
    c1, f1 = self._probe_value(var, True)
    if var in FORCED:
        chosen = FORCED[var]
        forced = f1 if chosen else f0
        if chosen and c1:
            self.unsat = True; return
        if (not chosen) and c0:
            self.unsat = True; return
    else:
        if c0 and c1:
            self.unsat = True; return
        if c0:
            chosen, forced = True, f1
        elif c1:
            chosen, forced = False, f0
        elif len(f1) > len(f0):
            chosen, forced = True, f1
            PATH.append((var, True))
        else:
            chosen, forced = False, f0
            PATH.append((var, False))
    self.decisions += 1
    self._assign_variable(var, chosen)
    if self.unsat:
        return
    for u, val in sorted(forced.items()):
        if u == var or u in self.assignments:
            continue
        if u in self.boundary:
            self._assign_variable(u, val)
            if self.unsat:
                return

streaming.StreamingSword._decide_variable = decide

def run():
    t0 = time.time()
    d, model, inst, solver = streaming.stream_solve_signed(
        meta, public, truth, core="rfc6979", rounds=ROUNDS)
    return d, model, solver, time.time() - t0

attempts = 0
max_attempts = int(sys.argv[1]) if len(sys.argv) > 1 else 30
while attempts < max_attempts:
    attempts += 1
    FORCED.clear()
    # rebuild forced from PATH
    for v, val in PATH:
        FORCED[v] = val
    d, model, solver, dt = run()
    print("attempt %d: sat=%s unsat=%s decisions=%d path=%d time=%.1f" % (
        attempts, model is not None, solver.unsat, solver.decisions, len(PATH), dt), flush=True)
    if model is not None:
        from rfc6979lab.circuit import as_int
        print("SUCCESS d_ok", d == as_int(meta["d"]), "d_other", hex(d) if d else None)
        break
    # backtrack: flip deepest path entry; if already flipped, pop
    while PATH:
        v, val = PATH[-1]
        if val is False:
            PATH[-1] = (v, True)
            break
        else:
            PATH.pop()
    else:
        print("exhausted search")
        break
