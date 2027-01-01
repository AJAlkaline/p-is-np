import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
import streaming
from rfc6979lab import corpus

trail = []
_orig_decide = streaming.StreamingSword._decide_variable
def decide(self, var):
    before = self.decisions
    p = len(self.occ_pos.get(var, ()))
    n = len(self.occ_neg.get(var, ()))
    c0, f0 = self._probe_value(var, False)
    c1, f1 = self._probe_value(var, True)
    trail.append((var, p, n, c0, len(f0), c1, len(f1), self.clause_index, self.unsat))
    _orig_decide(self, var)
streaming.StreamingSword._decide_variable = decide

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS)
t0 = time.time()
d, model, inst, solver = streaming.stream_solve_signed(meta, public, truth, core="rfc6979", rounds=ROUNDS)
print("time %.1f sat %s unsat %s decisions %d assignments %d" % (
    time.time()-t0, model is not None, solver.unsat, solver.decisions, len(solver.assignments)))
print("active", len(solver.clauses), "boundary", len(solver.boundary), "idx", solver.clause_index)
print("trail len", len(trail))
for i, t in enumerate(trail[-25:]):
    print(i + len(trail) - 25, t)
# count how many had both-branch-contradiction vs guess
both_contra = sum(1 for t in trail if t[3] and t[5])
guesses = sum(1 for t in trail if not t[3] and not t[5])
print("both_contra", both_contra, "guesses", guesses)
