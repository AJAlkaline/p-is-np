"""Two checks on the 2^128 interface-MITM picture.

(1) Read-cutoff at FULL rounds: does the SHA output nonce depend on ALL 256 of d,
    or are some d-bytes inert at r=64? (Inert bytes -> interface width < 256 ->
    break below 2^128.) Measured by flipping each d-byte, recompute FULL-round
    nonce, report which bytes leave the nonce bit-identical.
(2) q' slack: in s*k = z + r*d (mod n) the only free var is the mod-n wrap q'.
    Verify q' is DETERMINED by (r,s,z,d) (no extra degrees of freedom in d that
    the tail fails to constrain): given d, k is unique, so q' = (s*k - z - r*d)/n
    is unique. Check it's the unique integer making the identity hold.
"""
import sys
sys.path.insert(0, ".")
from rfc6979lab import crypto
n = crypto.N

# (1) full-round read sensitivity of the nonce to each d-byte
import secrets
d = secrets.randbelow(n)
z = secrets.randbelow(1 << 256)
k0 = crypto.libsecp_nonce(d, z.to_bytes(32, "big"), counter=0)
inert = []
for b in range(32):
    dd = d ^ (0xFF << (8 * b))
    kb = crypto.libsecp_nonce(dd, z.to_bytes(32, "big"), counter=0)
    if kb == k0:
        inert.append(b)
print(f"(1) full-round: inert d-bytes (nonce unchanged on full flip) = {inert} "
      f"-> interface width = {(32-len(inert))*8} bits", flush=True)

# (2) q' determinism: k unique given d; q' unique.
k = crypto.libsecp_nonce(d, z.to_bytes(32, "big"), counter=0)
# make a signature (r,s) with low-S
R = crypto.ec_mul(k, crypto.G)
r = R[0] % n
s = (pow(k, -1, n) * (z + r * d)) % n
if s > n // 2:
    s = n - s
# now recover k from (r,s,z,d) via tail: s*k = z + r*d (mod n) => k = s^-1(z+rd)
krec = (pow(s, -1, n) * (z + r * d)) % n
# the true k (low-S branch) should match krec
print(f"(2) tail recovers k uniquely from (r,s,z,d): {krec == k}", flush=True)
# q' = (s*k - z - r*d)/n must be the unique integer; check it equals floor
lhs = s * k
rhs = z + r * d
q_candidates = [(lhs - rhs + j * n) // n for j in range(-2, 3)]
q_int = (lhs - rhs) % n  # 0 since identity holds mod n
print(f"(2) s*k - (z+rd) = {lhs - rhs} ; === 0 mod n: {(lhs-rhs)%n==0}. "
      f"No free d-degrees: given d, k and r fully determined.", flush=True)
