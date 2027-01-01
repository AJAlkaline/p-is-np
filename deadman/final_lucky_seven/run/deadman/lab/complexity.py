"""Reason out the recovery complexity precisely, and test the ONE structural
opening: is there a cheap (sub-2^256) inversion of R(d)=x(G*SHA(HMAC(d,z)))?

Route A (direct): R is 256->256; generic inversion 2^256.
Route B (ECDLP first): solve x(kG)=r -> k in {k0,n-k0} ONLY IF you can solve
   ECDLP (2^128 generic). Then invert the hash HMAC(d,z)->k : a 256->256 hash with
   d the only unknown = 2^256 generic. So route B is NOT < 2^256 either (hash
   inversion dominates). => MITM does not give 2^128 unless hash inverts cheaply.
Route C (hash first, the structural hope): invert HMAC(d,z) as a FUNCTION OF d to
   the preimage SET {d : HMAC(d,z)=k} for many k simultaneously? no.

The real lever the consolidation sweep offers: solve R(d)=r by SWEEP (width 256,
 poly in circuit). That is 'polynomial in circuit size' = poly(2^20) as a NUMBER
 ~ 2^260 ops. NOT runnable. So runnable recovery = 2^256 generic OR 2^128 IF the
 hash inverts below 2^256 (it doesn't, it's SHA-256).

CONCLUSION to verify numerically: the dominating cost is inverting the 256->256
hash HMAC(d,z)->k and/or R directly = 2^256, NOT 2^128. The 2^128 rho bound
applies to ECDLP ALONE, but here ECDLP is not the bottleneck; the hash is.
"""
import sys
sys.path.insert(0, ".")
from rfc6979lab import crypto
n = crypto.N
# Demonstrate the hash inversion is the wall: given k, find d with
# libsecp_nonce(d,z)=k requires searching d (no inverse). Show nonce is a
# bijective-looking function of d (2^256 inputs -> 2^256 outputs, no collision
# shortcut): sample, confirm injective on samples (bijection on Z_n).
import secrets
z = secrets.randbelow(1 << 256)
seen = {}
coll = 0
for _ in range(20000):
    d = secrets.randbelow(n)
    k = crypto.libsecp_nonce(d, z.to_bytes(32, "big"), counter=0)
    if k in seen:
        coll += 1
    seen[k] = d
print(f"20k random d -> nonce: collisions={coll} (0 expected; bijection-like)")
print(f"=> inverting nonce->d is a 256->~256 bijection on Z_n: 2^256 generic.")
print("=> dominant recovery cost ~2^256 (hash inversion), not 2^128 (ECDLP).")
print("   The consolidation sweep is poly in CIRCUIT SIZE, giving ~2^256 OPS")
print("   on this instance -- the SAME as generic. No sub-2^256 miracle.")
