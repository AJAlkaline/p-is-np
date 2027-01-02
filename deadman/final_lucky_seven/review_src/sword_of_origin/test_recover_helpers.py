import sys
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import corpus
from rfc6979lab.recover_d import _parse_Q, _pubkey_ok, _row_ok, _norm_rows
from rfc6979lab.circuit import as_int
meta, public, truth = corpus.make(seed=0, m=2, mask_bits=0, grind=False, low_s=True, core="rfc6979", rounds=1)
rows = _norm_rows([(p["r"],p["s"],p["z"]) for p in public])
d = as_int(meta["d"])
Qinfo = _parse_Q(meta["pubkey"])
print("pubkey_ok(true)=", _pubkey_ok(d, Qinfo))
print("row_ok(true)=", [_row_ok(r,d) for r in rows])
print("pubkey_ok(wrong)=", _pubkey_ok((d+1)%(1<<256), Qinfo))
