import sys, time, threading
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0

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
    kind = gate[0] if gate is not None else ("src" if var in self.prefix_vars else "none")
    users = len(self.gate_users.get(var, ()))
    idx = self.clause_index
    t0 = time.time()
    _orig_elim(self, var)
    after = len(self.clauses)
    _elim_count[0] += 1
    delta = after - before
    if delta > 2000 or pos * neg > 5000 or (after > 20000 and _elim_count[0] < 400):
        print("ELIM #%d idx=%d var=%d kind=%s pos=%d neg=%d gateusers=%d delta=%d active=%d bnd=%d t=%.3f" % (
            _elim_count[0], idx, var, kind, pos, neg, users, delta, after,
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
    print("t=%.1f idx=%d/%d active=%d bnd=%d steps=%d maxb=%d maxnew=%d relax=%d cleanups=%d maxactive=%d" % (
        time.time() - t0, s.clause_index, s.total_clauses, len(s.clauses),
        len(s.boundary), s.residual_steps, s.max_boundary, s.max_step_new,
        s.relaxed_steps, s.cleanup_events, s.max_active_clauses), flush=True)

if th.is_alive():
    print("TIMEOUT after", TIMEOUT)
    for tid, fr in sys._current_frames().items():
        print("--- thread", tid)
        f = fr
        while f is not None:
            print("  %s:%d %s" % (
                f.f_code.co_filename.split("\\")[-1], f.f_lineno, f.f_code.co_name))
            f = f.f_back
    sys.exit(0)

d, model, inst, solver = out["res"]
print("DONE sat", model is not None, "time", time.time() - t0)
