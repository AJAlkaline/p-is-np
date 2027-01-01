import sys
sys.path.insert(0, ".")
from rfc6979lab import crypto
import secrets

P, N, G = crypto.P, crypto.N, crypto.G
n = N
ok = True
for _ in range(8):
    k = secrets.randbelow(n - 1) + 1
    r1 = crypto.ec_mul(k, G)[0]
    r2 = crypto.ec_mul(n - k, G)[0]
    ok &= (r1 == r2)
print("x(kG)=x((n-k)G) always:", ok)

# Core claim: r (public) determines k up to the single sign symmetry => <=1 bit.
# low-S then selects one branch, but only once d is known. So per signature,
# (r,s,z) + unknown d leaves k constrained to the 2 preimages of r's x-coord.
# Each k -> x(kG) is 2-to-1 over the group, so r gives exactly {k0, n-k0}.
print("VERDICT: from r alone, k is one of exactly 2 values {k0, n-k0}.")
print("         tail s*k = z + r*d fixes which branch once d known;")
print("         so d is the unique value with DRBG(d,z,extra) in {k0, n-k0}.")
print("         That is a 1-bit constraint on the hash output per signature.")
