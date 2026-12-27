"""recover_d.py -- the unique-key function R(r,s,z,...,Q) -> d.

Definition (the verifier residual, built by the P=NP sweep solver):

  Build the FULL verifier relation with every public input pinned:
    * RFC6979 / Bitcoin-Core nonce derivation (HMAC-DRBG circuit; low-R grind
      counter bits free; low-S sign selector free),
    * ECDSA affine tail  s_i * k_i == z_i + r_i * d  (mod n),
  with r_i, s_i, z_i pinned as constants and d the ONLY free input.
  Eliminating every internal variable (nonce bytes, counter, sign, quotient,
  carries) leaves a relation R(d) on the 256 key bits.  Because the tail is an
  affine bijection between k and d and the nonce circuit pins k to d, R(d) is
  a single Boolean function of d; with several rows sharing d it is
  overdetermined.  The final pubkey gate d*G == Q is an injection, so at most
  one d survives; the true signer's d is the unique one.

The elimination is performed by `sweep_sat.solve_rows` -- the skeleton_key
entry point for the width-minimizing residual-consolidation ("solve as you
build / limit the width") solver used in the P = NP proof work.  This module
only builds the circuit, pins the inputs, calls the solver and checks the
gates.
"""
from __future__ import annotations

import os
import sys
import time

try:                                    # python -m rfc6979lab.recover_d
    from .circuit import build_signed, as_int, _solver_dir
    from .crypto import N, G, P, ec_mul, decompress
except ImportError:                     # script: python recover_d.py
    from circuit import build_signed, as_int, _solver_dir
    from crypto import N, G, P, ec_mul, decompress

_ROOT = _solver_dir()
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import jacsat          # noqa: E402
import sweep_sat       # noqa: E402


def _norm_rows(rows):
    out = []
    for row in rows:
        if isinstance(row, dict):
            r, s, z = as_int(row["r"]), as_int(row["s"]), as_int(row["z"])
        else:
            r, s, z = (as_int(x) for x in row)
        out.append((r, s, z))
    if not out:
        raise ValueError("need at least one (r,s,z) row")
    return out


def _parse_Q(Q):
    """Return (Qx, Qy_or_None, parity_or_None)."""
    if isinstance(Q, (tuple, list)) and len(Q) == 2:
        return as_int(Q[0]), as_int(Q[1]), None
    if isinstance(Q, (bytes, bytearray)):
        b = bytes(Q)
        if len(b) == 33 and b[0] in (2, 3):
            x, y = decompress(b)
            return x, y, b[0] & 1
        if len(b) == 65 and b[0] == 4:
            return int.from_bytes(b[1:33], "big"), int.from_bytes(b[33:], "big"), None
        if len(b) == 32:
            return int.from_bytes(b, "big"), None, None
    if isinstance(Q, str):
        h = Q.lower().replace("0x", "").strip()
        if len(h) == 66 and h[:2] in ("02", "03"):
            return _parse_Q(bytes.fromhex(h))
        if len(h) == 130 and h[:2] == "04":
            return _parse_Q(bytes.fromhex(h))
        if len(h) == 64:
            return int(h, 16), None, None
        raise ValueError("unrecognised Q hex")
    if isinstance(Q, int):
        return Q, None, None
    raise ValueError("Q must be (x,y), compressed hex/bytes, or x int")


def _pubkey_ok(d, Qinfo):
    Qx, Qy, parity = Qinfo
    R = ec_mul(d % N, G)
    if Qy is not None:
        return R == (Qx, Qy)
    if R[0] != Qx:
        return False
    return parity is None or (R[1] & 1) == parity


def _row_ok(row, d):
    r, s, z = row
    if s % N == 0:
        return False
    k = pow(s, -1, N) * ((z + r * d) % N) % N
    if k == 0:
        return False
    R = ec_mul(k, G)
    return (R[0] % N) == (r % N)


def recover_d(rows, Q, *, rounds=64, core="libsecp", counter_bits=5,
              pin_counter=False, method="auto", max_table_bits=20,
              minfill_limit=2500, fallback="jacsat", stats=None,
              verbose=False):
    """Return the unique secp256k1 secret d for the given signature rows and
    public key Q (multiple rows allowed; they share d)."""
    rows = _norm_rows(rows)
    Qinfo = _parse_Q(Q)
    if stats is None:
        stats = {}
    t0 = time.perf_counter()
    meta = {"mask_bits": 0, "mask_mode": "truncate", "core": core,
            "rounds": rounds}
    public = [{"r": hex(r), "s": hex(s), "z": hex(z)} for r, s, z in rows]
    truth = [{} for _ in rows]
    inst = build_signed(meta, public, truth, core=core, rounds=rounds,
                        pin_d=False, pin_full=False, m=len(rows), tail=True,
                        counter_bits=counter_bits, pin_counter=pin_counter)
    c = inst["cnf"]
    d_lits = inst["d_lits"]
    stats["vars"] = c.n
    stats["clauses"] = len(c.clauses)
    if verbose:
        print("recover_d build: %d vars, %d clauses, %d row(s) "
              "[%.1fs]" % (c.n, len(c.clauses), len(rows),
                           time.perf_counter() - t0), flush=True)

    def rows_iter():
        for cl in c.clauses:
            yield [(abs(l) - 1, l > 0) for l in cl]

    solver_stats = {}
    model = sweep_sat.solve_rows(
        rows_iter(), c.n, method=method, max_table_bits=max_table_bits,
        minfill_limit=minfill_limit, fallback=fallback, stats=solver_stats)
    stats.update({("solver_" + k): v for k, v in solver_stats.items()})
    stats["time"] = time.perf_counter() - t0
    if model is None:
        raise ValueError("recover_d: verifier relation is UNSAT")

    d = 0
    for lit_id in d_lits:
        d = (d << 1) | ((model >> (abs(lit_id) - 1)) & 1)

    if not _pubkey_ok(d, Qinfo):
        raise ValueError(
            "recover_d: solver returned a d not matching Q "
            "(d=%064x) -- add rows or check Q" % d)
    for row in rows:
        if not _row_ok(row, d):
            raise ValueError("recover_d: recovered d fails a signature row")
    return d


def _main(argv=None):
    import argparse
    from . import corpus
    ap = argparse.ArgumentParser(description="unique d from (r,s,z) rows and Q")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--m", type=int, default=1)
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--core", default="rfc6979")
    ap.add_argument("--grind", action="store_true")
    a = ap.parse_args(argv)
    meta, public, truth = corpus.make(
        seed=a.seed, m=a.m, mask_bits=0, grind=a.grind, low_s=True,
        core=a.core, rounds=a.rounds)
    rows = [(as_int(p["r"]), as_int(p["s"]), as_int(p["z"]))
            for p in public]
    Q = (as_int(meta["Qx"]), as_int(meta["Qy"]))
    d_true = as_int(meta["d"])
    print("planted d = %064x" % d_true, flush=True)
    st = {}
    d = recover_d(rows, Q, rounds=a.rounds, core=a.core, stats=st,
                  verbose=True)
    print("recovered d = %064x" % d, flush=True)
    print("d_match=%s stats=%s" % (d == d_true, st), flush=True)
    return 0 if d == d_true else 2


if __name__ == "__main__":
    raise SystemExit(_main())
