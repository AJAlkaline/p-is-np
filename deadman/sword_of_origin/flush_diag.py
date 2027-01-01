import sys
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")

import streaming
from rfc6979lab import corpus

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 1  # how many flushes to inspect

state = {}
_orig_init = streaming.StreamingSword.__init__
def _init(self, *a, **k):
    _orig_init(self, *a, **k)
    state["solver"] = self
streaming.StreamingSword.__init__ = _init

_orig_flush = streaming.StreamingSword._flush_ready
_n = [0]
def _flush(self):
    _n[0] += 1
    if _n[0] <= LIMIT + 1:
        pv = [v for v in self.boundary if v in self.prefix_vars]
        gv = [v for v in self.boundary if v in self.gate_def]
        other = [v for v in self.boundary if v not in self.prefix_vars and v not in self.gate_def]
        from collections import Counter
        widths = Counter(len(c) for c in self.clauses.values())
        print("FLUSH#%d idx=%d active=%d bnd=%d (prefix=%d gate=%d other=%d) ready=%d" % (
            _n[0], self.clause_index, len(self.clauses), len(self.boundary),
            len(pv), len(gv), len(other), len(self.ready_vars)))
        print("  clause widths:", dict(sorted(widths.items())))
        # top ready by pos*neg
        rows = []
        for v in self.ready_vars:
            p = len(self.occ_pos.get(v, ()))
            n = len(self.occ_neg.get(v, ()))
            g = self.gate_def.get(v)
            rows.append((p * n, p, n, v, g[0] if g else "none", v in self.prefix_vars))
        rows.sort()
        for r in rows[:20]:
            print("   cand pos*neg=%d pos=%d neg=%d var=%d kind=%s prefix=%s" % r)
    if _n[0] > LIMIT:
        raise SystemExit(0)
    _orig_flush(self)
streaming.StreamingSword._flush_ready = _flush

meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)
d, model, inst, solver = streaming.stream_solve_signed(
    meta, public, truth, core="rfc6979", rounds=ROUNDS)
print("done", model is not None)
