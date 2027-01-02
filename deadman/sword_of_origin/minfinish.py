import sys, time, threading, heapq
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 120.0

state = {}
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    self.held = set()
    state["solver"] = self
streaming.StreamingSword.__init__ = _init

# only gate-eliminate during streaming; defer everything else
def flush(self):
    while self.ready_vars and not self.unsat:
        best = None; best_key = None; blocked_now = []; held_now = []
        for var in self.ready_vars:
            if var not in self.boundary or var in self.assignments:
                continue
            g = self.gate_def.get(var)
            if g is None:
                if self.gate_users.get(var):
                    blocked_now.append(var)
                else:
                    held_now.append(var)
                continue
            p = len(self.occ_pos.get(var, ()))
            n = len(self.occ_neg.get(var, ()))
            key = (p * n, p + n, var)
            if best_key is None or key < best_key:
                best_key = key; best = var
        if best is None:
            for var in blocked_now:
                self.ready_vars.discard(var); self.blocked_vars.add(var)
            for var in held_now:
                self.ready_vars.discard(var); self.held.add(var)
            self.ready_vars = {v for v in self.ready_vars
                               if v in self.boundary and v not in self.assignments}
            return
        self.ready_vars.discard(best)
        self.tracking_step = True
        self.step_added = 0
        self._eliminate(best)
        self._post_step()
streaming.StreamingSword._flush_ready = flush

_orig_finish = streaming.StreamingSword.finish
def _deg(self, v):
    p = len(self.occ_pos.get(v, ()))
    n = len(self.occ_neg.get(v, ()))
    return (p * n, p + n, v)
def finish_min(self):
    t0 = time.time()
    print("FINISH start boundary=%d held=%d active=%d" % (
        len(self.boundary), len(self.held), len(self.clauses)), flush=True)
    self.ready_vars.clear()
    heap = []
    for v in self.boundary:
        if v not in self.assignments:
            heap.append(_deg(self, v))
    heapq.heapify(heap)
    steps = 0
    while heap and not self.unsat:
        key = heapq.heappop(heap)
        v = key[2]
        if v not in self.boundary or v in self.assignments:
            continue
        cur = _deg(self, v)
        if cur != key:
            heapq.heappush(heap, cur)
            continue
        affected = set()
        for cid in set(self.occ_pos.get(v, ())) | set(self.occ_neg.get(v, ())):
            cl = self.clauses.get(cid)
            if cl is not None:
                for lit in cl:
                    u = abs(lit)
                    if u != v:
                        affected.add(u)
        self.boundary.discard(v)
        self.tracking_step = False
        self._eliminate(v)
        steps += 1
        for u in affected:
            if u in self.boundary and u not in self.assignments:
                heapq.heappush(heap, _deg(self, u))
        if steps % 2000 == 0:
            print("  finish step=%d bnd=%d heap=%d active=%d t=%.1f" % (
                steps, len(self.boundary), len(heap), len(self.clauses), time.time() - t0), flush=True)
    print("FINISH end steps=%d boundary=%d active=%d t=%.1f unsat=%s" % (
        steps, len(self.boundary), len(self.clauses), time.time() - t0, self.unsat), flush=True)
    return _orig_finish(self)
streaming.StreamingSword.finish = finish_min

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
    time.sleep(10.0)
    s = state.get("solver")
    if s is None:
        print("t=%.1f pass1..." % (time.time()-t0), flush=True); continue
    print("t=%.1f idx=%d/%d active=%d bnd=%d held=%d steps=%d maxnew=%d cleanups=%d" % (
        time.time()-t0, s.clause_index, s.total_clauses, len(s.clauses),
        len(s.boundary), len(getattr(s, "held", ())), s.residual_steps,
        s.max_step_new, s.cleanup_events), flush=True)
if th.is_alive():
    print("TIMEOUT", TIMEOUT)
    for tid, fr in sys._current_frames().items():
        print("--- thread", tid)
        f = fr
        while f is not None:
            print("  %s:%d %s" % (
                f.f_code.co_filename.split("\\")[-1], f.f_lineno, f.f_code.co_name))
            f = f.f_back
    sys.exit(0)
print("DONE err=", out.get("err"))
res = out.get("res")
if res:
    d, model, inst, solver = res
    print("sat", model is not None, "time", time.time()-t0)
    if model is not None:
        from rfc6979lab.circuit import as_int
        print("d_ok", d == as_int(meta["d"]))
