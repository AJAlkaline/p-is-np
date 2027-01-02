import sys
sys.path.insert(0, ".")
from rfc6979lab import corpus, crypto
n = crypto.N

rounds = 9
meta, pub, truth = corpus.make(seed=0, m=3, mask_bits=0, grind=True,
                               low_s=True, core="libsecp", rounds=rounds)
d = int(str(meta["d"]), 16)
zs = [int(str(p["z"]), 16) for p in pub]
rs = [int(str(p["r"]), 16) for p in pub]

def rpred(dc, z):
    k = crypto.libsecp_nonce(dc, z.to_bytes(32, "big"), counter=0)
    return crypto.ec_mul(k, crypto.G)[0] % n

# 1) Which bytes of d does r=9 read? flip each byte, see if signature 0 r changes.
base = rs[0]
read_bytes = []
for b in range(32):
    dc = d ^ (0xFF << (8 * b))
    try:
        if rpred(dc, zs[0]) != base:
            read_bytes.append(b)
    except Exception:
        pass
print(f"r=9 reads d-bytes (flip changes r): {read_bytes}", flush=True)

# 2) Over-determination: with those byte(s) free and the rest pinned, enumerate
# survivors for m=1,2,3.
free_bytes = read_bytes
F = len(free_bytes)
print(f"free bytes={F} -> 2^{8*F} candidates", flush=True)
if 8 * F <= 20:
    for mtest in (1, 2, 3):
        surv = []
        for val in range(1 << (8 * F)):
            dc = d
            for j, b in enumerate(free_bytes):
                byte = (val >> (8 * j)) & 0xFF
                dc = (dc & ~(0xFF << (8 * b))) | (byte << (8 * b))
            ok = all(rpred(dc, zs[i]) == rs[i] for i in range(mtest))
            if ok:
                surv.append(val)
        trueval = sum((((d >> (8 * b)) & 0xFF) << (8 * j)) for j, b in enumerate(free_bytes))
        print(f"m={mtest}: survivors={len(surv)} true={trueval} list={surv if len(surv)<=20 else surv[:20]}", flush=True)
