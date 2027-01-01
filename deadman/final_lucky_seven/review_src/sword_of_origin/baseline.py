import sys, time, threading
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 60.0
INTERVAL = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0

state = {}
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    if len(sys.argv) > 4 and sys.argv[4] == "sound":
        self.decision_guess = False
    if len(sys.argv) > 4 and sys.argv[4] == "prefix":
        self.prefer_prefix = True
    if len(sys.argv) > 4 and sys.argv[4] == "scc":
        self.use_binary_scc = True
    state["solver"] = self
streaming.StreamingSword.__init__ = _init

M = int(sys.argv[5]) if len(sys.argv) > 5 else 1
meta, public, truth = corpus.make(
    seed=0, m=M, mask_bits=0, grind=False, low_s=True,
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
last_idx = -1
while th.is_alive() and time.time() - t0 < TIMEOUT:
    time.sleep(INTERVAL)
    s = state.get("solver")
    if s is None:
        print("t=%.1f building pass1" % (time.time() - t0), flush=True)
        continue
    print("t=%.1f idx=%d/%d active=%d bnd=%d steps=%d maxb=%d maxnew=%d cleanups=%d dec=%d asg=%d" % (
        time.time() - t0, s.clause_index, s.total_clauses, len(s.clauses),
        len(s.boundary), s.residual_steps, s.max_boundary, s.max_step_new,
        s.cleanup_events, getattr(s, "decisions", 0), len(s.assignments)), flush=True)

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
print("sat", model is not None, "time", time.time() - t0)
print("idx", solver.clause_index, "of", solver.total_clauses,
      "active", len(solver.clauses),
      "bnd", len(solver.boundary), "steps", solver.residual_steps,
      "maxb", solver.max_boundary, "maxnew", solver.max_step_new,
      "relax", solver.relaxed_steps, "cleanups", solver.cleanup_events,
      "maxactive", solver.max_active_clauses)
if model is not None:
    from rfc6979lab.circuit import as_int
    print("d_ok", d == as_int(meta["d"]))
print("decisions", getattr(solver, "decisions", None),
      "unsat", getattr(solver, "unsat", None),
      "assignments", len(getattr(solver, "assignments", {})),
      "tail_start", getattr(solver, "tail_start", None),
      "guess", getattr(solver, "guess_decisions", None),
      "forced", getattr(solver, "forced_decisions", None),
      "common", getattr(solver, "common_decisions", None))
