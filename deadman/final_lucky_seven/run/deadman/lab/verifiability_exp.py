"""Verifiability experiment — resolve the Captain's objection honestly.

Q1: does a signature carry info about d beyond the affine EC row?  (sig is
    pubkey-verifiable => k=f(d) is a full nonlinear 256->256 check on d.)
Q2: cold-start gradient: residual = Hamming distance between the nonce that
    conv_a predicts for a candidate d, and the sig's TRUE nonce. Summed over M
    sigs. Does residual correlate with Hamming distance to true d? (If yes,
    Newton/stacking can follow; if flat, no gradient from cold.)
No EC mul in the hot loop -> cheap.
"""
import hashlib, hmac, random, time, statistics

N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
M32 = 0xFFFFFFFF
K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]
IV = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]
def rotr(x,n): return ((x>>n)|(x<<(32-n)))&M32
def compress(state, w):
    a,b,c,d,e,f,g,h=state
    for i in range(64):
        if i<16: wi=w[i]
        else:
            s0=rotr(w[i-15],7)^rotr(w[i-15],18)^(w[i-15]>>3)
            s1=rotr(w[i-2],17)^rotr(w[i-2],19)^(w[i-2]>>10)
            wi=(w[i-16]+s0+w[i-7]+s1)&M32; w.append(wi)
        S1=rotr(e,6)^rotr(e,11)^rotr(e,25); ch=(e&f)^((~e&M32)&g)
        t1=(h+S1+ch+K[i]+wi)&M32
        S0=rotr(a,2)^rotr(a,13)^rotr(a,22); maj=(a&b)^(a&c)^(b&c)
        t2=(S0+maj)&M32
        h,g,f,e,d,c,b,a=g,f,e,(d+t1)&M32,c,b,a,(t1+t2)&M32
    return [(x+y)&M32 for x,y in zip(state,[a,b,c,d,e,f,g,h])]
def words(block): return [int.from_bytes(block[i:i+4],"big") for i in range(0,64,4)]
def sha256_blocks(state, msg):
    for i in range(0,len(msg),64): state=compress(state,words(msg[i:i+64]))
    return state
def conv_a_k(dbytes, zbytes, adata=bytes(32)):
    V0=b"\x01"*32; K0=bytes(32)
    K1=hmac.new(K0,V0+b"\x00"+dbytes+zbytes+adata,hashlib.sha256).digest()
    V1=hmac.new(K1,V0,hashlib.sha256).digest()
    K2=hmac.new(K1,V1+b"\x01"+dbytes+zbytes+adata,hashlib.sha256).digest()
    V2=hmac.new(K2,V1,hashlib.sha256).digest()
    msg=b"\x36"*32+K2+V2+b"\x00"+dbytes+zbytes+adata
    tail=msg[192:]+b"\x80"+bytes((56-(193%64))%64)+((193*8).to_bytes(8,"big"))
    full=msg[:192]+tail
    st=sha256_blocks(IV,full)
    return int.from_bytes(b"".join(x.to_bytes(4,"big") for x in st),"big")
def inv(a,m): return pow(a,m-2,m)
def add(P1,P2):
    if P1 is None: return P2
    if P2 is None: return P1
    x1,y1=P1;x2,y2=P2
    if x1==x2 and (y1+y2)%P==0: return None
    lam=((3*x1*x1)*inv(2*y1,P) if P1==P2 else (y2-y1)*inv(x2-x1,P))%P
    x3=(lam*lam-x1-x2)%P; return (x3,(lam*(x1-x3)-y1)%P)
G=(0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)
def mul(k,Pt=G):
    R=None
    while k:
        if k&1: R=add(R,Pt)
        Pt=add(Pt,Pt);k>>=1
    return R

random.seed(1234)
dtrue=random.randrange(1,N)
sigs=[]
for _ in range(16):
    z=random.randrange(1,N)
    k=conv_a_k(dtrue.to_bytes(32,"big"), z.to_bytes(32,"big"))%N
    sigs.append(dict(z=z,k=k))
print("planted d:", hex(dtrue), flush=True)

t=time.time(); conv_a_k(dtrue.to_bytes(32,"big"),sigs[0]["z"].to_bytes(32,"big")); print("one conv_a_k: %.4fs"%((time.time()-t)), flush=True)

def residual(dcand, sub):
    db=dcand.to_bytes(32,"big"); s=0
    for sg in sub:
        kp=conv_a_k(db, sg["z"].to_bytes(32,"big"))%N
        s+=bin(kp^sg["k"]).count("1")
    return s

print("\nQ2 gradient: residual (nonce Hamming dist) vs Hamming dist to true d", flush=True)
for M in [1,2,4,8,16]:
    sub=sigs[:M]; pts=[]
    for _ in range(60):
        db=bytearray(dtrue.to_bytes(32,"big")); nb=random.randrange(1,80)
        for _ in range(nb):
            bit=random.randrange(256); db[bit//8]^=(1<<(7-bit%8))
        dc=int.from_bytes(db,"big"); hd=bin(dc^dtrue).count("1")
        pts.append((hd,residual(dc,sub)))
    hds=[p[0] for p in pts]; ress=[p[1] for p in pts]
    corr=statistics.correlation(hds,ress) if len(set(hds))>1 else float('nan')
    near=[r for h,r in pts if h<=8]; far=[r for h,r in pts if h>=40]
    nm=statistics.mean(near) if near else float('nan'); fm=statistics.mean(far) if far else float('nan')
    print(f"  M={M:2d}: corr={corr:+.3f}  res@hd<=8={nm:8.1f}  res@hd>=40={fm:8.1f}  rand={128*M}", flush=True)

# Q1: exact-d check (true d reproduces every sig's k), and a far candidate does not
print("\nQ1: true d reproduces all nonces:", all(conv_a_k(dtrue.to_bytes(32,'big'),s['z'].to_bytes(32,'big'))%N==s['k'] for s in sigs), flush=True)
