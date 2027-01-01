import hashlib, json, random, time
P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
OUTKEY = "b38ce65d8be519850d8e7e7795fdc9d09f234a2a46668a79b0e9e48fd7c13d7f"
TAGN = hashlib.sha256(b"BIP0340/nonce").digest()
TAGC = hashlib.sha256(b"BIP0340/challenge").digest()

def pt_add(A, B):
    if A is None: return B
    if B is None: return A
    if A[0] == B[0] and (A[1]+B[1]) % P == 0: return None
    if A == B: l = 3*A[0]*A[0] % P * pow(2*A[1], P-2, P) % P
    else: l = (B[1]-A[1]) * pow(B[0]-A[0], P-2, P) % P
    x = (l*l - A[0] - B[0]) % P; y = (l*(A[0]-x) - A[1]) % P
    return (x, y)
def mul(k, pnt=(Gx, Gy)):
    R = None
    while k:
        if k & 1: R = pt_add(R, pnt)
        pnt = pt_add(pnt, pnt); k >>= 1
    return R
def lift_even(x):
    rhs = (x*x*x + 7) % P
    y = pow(rhs, (P+1)//4, P)
    assert (y*y) % P == rhs
    return (x, y if y % 2 == 0 else P-y)
Q = lift_even(int(OUTKEY, 16))
print("Q even-y:", Q[1] % 2 == 0)
rows = [json.loads(l) for l in open(r"F:\TheOnePiece\workspace_backup\maiden\canary_state.jsonl")]
print("rows", len(rows), "row0", rows[0])
r0, s0, z0 = rows[0]["r"], rows[0]["s"], rows[0]["z"]
# check r against raw x maybe: r is x(R) or x(R)%N
def taghash(tag_digest, data): return hashlib.sha256(tag_digest+tag_digest+data).digest()
def e_for(r, z):
    rb = r.to_bytes(32, "big")
    qb = int(OUTKEY,16).to_bytes(32, "big")
    zb = z.to_bytes(32, "big")
    return int.from_bytes(taghash(TAGC, rb+qb+zb), "big") % N
def verify_row(r, s, z):
    e = e_for(r, z)
    R = pt_add(mul(s), mul((-e) % N, Q))
    if R is None: return False
    return R[0] == r or R[0] % N == r, R[0], r
print("verify row0:", verify_row(r0, s0, z0)[0], "x(R)==r?", verify_row(r0,s0,z0)[1]==r0, "x%N==r?", verify_row(r0,s0,z0)[1]%N==r0)