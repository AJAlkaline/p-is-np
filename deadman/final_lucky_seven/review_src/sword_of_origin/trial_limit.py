import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
import streaming
from rfc6979lab import corpus

limit = int(sys.argv[1])
timeout = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    self.decision_limit = limit
    if len(sys.argv) > 3:
        self.decision_guess = (sys.argv[3] == "guess")
streaming.StreamingSword.__init__ = _init

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=0)
t0 = time.time()
d, model, inst, solver = streaming.stream_solve_signed(meta, public, truth, core="rfc6979", rounds=0)
print("limit=%d time=%.1f sat=%s unsat=%s decisions=%d assignments=%d active=%d bnd=%d idx=%d" % (
    limit, time.time()-t0, model is not None, solver.unsat, solver.decisions,
    len(solver.assignments), len(solver.clauses), len(solver.boundary), solver.clause_index))
if model is not None:
    from rfc6979lab.circuit import as_int
    print("d_ok", d == as_int(meta["d"]))
