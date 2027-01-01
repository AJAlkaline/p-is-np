import hashlib, json, random, time
P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
OUTKEY = "b38ce65d8be519850d8e7e7795fdc9d09f234a2a46668a79b0e9e48fd7c13d7f"
TAGN = hashlib.sha256(b"BIP0340/nonce").digest()
TAGC = hashlib.sha256(b"BIP0340/challenge").digest()
QX = int(OUTKEY, 16); QXB = QX.to_bytes(32, "big")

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
Q = lift_even(QX)
rows = [json.loads(l) for l in open(r"F:\TheOnePiece\workspace_backup\maiden\canary_state.jsonl")]
def th(tag, data): return hashlib.sha256(tag+tag+data).digest()
def nonce(d): return int.from_bytes(th(TAGN, d.to_bytes(32,"big") + ROW["z"].to_bytes(32,"big")), "big") % N
def e_of(r, z): return int.from_bytes(th(TAGC, r.to_bytes(32,"big") + QXB + z.to_bytes(32,"big")), "big") % N
def F(d):
    return (ROW["s"] - ROW["e"] * d - nonce(d)) % N

def solve_gf2(mat_rows, rhs):
    aug = [(mat_rows[i] | (rhs[i] << 256)) for i in range(256)]
    piv = []; r = 0
    for c in range(256):
        p = None
        for i in range(r, 256):
            if (aug[i] >> c) & 1: p = i; break
        if p is None: continue
        aug[r], aug[p] = aug[p], aug[r]
        pr = aug[r]
        for i in range(256):
            if i != r and ((aug[i] >> c) & 1): aug[i] ^= pr
        piv.append(c); r += 1
        if r == 256: break
    for i in range(r, 256):
        if (aug[i] >> 256) & 1: return None, r
    delta = 0
    for i, c in enumerate(piv):
        if (aug[i] >> 256) & 1: delta |= (1 << c)
    return delta, r

def jac_rows(d, f):
    cols = [F(d ^ (1 << i)) ^ f for i in range(256)]
    mr = []
    for j in range(256):
        row = 0
        for i in range(256):
            if (cols[i] >> j) & 1: row |= (1 << i)
        mr.append(row)
    return mr

def newton(d0, steps=100):
    d = d0; hist = []
    for it in range(steps):
        f = F(d); hist.append(f.bit_count())
        if f == 0: return d, True, it, hist, 256
        mr = jac_rows(d, f)
        rhs = [(f >> j) & 1 for j in range(256)]
        delta, rank = solve_gf2(mr, rhs)
        if delta is None or delta == 0: return d, False, it, hist, rank
        d ^= delta
    return d, F(d) == 0, steps, hist, 0

rng = random.Random(12345)
d0 = rng.getrandbits(256) % N
z0 = rows[0]["z"]
k0 = int.from_bytes(th(TAGN, d0.to_bytes(32,"big") + z0.to_bytes(32,"big")), "big") % N
R = mul(k0); r0 = R[0]; e0 = e_of(r0, z0); s0 = (k0 + e0 * d0) % N
ROW = {"r": r0, "s": s0, "z": z0, "e": e0}
print("planted F(d0)=0:", F(d0) == 0)
for hd in (1,2,3,4,8,16):
    okc = 0
    for t in range(5):
        dd = d0
        for _ in range(hd): dd ^= 1 << rng.randrange(256)
        dres, ok, it, hist, rank = newton(dd, 100)
        okc += int(ok and dres == d0)
    print(f"  near hd={hd}: converged-to-true {okc}/5")
t0 = time.time(); succ = 0; exact = 0; finals = []
for t in range(50):
    dd = rng.getrandbits(256) % N
    dres, ok, it, hist, rank = newton(dd, 100)
    succ += int(ok); exact += int(ok and dres == d0)
    finals.append(hist[-1] if hist else None)
print(f"planted cold random 50 starts: ok={succ} exact={exact} time={time.time()-t0:.2f}s final_w_hist={sorted(set(finals))}")
ROW = {"r": rows[0]["r"], "s": rows[0]["s"], "z": rows[0]["z"], "e": e_of(rows[0]["r"], rows[0]["z"])}
print("real row0 F(0)=w", F(0).bit_count())
t0 = time.time(); okc = 0; found = []
for t in range(30):
    dd = rng.getrandbits(256) % N
    dres, ok, it, hist, rank = newton(dd, 80)
    if ok:
        okc += 1
        found.append((hex(dres), mul(dres)[0] == QX, it, hist[-1]))
print(f"real canary cold 30 starts: roots={okc} time={time.time()-t0:.2f}s")
for f in found[:10]: print("   root:", f[0], "pubkey_x_ok", f[1], "iters", f[2], "final_w", f[3])