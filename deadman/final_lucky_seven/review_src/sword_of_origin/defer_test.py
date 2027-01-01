import sys, time, threading
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
CAP = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
TIMEOUT = float(sys.argv[3]) if len(sys.argv) > 3 else 40.0

state = {}
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    self.deferred = set()
    state["solver"] = self
streaming.StreamingSword.__init__ = _init

def flush(self):
    while self.ready_vars and not self.unsat:
        best = None; best_key = None; blocked_now = []; big_now = []
        for var in self.ready_vars:
            if var not in self.boundary or var in self.assignments:
                continue
            if var not in self.gate_def and self.gate_users.get(var):
                blocked_now.append(var)
                continue
            p = len(self.occ_pos.get(var, ()))
            n = len(self.occ_neg.get(var, ()))
            if p * n > CAP and var not in self.gate_def:
                big_now.append(var)
                continue
            key = (p * n, p + n, var)
            if best_key is None or key < best_key:
                best_key = key; best = var
        if best is None:
            for var in blocked_now:
                self.ready_vars.discard(var); self.blocked_vars.add(var)
            for var in big_now:
                self.ready_vars.discard(var); self.deferred.add(var)
            self.ready_vars = {v for v in self.ready_vars
                               if v in self.boundary and v not in self.assignments}
            return
        self.ready_vars.discard(best)
        self.tracking_step = True
        self.step_added = 0
        self._eliminate(best)
        self._post_step()
streaming.StreamingSword._flush_ready = flush

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)

t0 = time.time()
out = {}
def target():
    try:
        out["res"] = streaming.stream_solve_signed(
            meta, public, truth, core="rfc6979", rounds=ROUNDS)
    except BaseException as e:
        out["err"] = repr(e)
th = threading.Thread(target=target, daemon=True)
th.start()
while th.is_alive() and time.time() - t0 < TIMEOUT:
    time.sleep(5.0)
    s = state.get("solver")
    if s is None:
        print("pass1...", flush=True); continue
    print("t=%.1f idx=%d/%d active=%d bnd=%d deferred=%d steps=%d maxb=%d maxnew=%d cleanups=%d maxactive=%d" % (
        time.time()-t0, s.clause_index, s.total_clauses, len(s.clauses),
        len(s.boundary), len(s.deferred), s.residual_steps, s.max_boundary,
        s.max_step_new, s.cleanup_events, s.max_active_clauses), flush=True)
if th.is_alive():
    print("TIMEOUT", flush=True); sys.exit(0)
print("DONE err=", out.get("err"), "sat=", out.get("res", (None,None))[1] is not None)
s = state.get("solver")
if s:
    print("final idx=%d active=%d bnd=%d deferred=%d" % (s.clause_index, len(s.clauses), len(s.boundary), len(s.deferred)))
