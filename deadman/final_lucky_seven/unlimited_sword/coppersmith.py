"""Local Coppersmith resolver for Boolean polynomial congruences.

Given a residual gate polynomial ``g(y) = 0 (mod 2^r)`` in a handful of
0/1 variables, build the shift family

    G_{i,alpha}(y) = 2^{r(t-i)} * y^alpha * g(y)^i      (= 0 mod 2^{rt})

reduced modulo the Boolean ideal ``y_j^2 - y_j``, optionally re-centre
``y_j = z_j + 1/2`` so that ``|z_j| = 1/2``, scale columns by ``X^{|beta|}``,
LLL-reduce, and apply Howgrave-Graham: every reduced vector shorter than
``N / sqrt(omega)`` is a polynomial that vanishes *over Q* at the root.

Root extraction is by linearisation: the monomial vector of the root lies
in the kernel of the matrix of short vectors.  When that kernel is not
one-dimensional we fall back to exhaustive enumeration (honestly labelled
in ``ShiftResult.method``), so the solver stays correct even where the
lattice bound is not met.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from math import log2
from typing import Dict, List, Optional, Tuple

from .lattice import echelon_basis, lll_reduce, norm2
from .poly import ONE, Monomial, Poly, monomials_up_to


@dataclass
class ShiftResult:
    solutions: Optional[List[Dict[int, int]]]  # None -> undetermined
    method: str
    omega: int = 0
    num_rows: int = 0
    num_short: int = 0
    log2_det: float = 0.0
    log2_hg_bound: float = 0.0
    gemini_bound_ok: Optional[bool] = None
    variables: List[int] = field(default_factory=list)

    @property
    def unique(self) -> bool:
        return self.solutions is not None and len(self.solutions) == 1

    @property
    def infeasible(self) -> bool:
        return self.solutions is not None and len(self.solutions) == 0


# --------------------------------------------------------------------------
# shift family
# --------------------------------------------------------------------------
def shift_family(g: Poly, r: int, t: int, s: int = 0) -> Tuple[List[Tuple[int, Monomial, Poly]], int]:
    """Return ([(i, alpha, G_{i,alpha})...], N=2^{rt}).

    Rows with i = 0 are the exact modulus rows ``N * y^alpha``; rows with
    i >= 1 are reduced into the centred residue range (-N/2, N/2].
    """
    N = 1 << (r * t)
    vs = sorted(g.variables())
    powers = [Poly.const(1)]
    for _ in range(t):
        powers.append((powers[-1] * g).mod(N, centered=True))
    rows: List[Tuple[int, Monomial, Poly]] = []
    for i in range(t + 1):
        max_alpha = t + s - i
        if max_alpha < 0:
            continue
        scale = 1 << (r * (t - i))
        for alpha in monomials_up_to(vs, max_alpha):
            p = Poly({alpha: 1}) * powers[i] * scale
            if i > 0:
                p = p.mod(N, centered=True)
            if p:
                rows.append((i, alpha, p))
    # Make sure every monomial of the basis has its modulus row, and make the
    # monomial set downward-closed under subsets so that re-centring
    # y = z + 1/2 (which expands y^a into all z^S, S subset of a) stays in the
    # same column space and the lattice is full rank.
    present = {alpha for i, alpha, _ in rows if i == 0}
    monos = set()
    for _, _, p in rows:
        for m in p.terms:
            ms = sorted(m)
            for mask in range(1 << len(ms)):
                monos.add(frozenset(ms[j] for j in range(len(ms)) if (mask >> j) & 1))
    for m in sorted(monos, key=lambda m: (len(m), sorted(m))):
        if m not in present:
            rows.append((0, m, Poly({m: N})))
    return rows, N


def centered_coeffs(p: Poly) -> Dict[Monomial, Fraction]:
    """Rewrite p(y) with y_j = z_j + 1/2 (z_j in {-1/2, +1/2})."""
    out: Dict[Monomial, Fraction] = {}
    for m, c in p.terms.items():
        ms = sorted(m)
        k = len(ms)
        for mask in range(1 << k):
            S = frozenset(ms[i] for i in range(k) if (mask >> i) & 1)
            out[S] = out.get(S, Fraction(0)) + Fraction(c, 1 << (k - len(S)))
    return {m: c for m, c in out.items() if c != 0}


def build_lattice(rows, centered: bool):
    """Return (monomial list, integer matrix, scale K)."""
    monos = set()
    for _, _, p in rows:
        monos |= set(p.terms)
    monos_l = sorted(monos, key=lambda m: (len(m), sorted(m)))
    D = max((len(m) for m in monos_l), default=0)
    col = {m: j for j, m in enumerate(monos_l)}
    if centered:
        # entry = coeff * X^{|beta|} with X = 1/2, times K = 2^{2D} -> integer
        K = 1 << (2 * D)
        mat = []
        for _, _, p in rows:
            cc = centered_coeffs(p)
            row = [0] * len(monos_l)
            for m, c in cc.items():
                val = c * K / (1 << len(m))
                assert val.denominator == 1
                row[col[m]] = int(val)
            mat.append(row)
    else:
        K = 1
        mat = []
        for _, _, p in rows:
            row = [0] * len(monos_l)
            for m, c in p.terms.items():
                row[col[m]] = c
            mat.append(row)
    return monos_l, mat, K


def _mono_sign(m: Monomial, y: Dict[int, int], centered: bool) -> int:
    v = 1
    for j in m:
        if centered:
            v *= 2 * y[j] - 1
        else:
            v *= y[j]
    return v


def vanishes_at(h: List[int], monos: List[Monomial], y: Dict[int, int], centered: bool) -> bool:
    return sum(c * _mono_sign(m, y, centered) for c, m in zip(h, monos)) == 0


def rational_kernel(rows: List[List[int]], ncols: int) -> List[List[Fraction]]:
    """Basis of {w : H w = 0} over Q."""
    M = [[Fraction(x) for x in r] for r in rows]
    pivcols: List[int] = []
    rnk = 0
    for c in range(ncols):
        piv = None
        for i in range(rnk, len(M)):
            if M[i][c] != 0:
                piv = i
                break
        if piv is None:
            continue
        M[rnk], M[piv] = M[piv], M[rnk]
        pv = M[rnk][c]
        M[rnk] = [x / pv for x in M[rnk]]
        for i in range(len(M)):
            if i != rnk and M[i][c] != 0:
                f = M[i][c]
                M[i] = [a - f * b for a, b in zip(M[i], M[rnk])]
        pivcols.append(c)
        rnk += 1
    free = [c for c in range(ncols) if c not in pivcols]
    kernel = []
    for f in free:
        w = [Fraction(0)] * ncols
        w[f] = Fraction(1)
        for i, pc in enumerate(pivcols):
            w[pc] = -M[i][f]
        kernel.append(w)
    return kernel


def gemini_heuristic_bound(rows, r: int, t: int, d: int, omega: int) -> bool:
    """The closed-form condition quoted in the design note:
    sum_{(i,alpha)} (r*i + d*i + |alpha|) > r*t*omega.
    Reported for comparison only; the solver uses the exact HG check."""
    lhs = sum(r * i + d * i + len(alpha) for i, alpha, _ in rows)
    return lhs > r * t * omega


# --------------------------------------------------------------------------
# main entry point
# --------------------------------------------------------------------------
def resolve(
    g: Poly,
    r: int,
    t: int = 2,
    s: int = 0,
    *,
    centered: bool = True,
    use_lattice: bool = True,
    enum_max_vars: int = 16,
    verify: bool = True,
) -> ShiftResult:
    """Find all y in {0,1}^u with g(y) = 0 (mod 2^r).

    Tries the Coppersmith lattice first (if ``use_lattice``); on failure to
    pin down a unique root via the kernel of short vectors, falls back to
    enumeration when ``u <= enum_max_vars`` and otherwise returns
    ``solutions=None``.
    """
    vs = sorted(g.variables())
    u = len(vs)
    modulus = 1 << r
    if u == 0:
        ok = g.constant() % modulus == 0
        return ShiftResult([{}] if ok else [], "constant", variables=vs)

    res = ShiftResult(None, "none", variables=vs)
    if use_lattice:
        rows, N = shift_family(g, r, t, s)
        monos, mat, K = build_lattice(rows, centered)
        omega = len(monos)
        basis = echelon_basis(mat)
        res.omega = omega
        res.num_rows = len(rows)
        res.gemini_bound_ok = gemini_heuristic_bound(rows, r, t, g.degree(), omega)
        if len(basis) == omega:
            res.log2_det = sum(log2(abs(basis[i][i])) for i in range(omega))
            # Howgrave-Graham: ||h|| < K*N/sqrt(omega)
            res.log2_hg_bound = omega * (log2(K) + log2(N) - 0.5 * log2(omega))
            red = lll_reduce(basis)
            KN2 = (K * N) ** 2
            short = [h for h in red if norm2(h) * omega < KN2]
            res.num_short = len(short)
            if short:
                ker = rational_kernel(short, omega)
                if len(ker) == 1:
                    w = ker[0]
                    c0 = w[monos.index(ONE)]
                    if c0 != 0:
                        w = [x / c0 for x in w]
                        y: Dict[int, int] = {}
                        ok = True
                        for j in vs:
                            val = w[monos.index(frozenset([j]))]
                            if centered:
                                if val == 1:
                                    y[j] = 1
                                elif val == -1:
                                    y[j] = 0
                                else:
                                    ok = False
                                    break
                            else:
                                if val in (0, 1):
                                    y[j] = int(val)
                                else:
                                    ok = False
                                    break
                        if ok:
                            # consistency of higher monomials + the congruence
                            for m, val in zip(monos, w):
                                if val != _mono_sign(m, y, centered):
                                    ok = False
                                    break
                        if ok and (not verify or g.evaluate(y) % modulus == 0):
                            res.solutions = [y]
                            res.method = "lattice-kernel"
                            return res
    # fallback: exhaustive enumeration over the Boolean cube
    if u <= enum_max_vars:
        sols = []
        for mask in range(1 << u):
            y = {v: (mask >> i) & 1 for i, v in enumerate(vs)}
            if g.evaluate(y) % modulus == 0:
                sols.append(y)
        res.solutions = sols
        res.method = "enumerate"
    return res
