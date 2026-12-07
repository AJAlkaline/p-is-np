#!/usr/bin/env python3
"""
gfn_nullspace.py — "can the GF(2) Jacobian/nullspace machinery recover d
from stacked signatures and the public key?" A controlled experiment.

Two fields, two answers.

  GF(N) — the signature equation s*k - r*d - z = 0 (mod N) is EXACTLY
  linear over the integers mod N (N is prime). The stacked multi-sig
  system is its own Jacobian — no linearization needed. Signatures
  alone: m equations in m+1 unknowns -> a 1-dimensional nullspace = a
  LINE of candidate (d, k_i); d is not determined. Nonce structure adds
  exact linear equations until the nullspace is a point:
      reuse   (k_i = k):      2 unknowns, rank 2 -> unique d, exact
      counter (k_i = k0 + i): 2 unknowns, rank 2 -> unique d, exact
  Short nonces are a BOX constraint, not a GF(N)-linear one — that case
  belongs to lattices (synthlab.atk_hnp), which are the nullspace
  machinery for inequality structure.

  GF(2) — the public-key map d -> bits(x(d*G)) and the bit-level sig
  equation are random-looking boolean maps. Their GF(2) Jacobians are
  locally full-rank / globally fictitious: the nullspace contains no
  information about d, and Newton steps (via jacsat.solve_null itself)
  drift randomly. Same lesson as the SAT scaling plot: the method
  recovers linear structure where it EXISTS. The field is the choice
  that matters.

  python gfn_nullspace.py
"""
import random, sys
sys.path.insert(0, ".")
from synthlab import N, pmul, pubx, gen_corpus, conv_a_k
import jacsat

# ---------------- GF(N) linear algebra (jacsat's rref, field-swapped) ----------------
def gf_solve(rows, ncols, p):
    """rows = [(coeffs, rhs)] over GF(p). Returns (particular, nullspace
    basis), or (None, None) if inconsistent."""
    M = [list(c) + [b % p] for c, b in rows]
    piv = {}
    r = 0
    for c in range(ncols):
        sel = next((i for i in range(r, len(M)) if M[i][c] % p), None)
        if sel is None: continue
        M[r], M[sel] = M[sel], M[r]
        inv = pow(M[r][c] % p, -1, p)
        M[r] = [x * inv % p for x in M[r]]
        for i in range(len(M)):
            if i != r and M[i][c] % p:
                f = M[i][c] % p
                M[i] = [(a - f * b) % p for a, b in zip(M[i], M[r])]
        piv[c] = r
        r += 1
        if r == len(M): break
    for i in range(r, len(M)):
        if M[i][ncols] % p: return None, None
    x0 = [0] * ncols
    for c, i in piv.items(): x0[c] = M[i][ncols] % p
    basis = []
    for f in (c for c in range(ncols) if c not in piv):
        v = [0] * ncols
        v[f] = 1
        for c, i in piv.items(): v[c] = (-M[i][f]) % p
        basis.append(v)
    return x0, basis

def resid_max(rows, x, p):
    return max((sum(a * b for a, b in zip(c, x)) - b_) % p for c, b_ in rows)

# ---------------- GF(N) demo: the honest Jacobian ----------------
def demo_gfn(d):
    print("=== GF(N): the stacked multi-sig system IS its own exact Jacobian ===")
    rows = gen_corpus(d, "none", 8)
    # unknowns (d, k_1..k_8):  -r_i d + s_i k_i = z_i
    eqs = [([-ri % N] + [si if j == w else 0 for j in range(8)], zi)
           for w, (ri, si, zi) in enumerate(rows)]
    x0, nulls = gf_solve(eqs, 9, N)
    print("  8 sigs, unknowns (d, k_1..k_8) = 9: rank %d, nullity %d"
          % (9 - len(nulls), len(nulls)))
    if nulls:
        lam = 12345
        xa = x0
        xb = [(a + lam * b) % N for a, b in zip(x0, nulls[0])]
        print("  residual on the nullspace line: lambda=0 -> %d, lambda=%d -> %d"
              % (resid_max(eqs, xa, N), lam, resid_max(eqs, xb, N)))
        print("  -> every point on the line satisfies every signature;")
        print("     sigs alone cannot determine d (d differs along the line: %s)"
              % (xa[0] != xb[0]))
    rows = gen_corpus(d, "reuse", 8)
    eqs = [([-ri % N, si], zi) for ri, si, zi in rows]       # unknowns (d, k)
    x0, nulls = gf_solve(eqs, 2, N)
    print("  reuse   (k_i = k):     8 sigs vs 2 unknowns: rank %d, nullity %d"
          % (2 - len(nulls), len(nulls)),
          "-> solved d == planted d:", x0[0] == d)
    rows = gen_corpus(d, "counter", 8)
    eqs = [([-ri % N, si], (zi - si * i) % N)                # unknowns (d, k0)
           for i, (ri, si, zi) in enumerate(rows)]
    x0, nulls = gf_solve(eqs, 2, N)
    print("  counter (k_i = k0+i):  8 sigs vs 2 unknowns: rank %d, nullity %d"
          % (2 - len(nulls), len(nulls)),
          "-> solved d == planted d:", x0[0] == d)
    print()

# ---------------- GF(2) demo: the fictitious Jacobian ----------------
def bits_of(x):
    return [(x >> b) & 1 for b in range(256)]

def gf2_jacobian(f, x, n):
    fx = f(x)
    cols = []
    for j in range(n):
        fj = f(x ^ (1 << j))
        col = 0
        for i, (a, b) in enumerate(zip(fj, fx)):
            if a != b: col |= 1 << i
        cols.append(col)
    return cols, fx

def gf2_rank(cols):
    basis = {}
    for c in cols:
        v = c
        while v:
            i = v.bit_length() - 1
            if i in basis: v ^= basis[i]
            else:
                basis[i] = v
                break
    return len(basis)

def f_pub(d):
    return bits_of(pmul(d)[0])

def demo_gf2_pubkey(d):
    print("=== GF(2): the public-key map d -> bits(x(d*G)) ===")
    rng = random.Random(3)
    for label, x in (("true d  ", d), ("random d", rng.getrandbits(256))):
        cols, _ = gf2_jacobian(f_pub, x, 256)
        r = gf2_rank(cols)
        print("  at %s: rank %d/256, nullspace dim %d" % (label, r, 256 - r))
    print("  -> rank 255 is the MODAL rank of a random 256x256 GF(2) matrix")
    print("     (deficiency 1 is more likely than full rank): the 1-dimensional")
    print("     nullspace is generic noise, identical at true and random d.")
    print("     No nullspace direction corresponds to d.")
    print()

def demo_gf2_newton(d):
    print("=== GF(2): Newton via jacsat.solve_null on the pubkey map — basin probe ===")
    qxb = bits_of(pubx(d))
    def newton(x, steps=3):
        for _ in range(steps):
            cols, fx = gf2_jacobian(f_pub, x, 256)
            ymask = 0
            for i in range(256):
                if fx[i] ^ qxb[i]: ymask |= 1 << i
            dx, nulls = jacsat.solve_null(cols, ymask, 256)
            x ^= dx
        return x
    for label, x0 in [("flip bit 0    ", d ^ 1), ("flip bits 0-1 ", d ^ 3),
                      ("flip bits 0-3 ", d ^ 0xF), ("flip bits 0-7 ", d ^ 0xFF),
                      ("flip bits 0-15", d ^ 0xFFFF), ("flip bit 100  ", d ^ (1 << 100)),
                      ("random        ", random.Random(9).getrandbits(256))]:
        hd0 = bin(x0 ^ d).count("1")
        xe = newton(x0)
        hd1 = bin(xe ^ d).count("1")
        verdict = "converged" if xe == d else ("closer " if hd1 < hd0 else "drift")
        print("  %s: hd %3d -> %3d  (%s)" % (label, hd0, hd1, verdict))
    print("  -> a single-bit correction converges (any position: the solve finds")
    print("     a rank-1 error); two or more wrong bits drift forever. The basin")
    print("     is 256 states out of 2^256 (~2^-248) — less effective than brute")
    print("     force at any budget, and unreachable from any real distance.")
    print()

def demo_gf2_sigeq(d):
    print("=== GF(2): one sig equation s*k - r*d - z mod N, at the TRUE point ===")
    r0, s0, z0 = gen_corpus(d, "none", 1)[0]
    k0 = conv_a_k(d.to_bytes(32, "big"), z0.to_bytes(32, "big"))
    mask = (1 << 256) - 1
    def F(dk):
        dd, kk = dk >> 256, dk & mask
        return bits_of((s0 * kk - r0 * dd - z0) % N)
    x = (d << 256) | k0
    cols, fx = gf2_jacobian(F, x, 512)
    r = gf2_rank(cols)
    print("  residual at truth: %d (0 confirms the point satisfies the equation)"
          % sum(fx))
    print("  unknowns 512 (bits of d,k), rank %d -> nullity %d" % (r, 512 - r))
    print("  -> 2^%d fictitious linearized directions even AT the answer;" % (512 - r))
    print("     over GF(N) the same equation needs no linearization at all.")
    print()

def main():
    import hashlib
    d = int.from_bytes(hashlib.sha256(b"synthetic-lab master key").digest(), "big") % N
    print("planted d =", hex(d))
    print()
    demo_gfn(d)
    demo_gf2_pubkey(d)
    demo_gf2_newton(d)
    demo_gf2_sigeq(d)
    print("MORAL: the nullspace method is real — over the field where the")
    print("constraints are actually linear. Sigs are linear over GF(N);")
    print("weak nonces make that system determined. Nothing about x(d*G)")
    print("or mod-N bit arithmetic is ever GF(2)-linear, so over GF(2) the")
    print("Jacobian is a local fiction and the nullspace is noise.")

if __name__ == "__main__":
    main()
