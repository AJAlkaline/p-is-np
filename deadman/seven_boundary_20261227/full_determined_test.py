"""Full determined RFC6979+ECDSA test: d is the ONLY free input, everything else
pinned (r,s,z from real signatures, Q implied by d through the ECDSA tail; m=2
signatures make it overdetermined). Verify:
  - the circuit with d free + all else pinned is SAT and recovers d=DTRUE,
  - flipping d bits / wrong d is UNSAT (the residual rejects wrong keys),
  - report solve time and whether it's tractable at small rounds.

This is the owner's target: 'the polynomial verifier makes the NP problem
polynomial' -- i.e. the determined circuit's residual over d is small/cheap.
"""
import sys

sys.dont_write_bytecode = True
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lab"))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skeleton_key"))

import time  # noqa: E402
from rfc6979lab import circuit, crypto  # noqa: E402
from rfc6979lab.sha256_cnf import rfc6979_rounds_py  # noqa: E402
import sweep_sat  # noqa: E402

DTRUE = 0x1234567890abcdef112233445566778899aabbccddeeff0011223344556677
MSGS = [0x1111, 0x2222]
N = crypto.N


def make_sigs(d, rounds, variant="libsecp"):
    """Sign each message; return meta, public, truth using the SAME round
    truncation the CNF builder uses, so pins are self-consistent."""
    zeb = [(m).to_bytes(32, "big") for m in MSGS]
    public, truth = [], []
    for m, zb in zip(MSGS, zeb):
        # Use crypto.sign for r,s,z,k* (full 64-round); but our circuit truncates
        # rounds, so to be self-consistent we must derive nonce with same rounds.
        kfull = rfc6979_rounds_py(d, zb, rounds)  # truncated-round nonce bytes
        k = int.from_bytes(kfull, "big") % N
        if k == 0:
            raise SystemExit("k=0, pick other msg")
        z = int.from_bytes(zb, "big") % N
        Q = crypto.ec_mul(k, crypto.G)
        r = Q[0] % N
        s = (crypto.inv(k, N) * (z + r * d)) % N
        lows = s <= N // 2
        k_eff = k if lows else (N - k)
        public.append({"z": z, "r": r, "s": s})
        truth.append({"k_drbg": k, "k_raw": k, "k_eff": k_eff, "c": 0})
    meta = {"d": d}
    return meta, public, truth


def solve_full(rounds=1, m=2, probe_d=None, pin_full=True):
    meta, public, truth = make_sigs(DTRUE, rounds)
    if probe_d is not None:
        meta = {"d": probe_d}
    res = circuit.build_signed(meta, public[:m], truth[:m], core="rfc6979",
                               rounds=rounds, pin_d=False, pin_full=pin_full,
                               m=m, tail=True)
    c = res["cnf"]
    n = c.n + 1
    rows = [[(abs(l), l > 0) for l in cl] for cl in c.clauses]
    t = time.time()
    model = sweep_sat.solve_rows(rows, n)
    dt = time.time() - t
    if model is None:
        return None, dt, c.n
    d = 0
    for v in res["d_lits"]:
        d = (d << 1) | ((model >> (v - 1)) & 1)
    return d, dt, c.n


if __name__ == "__main__":
    print("=" * 70)
    print("FULL determined RFC6979+ECDSA, d the only free input, m=2 sigs")
    for rounds in (1, 2):
        d, dt, nv = solve_full(rounds=rounds, m=2, pin_full=True)
        ok = (d == DTRUE)
        print(f"R={rounds} m=2: vars={nv} SAT={d is not None} "
              f"recovered d==DTRUE: {ok}  ({dt:.1f}s)  d={None if d is None else hex(d)}")
    print("Now a wrong message-pin sanity (probe_d != DTRUE should be UNSAT):")
    # probe: build with meta d = wrong, but public/truth from DTRUE -> inconsistent
    d, dt, nv = solve_full(rounds=1, m=2, probe_d=DTRUE ^ 1)
    print(f"  probe wrong d: SAT={d is not None} (expect True only if that wrong d also works; "
          f"here public fixed to DTRUE so expect False)")
