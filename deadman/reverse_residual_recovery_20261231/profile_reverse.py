"""Short cProfile of reverse Sword on the public-folded arithmetic CNF."""
import sys
sys.dont_write_bytecode = True

import cProfile
import io
from pathlib import Path
import pstats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab"), str(HERE)):
    sys.path.insert(0, str(path))

from folded_round0_sword import build_instance
from reverse_sword import ReverseSwordOfOrigin
from rfc6979lab.crypto import N
from rfc6979lab.sha256_cnf import nonce_bytes_py

k = int.from_bytes(nonce_bytes_py(0, bytes(32), core="rfc6979", rounds=0), "big") % N
instance = build_instance(k)
solver = ReverseSwordOfOrigin(
    instance["nvars"], instance["clauses"], gates=instance["gates"],
    preprocess="index", global_xor=False, residual_anf=False, elimination_rup=True,
    branch_clause_limit=5000,
    time_limit=8.0, local_check_budget=20000,
)
profiler = cProfile.Profile()
result = profiler.runcall(solver.solve)
stream = io.StringIO()
pstats.Stats(profiler, stream=stream).sort_stats("cumulative").print_stats(40)
text = (
    f"status={result.status} steps={result.steps} shared={solver.shared}\n"
    + stream.getvalue()
)
(HERE / "reverse_profile.txt").write_text(text, encoding="utf-8")
print(text, flush=True)
