#!/usr/bin/env python3
"""
nonlinearity_probe.py — measure the nonlinear remainder that stacked
Jacobians would have to carry.

Over GF(2), the chain rule is exact: the composition of per-layer
Jacobians IS the total Jacobian. So a stack of linear layers captures
exactly the first-order part of a map and nothing more. What it drops
is the second mixed difference (and higher):

    D_ij f(x) = f(x) ^ f(x^e_i) ^ f(x^e_j) ^ f(x^e_i^e_j)

For a GF(2)-affine map this is identically ZERO for every i, j, x.
For a random-looking map it has ~128 of 256 bits set, for every pair.
That term is the nonlinearity; no number of linear layers represents it.

  python nonlinearity_probe.py
"""
import hashlib, random, sys
sys.path.insert(0, ".")
from synthlab import N, pmul, conv_a_k

M = (1 << 256) - 1

def second_diff_hw(f, x, i, j):
    fx  = f(x)
    fi  = f(x ^ (1 << i))
    fj  = f(x ^ (1 << j))
    fij = f(x ^ (1 << i) ^ (1 << j))
    return bin(fx ^ fi ^ fj ^ fij).count("1")

def affine_control(d):
    """A genuinely GF(2)-linear map: rotations + xor. Sanity: must give 0."""
    return d ^ (((d << 7) & M) | (d >> 249)) ^ (((d << 91) & M) | (d >> 165))

def kmap(d):
    """conv-A deterministic nonce as a function of d (z fixed)."""
    z32 = hashlib.sha256(b"probe z").digest()
    return conv_a_k((d % N).to_bytes(32, "big"), z32)

def pubmap(d):
    """Public-key x-coordinate as a function of d."""
    return pmul(d % N or 1)[0]

def probe(f, label, pairs=16, seed=5):
    rng = random.Random(seed)
    hws = [second_diff_hw(f, rng.getrandbits(256), *rng.sample(range(256), 2))
           for _ in range(pairs)]
    print("  %-15s second-difference weights: min=%3d avg=%5.1f max=%3d  (of 256 bits)"
          % (label, min(hws), sum(hws) / len(hws), max(hws)))
    return hws

def main():
    print("If a map were GF(2)-affine, every second mixed difference would be 0.")
    print("Measuring over 16 random (x, i, j) triples each:")
    print()
    probe(affine_control, "affine control")
    probe(kmap, "conv-A k-map")
    probe(pubmap, "pubkey x-map")
    print()
    print("Reading: every dropped second-order term is ~half the output bits,")
    print("and there are C(256,2) = 32,640 such pairs before cubic terms even")
    print("enter. The exact algebraic normal form has ~2^255 monomials. That")
    print("mass is the nonlinearity — stacking linear layers cannot represent")
    print("it, only recompute the same first-order fiction.")

if __name__ == "__main__":
    main()
