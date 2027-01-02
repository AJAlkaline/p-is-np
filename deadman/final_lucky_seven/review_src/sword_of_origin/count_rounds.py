import sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\sword_of_origin")
import streaming
from rfc6979lab import corpus

rounds = int(sys.argv[1])

class Done(Exception):
    pass

def _init(self, *a, **k):
    self.__class__  # noqa
    streaming.StreamingSword.__dict__  # noqa
    print("rounds=%d vars=%d clauses=%d" % (rounds, a[0], a[2]), flush=True)
    raise Done()
streaming.StreamingSword.__init__ = _init

meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=rounds)
t0 = time.time()
try:
    streaming.stream_solve_signed(meta, public, truth, core="rfc6979", rounds=rounds)
except Done:
    pass
print("count_time=%.2fs" % (time.time() - t0), flush=True)
