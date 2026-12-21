#!/usr/bin/env python3
"""
Demo 7: Deterministic nonces (RFC 6979) - what the leak attacks can and can't do
================================================================================

Companion to "Attacking ECDSA with Leaky Nonces". Demos 5-6 attacked BIASED or
LEAKED nonces (lattice for >=4-bit leaks, Bleichenbacher FFT for 1-bit/sub-bit).
Natural question: what happens when the wallet uses a DETERMINISTIC nonce
(RFC 6979 / HMAC-DRBG, as Bitcoin does)?

The answer has two halves, and this demo shows both on a real secp256k1 key:

  A) A CORRECT deterministic nonce is statistically uniform, so it has NO bias
     for Bleichenbacher or the HNP lattice to lock onto. The FFT that nailed a
     1-bit leak at 50 sigma in Demo 6 finds nothing here. This is exactly why
     RFC 6979 exists - it closes the RNG-bias attack surface entirely.

  B) Determinism does not make you safe; it CHANGES the threat:
       B1) FAULT attack - one glitch during signing makes the SAME nonce sign
           two different messages -> shared r -> private key in one division.
       B2) BUGGY derivation - if the deterministic generator is itself biased
           (a truncation/masking bug), the bias is NOISE-FREE, so the lattice
           recovers the key from close to the information-theoretic minimum
           number of signatures - worse than a random biased RNG, not better.

Dependencies: numpy, sympy, fpylll. Everything else stdlib.
"""

import numpy as np, random, hashlib, hmac, math, sympy
from fpylll import IntegerMatrix, LLL

# ---------------------------------------------------------------- secp256k1
P  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
N  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
def inv(x,m): return pow(x,-1,m)
def padd(A,B):
    if A is None: return B
    if B is None: return A
    x1,y1=A; x2,y2=B
    if x1==x2 and (y1+y2)%P==0: return None
    l=(3*x1*x1)*inv(2*y1,P)%P if A==B else (y2-y1)*inv((x2-x1)%P,P)%P
    x3=(l*l-x1-x2)%P; return (x3,(l*(x1-x3)-y1)%P)
def pmul(k,A):
    R=None;Q=A
    while k>0:
        if k&1:R=padd(R,Q)
        Q=padd(Q,Q);k>>=1
    return R
G=(Gx,Gy)

# RFC 6979 for a given order q (q=N for secp256k1; smaller q for the DSA subgroup)
def rfc6979(x, z, q=N):
    qlen=q.bit_length(); rolen=(qlen+7)//8
    def b2i(b): v=int.from_bytes(b,"big"); l=len(b)*8; return v>>(l-qlen) if l>qlen else v
    z1=b2i(z.to_bytes(rolen,"big")); zo=(z1-q if z1>=q else z1).to_bytes(rolen,"big")
    xo=x.to_bytes(rolen,"big")
    V=b"\x01"*32; K=b"\x00"*32
    K=hmac.new(K,V+b"\x00"+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    K=hmac.new(K,V+b"\x01"+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    while True:
        T=b""
        while len(T)*8<qlen: V=hmac.new(K,V,hashlib.sha256).digest(); T+=V
        k=b2i(T)
        if 1<=k<q: return k
        K=hmac.new(K,V+b"\x00",hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()

# ---- Bitcoin encodings (so the recovered secret is visibly a real key) ----
_B58="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
def b58check(payload):
    chk=hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]; n=int.from_bytes(payload+chk,"big"); o=""
    while n>0: n,r=divmod(n,58); o=_B58[r]+o
    return "1"*(len(payload+chk)-len((payload+chk).lstrip(b"\x00")))+o
def wif(priv): return b58check(bytes([0x80])+priv.to_bytes(32,"big")+b"\x01")
def cpub(Q): x,y=Q; return (b"\x02" if y%2==0 else b"\x03")+x.to_bytes(32,"big")
def addr(Q): return b58check(bytes([0])+hashlib.new("ripemd160",hashlib.sha256(cpub(Q)).digest()).digest())

# ============================================================================
def part_A():
    print("="*74)
    print("A) Correct RFC 6979 is unbiased -> the leak attacks find NOTHING")
    print("   (Bleichenbacher FFT in a real DSA subgroup, q ~ 2^20)")
    print("="*74)
    q=int(sympy.prevprime(2**20)); random.seed(1)
    while True:
        p=random.randrange(2**235,2**236)*q+1
        if sympy.isprime(p): break
    h=2
    while pow(h,(p-1)//q,p)==1: h+=1
    g=pow(h,(p-1)//q,p); x=random.randrange(1,q); y=pow(g,x,p)
    def fft(nonce_fn, M, seed):
        random.seed(seed); W=np.zeros(q,dtype=np.complex128)
        for i in range(M):
            z=int.from_bytes(hashlib.sha256(f"{seed}{i}".encode()).digest(),"big")%q
            k=nonce_fn(z,i); r=pow(g,k,p)%q; s=pow(k,-1,q)*(z+x*r)%q; si=pow(s,-1,q)
            W[r*si%q]+=np.exp(2j*np.pi*(z*si%q)/q)
        b=np.abs(np.fft.ifft(W)); pk=int(np.argmax(b))
        return pk,(b[pk]-b.mean())/b.std(),(b[x]-b.mean())/b.std()
    pk,zp,zt = fft(lambda z,i: rfc6979(x,z,q), 1500, 0)                 # correct deterministic
    pk2,zp2,zt2 = fft(lambda z,i: random.randrange(0,q//2), 1500, 0)    # 1-bit leak, for contrast
    print(f"  correct RFC 6979 : argmax d'={pk} (true x={x}) -> {'HIT' if pk==x else 'MISS'};"
          f" z at true key = {zt:.1f}sigma  => no signal")
    print(f"  1-bit-leaked     : argmax d'={pk2} -> {'HIT' if pk2==x else 'MISS'};"
          f" z at true key = {zt2:.1f}sigma  => sharp peak")
    print("  (the ~6 sigma 'peak' on the correct case is just the max of ~2^20 noise bins,")
    print("   and it is NOT at the key - the attack has nothing to recover.)\n")

def part_B(d, Q):
    print("="*74)
    print("B1) Determinism's own weakness: the FAULT attack (real secp256k1)")
    print("="*74)
    z1=int.from_bytes(hashlib.sha256(b"spend 0.4 BTC to Alice").digest(),"big")%N
    z2=int.from_bytes(hashlib.sha256(b"spend 0.4 BTC to Mallory").digest(),"big")%N
    k=rfc6979(d,z1)                       # nonce derived deterministically from (d, z1)
    r=pmul(k,G)[0]%N
    s1=inv(k,N)*(z1+r*d)%N                # honest signature over z1
    s2=inv(k,N)*(z2+r*d)%N                # glitch: k is reused, message is z2 -> SAME r
    k_rec=((z1-z2)*inv((s1-s2)%N,N))%N
    d_rec=((s1*k_rec-z1)*inv(r,N))%N
    print(f"  two signatures share r = {hex(r)[:18]}...  (the visible tell of nonce reuse)")
    print(f"  recovered private key == wallet key: {d_rec==d};  WIF matches: {wif(d_rec)==wif(d)}")
    print("  One glitched signature, no lattice, no statistics - the PS3 / 2013-Android-")
    print("  wallet break. Determinism makes this reuse systematic rather than a lucky RNG.\n")

def part_C(d, Q):
    print("="*74)
    print("B2) A BUGGY deterministic derivation: noise-free bias, minimal signatures")
    print("="*74)
    def buggy(d,z): return rfc6979(d,z) >> 8            # bug: top byte of every nonce is zero
    def recover(m, ell=8, seed=1):
        random.seed(seed); w=256-ell; B=1<<w
        zs=[int.from_bytes(hashlib.sha256(f"c{i}{seed}".encode()).digest(),"big")%N for i in range(m)]
        t=[];u=[]
        for z in zs:
            k=buggy(d,z); r=pmul(k,G)[0]%N; s=inv(k,N)*(z+r*d)%N
            t.append(r*inv(s,N)%N); u.append(z*inv(s,N)%N)
        a0i=inv(t[0],N); alpha=[t[i]*a0i%N for i in range(m)]; beta=[(u[i]-alpha[i]*u[0])%N for i in range(m)]
        dim=m+1; M=IntegerMatrix(dim,dim); M[0,0]=1
        for i in range(1,m): M[0,i]=alpha[i]
        for i in range(1,m): M[i,i]=N
        M[m,0]=-(B//2)
        for i in range(1,m): M[m,i]=beta[i]-B//2
        M[m,m]=B
        LLL.reduction(M)
        for i in range(dim):
            row=[M[i,j] for j in range(dim)]
            for sg in(1,-1):
                k0=sg*row[0]+B//2
                if 0<=k0<B and pmul((k0-u[0])*a0i%N,G)==Q: return (k0-u[0])*a0i%N
        return None
    print(f"  bug: derivation zeroes the top 8 bits of every nonce (info-theoretic min = 256/8 = 32 sigs)")
    for m in (33, 36, 40):
        rec=recover(m)
        print(f"    m={m} signatures -> recovered: {rec==d}")
        if rec==d: break
    print("  Because the leak is deterministic there is zero RNG noise to blur it, so plain")
    print("  LLL recovers near the 32-signature floor - a buggy deterministic generator is")
    print("  the EASIEST case, not a safe one.\n")

def main():
    random.seed(0xB17C01); d=random.randrange(1,N); Q=pmul(d,G)
    print("Real secp256k1 wallet:")
    print(f"  WIF {wif(d)}")
    print(f"  address {addr(Q)}")
    print(f"  nonces: RFC 6979 deterministic (HMAC-SHA256 DRBG), as libsecp256k1\n")
    part_A()
    part_B(d, Q)
    part_C(d, Q)
    print("="*74)
    print("Verdict: a CORRECT deterministic nonce defeats the Demo 5-6 leak attacks")
    print("outright - but it trades the RNG surface for a fault surface, and a buggy")
    print("deterministic generator leaks more cleanly than a random one, not less.")
    print("="*74)

if __name__ == "__main__":
    main()
