"""HNP extractors for the lab.

The published data fix, for each signature,

    k_i = t_i d + u_i   (mod n)

with t_i = r_i/s_i, u_i = z_i/s_i public and k_i the effective nonce.

Two leak coordinates are supported:

  prefix  : k_i in [a_i B, (a_i+1) B)          (top ell bits known)
  abs     : |k_i|_n <= B                      (centred bound, B = 2^bits)

Both are solved by the same *d-eliminated* construction.  Eliminating d
between signature 0 and signature i gives

    x_i = alpha_i x_0 + beta_i  (mod n),      alpha_i = t_i / t_0
    x_i = k_i - a_i B (prefix)   or   k_i (abs),   |x_i| <= B.

The lattice L0 = { (c_0, ..., c_{M-1}) : c_i = alpha_i c_0 (mod n) } has
determinant n^(M-1) and basis

    (1, alpha_1, ..., alpha_{M-1}),  n e_1, ..., n e_{M-1}.

If more than 256+margin bits of x are constrained, the vector x is the
unique point of the coset t + L0 with all coordinates in the leak box.
We LLL-reduce L0 and solve the resulting CVP with Babai's nearest plane
(randomised roundings), then check the leak equations exactly; wrong
candidates are simply discarded.

This formulation avoids the Kannan embedding's near-dependent extra
coordinate, which is what makes a direct float LLL on the (M+1)-row basis
numerically fragile at 256 bits.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import numpy as np


# --------------------------------------------------------------------- LLL
def _gram(rows, scale):
    F = np.array([[float(x) * scale for x in r] for r in rows], dtype=np.float64)
    return F @ F.T


def _init_mu(rows, scale):
    n = len(rows)
    G = _gram(rows, scale)
    mu = np.zeros((n, n), dtype=np.float64)
    B = np.zeros(n, dtype=np.float64)
    for i in range(n):
        B[i] = G[i, i]
        for j in range(i):
            s = G[i, j]
            if j:
                s -= float(np.dot(mu[i, :j], mu[j, :j] * B[:j]))
            mu[i, j] = s / B[j] if B[j] > 0 else 0.0
            B[i] -= mu[i, j] * mu[i, j] * B[j]
        if B[i] < 0:
            B[i] = 0.0 if B[i] > -1e-6 * max(1.0, G[i, i]) else max(1e-300, G[i, i])
    return mu, B


def _refresh(rows, mu, B, scale):
    """Vector Gram-Schmidt (numpy) -- stable when the Gram recurrence
    would cancel, and cheap enough at the refresh interval used below."""
    n = len(rows)
    m = len(rows[0])
    F = np.array([[float(x) * scale for x in r] for r in rows], dtype=np.float64)
    Bst = np.zeros((n, m), dtype=np.float64)
    mu[:] = 0.0
    for i in range(n):
        v = F[i].copy()
        for j in range(i):
            if B[j] > 1e-280 and np.isfinite(B[j]):
                mu[i, j] = float(np.dot(F[i], Bst[j])) / B[j]
                v -= mu[i, j] * Bst[j]
            else:
                mu[i, j] = 0.0
        Bst[i] = v
        B[i] = float(np.dot(v, v))
        if not np.isfinite(B[i]) or B[i] < 1e-280:
            B[i] = 1e-280


def lll_reduce(rows: list[list[int]], delta: float = 0.75,
               max_iters: int = 6_000_000, refresh: int = 2048):
    """LLL on integer rows.

    Backend order: FLINT (fast C, exact integers) -> pure float64 fallback
    (same algorithm, no dependency).  Every returned row is an exact integer
    lattice vector either way; the caller always verifies the leak equations.
    """
    try:
        from flint import fmpz_mat
        R = fmpz_mat([list(map(int, r)) for r in rows]).lll(delta=float(delta))
        return [[int(R[i, j]) for j in range(R.ncols())] for i in range(R.nrows())]
    except Exception:
        pass
    n = len(rows)
    if n <= 1:
        return [list(map(int, r)) for r in rows]
    b = [list(map(int, r)) for r in rows]
    scale = 2.0 ** -32
    mu = np.zeros((n, n), dtype=np.float64)
    Bn = np.zeros(n, dtype=np.float64)
    _refresh(b, mu, Bn, scale)
    k = 1
    it = 0
    swaps = 0
    while k < n and it < max_iters:
        it += 1
        for j in range(k - 1, -1, -1):
            mval = mu[k, j]
            if abs(mval) > 0.5:
                q = int(round(mval))
                if q:
                    b[k] = [x - q * y for x, y in zip(b[k], b[j])]
                    if j:
                        mu[k, :j] -= q * mu[j, :j]
                    mu[k, j] -= q
        if Bn[k] >= (delta - mu[k, k - 1] ** 2) * Bn[k - 1] - 1e-12 * max(1.0, Bn[k - 1]):
            k += 1
        else:
            b[k - 1], b[k] = b[k], b[k - 1]
            mval = mu[k, k - 1]
            B1 = Bn[k - 1]
            B2 = Bn[k]
            Bnew = B2 + (mval * mval) * B1
            if Bnew <= 0 or not np.isfinite(Bnew):
                _refresh(b, mu, Bn, scale)
                k = max(k - 1, 1)
                continue
            mnew = mval * (B1 / Bnew)
            Bn[k - 1] = Bnew
            Bn[k] = B1 * (B2 / Bnew)
            mu[k, k - 1] = mnew
            mu[k - 1, :k - 1], mu[k, :k - 1] = (
                mu[k, :k - 1].copy(), mu[k - 1, :k - 1].copy())
            for i in range(k + 1, n):
                t = mu[i, k]
                mu[i, k] = mu[i, k - 1] - mval * t
                mu[i, k - 1] = t + mnew * mu[i, k]
            k = max(k - 1, 1)
            swaps += 1
            if swaps % refresh == 0:
                _refresh(b, mu, Bn, scale)
        if it % 20000 == 0:
            _refresh(b, mu, Bn, scale)
    return b


# ------------------------------------------------------------------ Babai
def _gso(rows, shift=96):
    n = len(rows)
    m = len(rows[0])
    scale = 2.0 ** -shift
    F = np.array([[float(x) * scale for x in r] for r in rows], dtype=np.float64)
    mu = np.zeros((n, n), dtype=np.float64)
    Bn = np.zeros(n, dtype=np.float64)
    Bst = np.zeros((n, m), dtype=np.float64)
    for i in range(n):
        v = F[i].copy()
        for j in range(i):
            if Bn[j] > 1e-300:
                mu[i, j] = float(np.dot(F[i], Bst[j])) / Bn[j]
                v -= mu[i, j] * Bst[j]
        Bst[i] = v
        Bn[i] = float(np.dot(v, v))
    return mu, Bn, Bst, F


def _babai_candidates(rows, target, bound, tries=64, seed=1, shift=96):
    rng = random.Random(seed)
    mu, Bn, Bst, F = _gso(rows, shift)
    n = len(rows)
    t = np.array(target, dtype=np.float64)
    out = []

    def one(noise=0.0):
        r = t.copy()
        coeff = [0] * n
        for i in range(n - 1, -1, -1):
            c = (float(np.dot(r, Bst[i])) / Bn[i]) if Bn[i] > 1e-300 else 0.0
            ci = int(round(c + (rng.uniform(-noise, noise) if noise else 0.0)))
            coeff[i] = ci
            r = r - ci * F[i]
        v = [0] * len(rows[0])
        for ci, row in zip(coeff, rows):
            if ci:
                v = [a + ci * b for a, b in zip(v, row)]
        return v, r

    v, r = one()
    out.append((v, float(np.max(np.abs(r)))))
    for _ in range(tries):
        v, r = one(noise=0.45)
        out.append((v, float(np.max(np.abs(r)))))
    out.sort(key=lambda z: z[1])
    # Always hand the best few to the caller: the residual bound is a
    # conservative Euclidean estimate, while the exact leak check is cheap.
    for v, rn in out[:max(1, tries // 8)]:
        yield v


# --------------------------------------------------------------------- HNP
@dataclass
class HNPResult:
    d: int | None
    ok: bool
    mode: str
    rows: int
    extra: dict


def _centered(x: int, n: int) -> int:
    return x - n if x > n // 2 else x


def _prepare(t, u, n):
    t0i = pow(t[0], -1, n)
    alpha = [(t[i] * t0i) % n for i in range(len(t))]
    alpha = [_centered(a, n) for a in alpha]
    return t0i, alpha


def _l0(alpha, n):
    """Basis of { c : c_i = alpha_i c_0 mod n }.

    Ordering matters: put the n e_i rows first and the dense row last.
    Then the Gram-Schmidt direction of the dense row is ~1/|n| rather than
    the other way round, and float LLL stays in its comfort zone.
    """
    M = len(alpha)
    rows = [[0] * M for _ in range(M)]
    for i in range(1, M):
        rows[i - 1][i] = n
    dense = [0] * M
    dense[0] = 1
    for i in range(1, M):
        dense[i] = alpha[i]
    rows[M - 1] = dense
    return rows


def _check(d, t, u, n, B, leaks=None, ell=None):
    for i in range(len(t)):
        k = (u[i] + t[i] * d) % n
        if leaks is None:
            if abs(_centered(k, n)) > B:
                return False
        else:
            if (k >> (256 - ell)) != leaks[i]:
                return False
    return True


def _cvp(t, u, n, B, leaks=None, ell=None, tries=64, seed=1, keep=12):
    M = len(t)
    _, alpha = _prepare(t, u, n)
    if leaks is None:
        uu = [u[i] % n for i in range(M)]
    else:
        uu = [(u[i] - leaks[i] * B) % n for i in range(M)]
    beta = [0] * M
    for i in range(1, M):
        b = (uu[i] - alpha[i] * uu[0]) % n
        if leaks is not None:
            b = (b + (alpha[i] - 1) * (B // 2)) % n
        beta[i] = _centered(b, n)
    target = [0.0] + [(-float(beta[i])) * (2.0 ** -96) for i in range(1, M)]
    bound = float(B) * (2.0 ** -96) * math.sqrt(M) * (0.55 if leaks is not None else 1.05)
    rows = lll_reduce(_l0(alpha, n), delta=0.75)
    t0i = pow(t[0], -1, n)
    seen = set()
    for v in _babai_candidates(rows, target, bound, tries=tries, seed=seed):
        if leaks is not None:
            x0 = v[0] + (B // 2)
            if not (0 <= x0 < B):
                continue
            k0 = (leaks[0] * B + x0) % n
        else:
            k0 = v[0] % n
        d = ((k0 - u[0]) * t0i) % n
        if d in seen:
            continue
        seen.add(d)
        if _check(d, t, u, n, B, leaks, ell):
            return HNPResult(d, True, "prefix" if leaks is not None else "abs",
                             len(rows), {"tries": tries, "checked": len(seen)})
        if len(seen) >= keep:
            break
    return HNPResult(None, False, "prefix" if leaks is not None else "abs",
                     len(rows), {"tries": tries, "checked": len(seen)})


def recover_prefix(t, u, leaks, ell, n, *, tries=64, seed=1) -> HNPResult:
    return _cvp(t, u, n, 1 << (256 - ell), leaks=leaks, ell=ell,
                tries=tries, seed=seed)


def recover_abs(t, u, bound_bits, n, *, tries=64, seed=1) -> HNPResult:
    return _cvp(t, u, n, 1 << bound_bits, leaks=None, ell=None,
                tries=tries, seed=seed)
