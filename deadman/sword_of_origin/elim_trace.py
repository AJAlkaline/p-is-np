import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
MAXELIM = int(sys.argv[2]) if len(sys.argv) > 2 else 80

count = [0]
_orig_elim = streaming.StreamingSword._eliminate
def _elim(self, var):
    before = len(self.clauses)
    pos = len(self.occ_pos.get(var, ()))
    neg = len(self.occ_neg.get(var, ()))
    gate = self.gate_def.get(var)
    kind = gate[0] if gate is not None else "none"
    users = len(self.gate_users.get(var, ()))
    idx = self.clause_index
    t0 = time.time()
    _orig_elim(self, var)
    after = len(self.clauses)
    count[0] += 1
    print("E#%d idx=%d var=%d kind=%s pos=%d neg=%d users=%d delta=%d active=%d bnd=%d ready=%d t=%.3f" % (
        count[0], idx, var, kind, pos, neg, users, after - before, after,
        len(self.boundary), len(self.ready_vars), time.time() - t0), flush=True)
    if count[0] >= MAXELIM:
        raise SystemExit(0)
streaming.StreamingSword._eliminate = _elim

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)
d, model, inst, solver = streaming.stream_solve_signed(
    meta, public, truth, core="rfc6979", rounds=ROUNDS)
print("done", model is not None)
