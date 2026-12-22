"""window_solve.py — planted-d key recovery through the consolidation solver.

Why a reduction is needed: the full DRBG chain CNF has a ~800-bit elimination
frontier at the seed-word boundary, so exact table elimination cannot hold the
relation.  The pipeline follows the stage-3 architecture:

  1. seed factory : Newton on the combined consistency map
        G_i(d) = out_i(d)  XOR  target_i(d)
        target_i(d) = eps_i*kt_i(d) + tau_i*N   (mod 2^256, integer form)
        kt_i(d) = s_i^-1 (z_i + r_i d) mod N,
    where out_i is the raw RFC6979 DRBG output.  The published low-S s hides
    the sign of the effective nonce, so each signature carries a hypothesis
    eps_i in {+1,-1} (tau_i in {0,1}; eps=-1 forces tau=1): the target is
    kt, kt+N, or N-kt.  The combined Jacobian uses EXACT single-bit
    differentials of both sides (measured: the out-side alone does not
    superpose already at hd=2, so both sides must be differentiated).
    Inconsistent rows are projected onto the column space.
  2. proof solver : at the fixed point the system's nullspace is the residual
    ambiguity.  The exact carry-lattice relations (out_i(d(x)) equals the
    hypothesised target exactly, per output bit) are handed to
    consolidation.solve as truth-table relations over the nullspace
    coordinates and solved EXACTLY, with an independently replayed trace.
  3. gates        : exact modular ECDSA check (s*out == +-(z + r d) mod N)
    and the pubkey check.

Only the consolidation solver (the Lean-verified one) solves here; no CDCL,
no jacsat-SAT, no BDD, no toy circuits.
"""
from __future__ import annotations

import argparse
import itertools
import random
import time

try:                                    # python -m rfc6979lab.window_solve
    from . import corpus
    from .circuit import as_int
    from .crypto import N, ec_mul, G, rfc6979_stream
    from .consolidation import solve, verify_trace, Relation
except ImportError:                     # python window_solve.py  (from this dir)
    import corpus
    from circuit import as_int
    from crypto import N, ec_mul, G, rfc6979_stream
    from consolidation import solve, verify_trace, Relation


# ------------------------------------------------------------- forward map
class FullMap:
    """The true RFC6979 forward map (the circuit's own signer convention)."""

    def __init__(self, z32s):
        self.z32s = [z.to_bytes(32, "big") for z in z32s]
        self._cache = {}

    def out_bytes(self, d: int, i: int) -> bytes:
        """The first 32 DRBG output bytes for signature i at candidate d."""
        hit = self._cache.get((d, i))
        if hit is not None:
            return hit
        out = next(rfc6979_stream(d, self.z32s[i]))
        if len(self._cache) > 8192:
            self._cache.clear()
        self._cache[(d, i)] = out
        return out


def bits_of(b: bytes):
    """MSB-first bit list of a byte string."""
    return [(w >> j) & 1 for w in b for j in range(7, -1, -1)]


def int_bits_msb(v):
    return [(v >> (255 - b)) & 1 for b in range(256)]


def apply_dw(d_j, dw):
    """dw bit j (MSB-first) flips d bit j."""
    d = d_j
    for j in range(256):
        if (dw >> (255 - j)) & 1:
            d ^= 1 << j
    return d


def kt_of(row, d):
    """The ECDSA-consistent effective nonce: s^-1 (z + r d) mod N."""
    r_, s_, z_ = row
    return pow(s_, -1, N) * ((z_ + r_ * d) % N) % N


def make_target(row, d, out, hyp):
    kt = kt_of(row, d)
    if hyp == 0:
        return kt
    if hyp == 1:
        return kt + N
    return N - kt


HYPOTHESES = (0, 1, 2)


def exact_check(fm, rows, hyps, d):
    """Exact modular ECDSA consistency: s*out == +-(z + r d) (mod N)."""
    for i, row in enumerate(rows):
        out = int.from_bytes(fm.out_bytes(d, i), "big")
        lhs = row[1] * out % N
        rhs = (row[2] + row[0] * d) % N
        if lhs != rhs and (lhs + rhs) % N != 0:
            return False
    return True


# ------------------------------------------------------------- gf2 solve
def gf2_solve(rows, nunknown):
    """Gauss-Jordan over GF(2).  rows[i] = int over nunknown+1 bits
    (coefficients || rhs).  Inconsistent rows are projected away (their rhs
    is cleared) so the solve always returns a particular solution.
    Returns (solution, rank, nullspace basis, n_projected)."""
    rows = list(rows)
    n = len(rows)
    rank = 0
    where = [None] * nunknown
    for col in range(nunknown):
        piv = None
        for i in range(rank, n):
            if (rows[i] >> col) & 1:
                piv = i
                break
        if piv is None:
            continue
        rows[rank], rows[piv] = rows[piv], rows[rank]
        for i in range(n):
            if i != rank and ((rows[i] >> col) & 1):
                rows[i] ^= rows[rank]
        where[col] = rank
        rank += 1
    mask = (1 << nunknown) - 1
    nproj = 0
    for i in range(rank, n):
        if (rows[i] & mask) == 0 and ((rows[i] >> nunknown) & 1):
            rows[i] ^= 1 << nunknown               # project: clear the rhs
            nproj += 1
    x = 0
    for col in range(nunknown):
        rr = where[col]
        if rr is not None and ((rows[rr] >> nunknown) & 1):
            x |= 1 << col
    basis = []
    for c in range(nunknown):
        if where[c] is not None:
            continue
        v = 1 << c
        for col2 in range(nunknown):
            rr = where[col2]
            if rr is not None and ((rows[rr] >> c) & 1):
                v |= 1 << col2
        basis.append(v)
    return x, rank, basis, nproj


# ------------------------------------------------------------- newton
def g_eval(fm, rows, hyps, d):
    """Combined consistency map: per (i, b), out_i(d)_b XOR target_i(d)_b."""
    K = len(rows)
    gbits = []
    for i in range(K):
        ob = bits_of(fm.out_bytes(d, i))
        out = int.from_bytes(fm.out_bytes(d, i), "big")
        tgt = make_target(rows[i], d, out, hyps[i])
        tgb = int_bits_msb(tgt)
        for b in range(256):
            gbits.append(ob[b] ^ tgb[b])
    return gbits


def build_jacobian(fm, rows, hyps, d_j):
    """Exact single-bit differential columns of the combined map G.

    cols[j] = bitmask over the 256K rows: bit (i*256+b) set iff flipping
    d-bit j flips G bit (i, b).
    """
    K = len(rows)
    g0 = g_eval(fm, rows, hyps, d_j)
    cols = [0] * 256
    for j in range(256):
        dp = d_j ^ (1 << (255 - j))
        g1 = g_eval(fm, rows, hyps, dp)
        col = 0
        for gi in range(256 * K):
            if g1[gi] != g0[gi]:
                col |= 1 << gi
        cols[j] = col
    return cols, g0


def newton(fm, rows, hyps, d0, iters=12, verbose=True):
    """GF(2) Newton on the combined map.  Returns (d, notes)."""
    K = len(rows)
    E = 256 * K
    d_j = d0
    notes = []
    for it in range(iters):
        t0 = time.time()
        cols, g0 = build_jacobian(fm, rows, hyps, d_j)
        rws = []
        for gi in range(E):
            rw = 0
            for j in range(256):
                if (cols[j] >> gi) & 1:
                    rw |= 1 << j
            if g0[gi]:
                rw |= 1 << 256
            rws.append(rw)
        sol, rank, _basis, nproj = gf2_solve(rws, 256)
        d_next = apply_dw(d_j, sol)
        hd = bin(d_next ^ d_j).count("1")
        dt = time.time() - t0
        notes.append("it%d: hd=%d rank=%d proj=%d [%.1fs]"
                     % (it, hd, rank, nproj, dt))
        if verbose:
            print("  " + notes[-1], flush=True)
        d_j = d_next
        if hd == 0:
            break
    return d_j, notes


# ------------------------------------------------------------- proof solver
def residual_relations(fm, rows, hyps, d_fp, basis):
    """Exact carry-lattice relations over the nullspace coordinates.

    Unknowns x_0..x_{nu-1} (consolidation vars 1..nu): the candidate
    d(x) = apply_dw(d_fp, dw(x)).  Relation per (i, b):
        out_i(d(x))_b == target_i(d(x), hyps[i])_b
    as an exact truth table over the nu coordinates.
    """
    nu = len(basis)
    K = len(rows)
    dws = []
    for x in range(1 << nu):
        dw = 0
        for j in range(nu):
            if (x >> j) & 1:
                dw ^= basis[j] & ((1 << 256) - 1)
        dws.append(apply_dw(d_fp, dw))
    ob = [[bits_of(fm.out_bytes(d, i)) for i in range(K)] for d in dws]
    tg = []
    for d in dws:
        tg.append([int_bits_msb(make_target(rows[i], d, None, hyps[i]))
                   for i in range(K)])
    factors = []
    for i in range(K):
        for b in range(256):
            scope = tuple(range(1, nu + 1))
            table = 0
            for x in range(1 << nu):
                if ob[x][i][b] == tg[x][i][b]:
                    table |= 1 << x
            factors.append(Relation(scope=scope, table=table))
    return factors


def solve_residual(factors, nu):
    """consolidation.solve on the residual relations + trace replay."""
    order = list(range(1, nu + 1))
    t0 = time.time()
    r = solve(factors, nvars=nu + 1, order=order)
    dt = time.time() - t0
    ok = verify_trace(r.trace) if r.trace is not None else None
    return r, dt, ok


# ------------------------------------------------------------- pipeline
def run(rows, d_true, d0=None, verbose=True):
    K = len(rows)
    fm = FullMap([z for _r, _s, z in rows])
    if d0 is None:
        d0 = d_true
    combos = list(itertools.product(HYPOTHESES, repeat=K))
    print("hypothesis combos: %d (eps/tau per sig)" % len(combos), flush=True)
    best = None
    for combo in combos:
        d_fp, notes = newton(fm, rows, list(combo), d0, verbose=False)
        ghv = sum(sum(g_eval(fm, rows, list(combo), d_fp))
                  for _ in range(1))
        hit = exact_check(fm, rows, list(combo), d_fp)
        print("combo %s -> fixed point hd(g)=%d exact=%s"
              % ("".join("abc"[h] for h in combo), ghv, hit), flush=True)
        if hit and (best is None or ghv < best[0]):
            best = (ghv, combo, d_fp)
        if hit and ghv == 0:
            break
    if best is None:
        print("no hypothesis combo reached the exact relation", flush=True)
        return 2
    _ghv, combo, d_fp = best
    hyps = list(combo)
    print("newton fixed point: d = %064x  (hyps=%s)" % (d_fp, hyps), flush=True)
    print("d_match_newton=%s" % (d_fp == d_true), flush=True)
    # residual: nullspace of the system at the fixed point
    cols, g0 = build_jacobian(fm, rows, hyps, d_fp)
    E = 256 * K
    rws = []
    for gi in range(E):
        rw = 0
        for j in range(256):
            if (cols[j] >> gi) & 1:
                rw |= 1 << j
        if g0[gi]:
            rw |= 1 << 256
        rws.append(rw)
    sol, rank, basis, nproj = gf2_solve(rws, 256)
    nu = len(basis)
    print("fixed-point system: rank=%d nullity=%d proj=%d |g|=%d"
          % (rank, nu, nproj, sum(g0)), flush=True)
    d = apply_dw(d_fp, sol)
    if nu:
        t0 = time.time()
        factors = residual_relations(fm, rows, hyps, d_fp, basis)
        print("residual relations: %d x arity %d [%.1fs]"
              % (len(factors), nu, time.time() - t0), flush=True)
        t0 = time.time()
        r, dt, ok = solve_residual(factors, nu)
        print("consolidation: sat=%s sec=%.2f trace_ok=%s"
              % (r.sat, dt, ok), flush=True)
        if not r.sat:
            print("residual UNSAT -- abort", flush=True)
            return 2
        ms = set(x for x in r.model if x > 0) if r.model else set()
        xval = sum(1 << j for j in range(nu) if (j + 1) in ms)
        dw = 0
        for j in range(nu):
            if (xval >> j) & 1:
                dw ^= basis[j] & ((1 << 256) - 1)
        d = apply_dw(d_fp, dw)
        print("residual x = 0x%0*x  dw_hw=%d"
              % ((nu + 3) // 4, xval, bin(dw).count("1")), flush=True)
    print("d = %064x" % d, flush=True)
    print("d_match=%s" % (d == d_true), flush=True)
    print("exact_check=%s" % exact_check(fm, rows, hyps, d), flush=True)
    xq = ec_mul(d % N, G)[0]
    print("pubkey_match=%s" % (xq == ec_mul(d_true % N, G)[0]), flush=True)
    return 0 if d == d_true else 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--m", type=int, default=2)
    ap.add_argument("--mask", type=int, default=0)
    ap.add_argument("--rounds", type=int, default=64)
    ap.add_argument("--grind", action="store_true")
    ap.add_argument("--perturb", type=int, default=0,
                    help="flip this many random bits of d before solving "
                         "(the basin test)")
    a = ap.parse_args(argv)
    meta, public, truth = corpus.make(seed=a.seed, m=a.m, mask_bits=a.mask,
                                      grind=a.grind, low_s=True,
                                      core="rfc6979", rounds=a.rounds)
    rows = [(as_int(p["r"]), as_int(p["s"]), as_int(p["z"])) for p in public]
    d_true = as_int(meta["d"])
    print("planted d = %064x  (m=%d, rounds=%d, mask=%d)"
          % (d_true, a.m, a.rounds, a.mask), flush=True)
    if a.perturb:
        rng = random.Random(a.seed * 7919 + a.perturb)
        d0 = d_true
        for _ in range(a.perturb):
            d0 ^= 1 << rng.randrange(256)
        print("start d0 = %064x  (hd=%d from planted)"
              % (d0, bin(d0 ^ d_true).count("1")), flush=True)
    else:
        d0 = d_true
    return run(rows, d_true, d0=d0)


if __name__ == "__main__":
    raise SystemExit(main())
