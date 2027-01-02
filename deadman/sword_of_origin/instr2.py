import sys, time, threading
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 25.0

state = {}
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    state["solver"] = self
streaming.StreamingSword.__init__ = _init

_orig_elim = streaming.StreamingSword._eliminate
_elim_count = [0]
def _elim(self, var):
    before = len(self.clauses)
    pos = len(self.occ_pos.get(var, ()))
    neg = len(self.occ_neg.get(var, ()))
    gate = self.gate_def.get(var)
    kind = gate[0] if gate is not None else "none"
    src = var in self.prefix_vars
    users = len(self.gate_users.get(var, ()))
    idx = self.clause_index
    t0 = time.time()
    _orig_elim(self, var)
    after = len(self.clauses)
    _elim_count[0] += 1
    delta = after - before
    if delta > 3000 or pos * neg > 20000 or _elim_count[0] < 15:
        print("ELIM #%d idx=%d var=%d kind=%s src=%s pos=%d neg=%d users=%d delta=%d active=%d bnd=%d t=%.3f" % (
            _elim_count[0], idx, var, kind, src, pos, neg, users, delta, after,
            len(self.boundary), time.time() - t0), flush=True)
streaming.StreamingSword._eliminate = _elim

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)

t0 = time.time()
out = {}
def target():
    out["res"] = streaming.stream_solve_signed(
        meta, public, truth, core="rfc6979", rounds=ROUNDS)
th = threading.Thread(target=target, daemon=True)
th.start()
while th.is_alive() and time.time() - t0 < TIMEOUT:
    time.sleep(5.0)
    s = state.get("solver")
    if s is None:
        continue
    print("t=%.1f idx=%d active=%d bnd=%d steps=%d maxb=%d maxnew=%d relax=%d cleanups=%d maxactive=%d gate_defs=%d" % (
        time.time() - t0, s.clause_index, len(s.clauses),
        len(s.boundary), s.residual_steps, s.max_boundary, s.max_step_new,
        s.relaxed_steps, s.cleanup_events, s.max_active_clauses,
        len(s.gate_def)), flush=True)
if th.is_alive():
    print("TIMEOUT", TIMEOUT)
    sys.exit(0)
print("DONE sat", out["res"][1] is not None, "time", time.time() - t0)
