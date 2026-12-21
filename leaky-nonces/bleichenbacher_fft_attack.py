#!/usr/bin/env python3
"""
Demo 6: Bleichenbacher's FFT attack on 1-bit and sub-bit nonce leaks
====================================================================

Companion to "Attacking ECDSA with Leaky Nonces". Demo 5 showed the LATTICE
(HNP/BKZ) attack recovering a secp256k1 key from >=4-bit nonce leaks. Below ~2
bits the planted vector stops being the shortest in the lattice and geometry
fails - exactly the regime the report's Demo 3 hands to Bleichenbacher's
statistical FFT method. This demo pushes that method to the 1-bit and sub-bit
cases, and is honest about what that costs at full 256-bit scale.

Two parts:
  PART 1  End-to-end FFT key recovery at a scale where the whole key space fits
          in one transform: a real DSA subgroup of prime order q ~ 2^20 (64x the
          report's 2^16). 1-bit and 75/25 sub-bit leaks, full key recovered and
          verified. This is the FFT doing what the lattice cannot.
  PART 2  The same bias measured on a REAL secp256k1 wallet, the reduction step
          that a large-group attack needs, and the honest signature-count
          extrapolation - i.e. why a 1-bit secp256k1 break is the LadderLeak
          (Aranha et al., CCS 2020) regime: ~2^30-2^40 signatures, not a laptop.

Dependencies: numpy, sympy. Everything else stdlib.
"""

import numpy as np, random, hashlib, math, time, sympy

# ============================================================================
# PART 1 - Bleichenbacher FFT at 2^20: full key recovery (1-bit and sub-bit)
# ============================================================================
def part1():
    print("="*72)
    print("PART 1  Bleichenbacher FFT recovery in a real DSA subgroup (q ~ 2^20)")
    print("="*72)
    q = int(sympy.prevprime(2**20))                      # prime subgroup order
    random.seed(1)
    while True:                                          # p = m*q+1 prime, ~256-bit
        p = random.randrange(2**235, 2**236) * q + 1
        if sympy.isprime(p): break
    h = 2
    while pow(h, (p-1)//q, p) == 1: h += 1
    g = pow(h, (p-1)//q, p)                              # generator of order q
    x = random.randrange(1, q)                           # the private key
    y = pow(g, x, p)                                     # the public key
    print(f"  subgroup order q = {q}  (~2^{q.bit_length()}),  p ~ 2^{p.bit_length()}")
    print(f"  private key x = {x}\n")

    def collect(M, mode, seed):
        random.seed(seed)
        W = np.zeros(q, dtype=np.complex128)
        for i in range(M):
            z = int.from_bytes(hashlib.sha256(f"{mode}{i}{seed}".encode()).digest(),"big") % q
            if mode == "1bit":
                k = random.randrange(0, q//2)                       # top bit known 0
            else:                                                  # 75/25 sub-bit bias
                k = random.randrange(0, q//2) if random.random() < 0.75 else random.randrange(q//2, q)
            r = pow(g, k, p) % q
            s = pow(k, -1, q) * (z + x*r) % q                      # real DSA signature
            si = pow(s, -1, q)
            W[r*si % q] += np.exp(2j*np.pi*(z*si % q)/q)           # phase-weighted multiplier histogram
        return W

    for mode, M in [("1bit", 1500), ("subbit", 6000)]:
        t0 = time.time()
        W = collect(M, mode, seed=0)
        bias = np.abs(np.fft.ifft(W))                   # |Bias(d')| for every d' in [0,q) in one FFT
        peak = int(np.argmax(bias))
        z = (bias[peak] - bias.mean()) / bias.std()
        ok = (peak == x) and (pow(g, peak, p) == y)
        label = "1-bit leak      " if mode == "1bit" else "sub-bit (75/25) "
        print(f"  {label}: M={M:5d} sigs -> peak d'={peak} {'== x, VERIFIED' if ok else 'MISS'}"
              f"  (z = {z:.1f}sigma, {time.time()-t0:.1f}s)")
    print()

# ============================================================================
# PART 2 - the same leak on a REAL secp256k1 wallet, and the honest cost
# ============================================================================
P_  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
Gx  = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy  = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
N_  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
def _inv(x,m): return pow(x,-1,m)
def _add(Pt,Qt):
    if Pt is None: return Qt
    if Qt is None: return Pt
    x1,y1=Pt; x2,y2=Qt
    if x1==x2 and (y1+y2)%P_==0: return None
    l=(3*x1*x1)*_inv(2*y1,P_)%P_ if Pt==Qt else (y2-y1)*_inv((x2-x1)%P_,P_)%P_
    x3=(l*l-x1-x2)%P_; return (x3,(l*(x1-x3)-y1)%P_)
def _mul(k,Pt):
    R=None;Q=Pt
    while k>0:
        if k&1:R=_add(R,Q)
        Q=_add(Q,Q);k>>=1
    return R
_G=(Gx,Gy)
def _rfc6979(priv,z):
    import hmac
    xo=priv.to_bytes(32,"big"); zo=(z%N_).to_bytes(32,"big")
    V=b"\x01"*32; K=b"\x00"*32
    K=hmac.new(K,V+b"\x00"+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    K=hmac.new(K,V+b"\x01"+xo+zo,hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()
    while True:
        V=hmac.new(K,V,hashlib.sha256).digest(); k=int.from_bytes(V,"big")
        if 1<=k<N_: return k
        K=hmac.new(K,V+b"\x00",hashlib.sha256).digest(); V=hmac.new(K,V,hashlib.sha256).digest()

def _bias(ks):
    return abs(np.mean(np.exp(2j*np.pi*np.array([float(int(k)%N_)/N_ for k in ks]))))

def part2():
    print("="*72)
    print("PART 2  The same bias on a REAL secp256k1 wallet - and the honest cost")
    print("="*72)
    random.seed(0xB17C01); priv=random.randrange(1,N_)
    M=4000
    # 1-bit side-channel: keep RFC 6979 signatures whose nonce top bit is 0
    ks1=[]; t1=[]; k_full=[]
    for i in range(3*M):
        z=int.from_bytes(hashlib.sha256(f"s{i}".encode()).digest(),"big")%N_
        k=_rfc6979(priv,z); r=_mul(k,_G)[0]%N_; s=_inv(k,N_)*(z+r*priv)%N_
        if s>N_//2: s=N_-s
        keff=_inv(s,N_)*(z+r*priv)%N_
        if keff < N_//2:                               # side channel: "short" nonce
            ks1.append(keff); t1.append(r*_inv(s,N_)%N_); k_full.append(keff)
        if len(ks1)>=M: break
    b1=_bias(ks1)
    print(f"  1-bit leak  (RFC 6979 + timing side channel): {len(ks1)} usable sigs, "
          f"|bias| = {b1:.3f}  (theory 2/pi = {2/math.pi:.3f})")

    # sub-bit: a biased RNG (not RFC 6979) that lands in the low half 75% of the time
    random.seed(5); ks2=[]
    for i in range(M):
        k = random.randrange(0,N_//2) if random.random()<0.75 else random.randrange(N_//2,N_)
        ks2.append(k)
    b2=_bias(ks2)
    print(f"  sub-bit 75/25 (biased RNG):                    {M} sigs, "
          f"|bias| = {b2:.3f}  (~0.5x the 1-bit bias; needs ~{(b1/b2)**2:.0f}x more samples)\n")

    # one Bleichenbacher reduction round on the 1-bit samples: sort by t, difference
    order=sorted(range(len(t1)), key=lambda j:int(t1[j]))
    ts=[int(t1[j]) for j in order]; ks=[int(k_full[j]) for j in order]
    tp=[ts[j+1]-ts[j] for j in range(len(ts)-1)]
    kp=[ks[j+1]-ks[j] for j in range(len(ks)-1)]
    print(f"  one sort-and-difference reduction round ({len(ts)} samples):")
    print(f"    multiplier range  256 bits -> {int(max(tp)).bit_length()} bits")
    print(f"    |bias|            {b1:.3f} -> {_bias(kp):.3f}   (the bias SQUARES each round: {b1**2:.3f})\n")

    # honest extrapolation
    L=32
    print(f"  To enumerate candidates with one FFT of size 2^{L}, the 256-bit multipliers")
    print(f"  must be reduced by {256-L} bits. Each round removes ~log2(M) bits and squares")
    print(f"  the bias, so the bias decays DOUBLE-exponentially in the round count:")
    for Me in (24, 30):
        rounds=math.ceil((256-L)/Me)
        print(f"    M = 2^{Me}/round -> ~{rounds} rounds -> surviving |bias| ~ {b1**(2**rounds):.1e}")
    print("  That collapse is why a 1-bit secp256k1 break is a research-scale computation")
    print("  (~2^30-2^40 signatures + multi-collision reduction): Aranha, Novaes, Takahashi,")
    print("  Tibouchi, Yarom, 'LadderLeak', ACM CCS 2020 - report reference [10].")
    print("  The FFT math is identical to PART 1; only the signature budget changes.")
    print("="*72)

if __name__ == "__main__":
    part1()
    part2()
