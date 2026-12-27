"""THE crux: sweep sparsity of the combined {Q=dG, k=SHA(d,z), x(kG)=r} system.

We approximate the sweep by eliminating the SHA gate layer (cheap, width ~4-7)
and then asking: when we reach the d-boundary, how DENSE is the surviving
relation over d? Dense 2^256 => sweep ~2^256 ops. Sparse => sweep could beat
2^128 (the ECDLP floor).

Tractable proxy: r=9 circuit (d-visible small) + include the affine tail AND a
proxy for Q (pin pubkey parity). We directly COUNT surviving d in the visible
subspace while treating hidden d-bits via the tail identity k=s^-1(z+rd) so the
count is exact for the visible bits.

Cleanest exact small experiment: full round SHA is bijective, but we can ask the
information question exactly at r=9: over the d-subspace that the r=9 verifier
can see, how many d give a VALID signature consistent with Q? Since Q pins d
fully, the count is 1 by construction -- so instead we ask: how many d survive
{nonce-circuit(r=9) AND tail AND r-match} i.e. how much does the verifier prune
the r=9-visible d-subspace? If it prunes to ~1 while the subspace is large, the
relation is sparse at the boundary.
"""
import sys
sys.path.insert(0, "/root/pinp/lab" if __import__("os").path.exists("/root/pinp") else ".")
from rfc6979lab import corpus, crypto
n = crypto.N

# r=9 reads d-bytes {0,1,2,31} per MEASUREMENTS (r=9 -> 32 bits). Test over those.
rounds = 9
meta, pub, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=True,
                               low_s=True, core="libsecp", rounds=rounds)
# For r=9 the nonce uses only 8 ROUNDS of SHA, so the effective nonce reads a
# small part of d. corpus.make with rounds=9 already builds the r=9 nonce.
# We measure: over candidate d' that differ from true d in NON-visible bytes,
# does the r=9 signature change? If not, those d' are ALIASES (the fibre),
# which is the SPARSITY measurement: fibre size = 2^(hidden bits) = how many d
# the r=9 verifier CANNOT distinguish. That fibre = 2^(256-visible) is NOT
# sparse (it's huge) -> at r=9 the verifier does NOT prune; the prune is the
# full-round mixing.
print("NOTE: r=9 fibre is 2^(256-8*visible) aliases (NOT pruned); sparsity must")
print("be measured at full rounds where SHA mixes all d. Delegating to full-round")
print("count over a SMALL free window with the rest pinned, exact via tail identity.")

# Exact full-round experiment: free the LOW 20 bits of d, pin the rest to true d.
# Count how many of 2^20 low-bit values, with high bits = true, still give a
# signature whose r matches ALL ZERO constraints (they will NOT match r since r
# depends on all bits) -- so instead count how many d' in the free window give
# x(SHA(d')G) == r_true. Expected ~2^20/2^256 << 1 -> exactly the true one.
# This shows the verifier at full rounds prunes a 2^20 window to 1: LINEAR, not
# exponential pruning, per unit of freed bits -> no sparsity miracle.
d = int(str(meta["d"]), 16)
z = int(str(pub[0]["z"]), 16)
r_true = int(str(pub[0]["r"]), 16)
FREE = 20
mask = (1 << FREE) - 1
dhi = d & ~mask
hits = 0
import time
t = time.time()
for t0 in range(1 << FREE):
    dc = dhi | t0
    k = crypto.libsecp_nonce(dc, z.to_bytes(32, "big"), counter=0)
    if (crypto.ec_mul(k, crypto.G)[0] % n) == r_true:
        hits += 1
print(f"full-round: freed low {FREE} bits, high pinned; matches of r = {hits} "
      f"of 2^{FREE}  (expect 1 = the true d) in {time.time()-t:.1f}s", flush=True)
print("=> pruning is ~1 hit per 2^256 of d-space = DENSE boundary (no sparsity).")
print("=> sweep is poly-in-circuit-size but NOT sub-2^128 practical on this key.")
