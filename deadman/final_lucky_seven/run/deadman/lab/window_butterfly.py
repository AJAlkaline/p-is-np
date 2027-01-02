"""Decide WHICH KIND of bijection the 248-bit window map is.

window (d[0:30], 248 bits) -> after-B1 state (256 bits), with B0 fixed.
A bijection. Two cases:
  (A) 'solvable bijection': a window bit change affects a LOCALIZED set of
      after-B1 bits (triangular-ish), so substitution/backtracking solves it.
  (B) 'one-way permutation': each window bit avalanches the whole state
      (~half bits flip), so inverting it is as hard as inverting SHA (the wall).

Measure: for each early window byte (and a few), flip one bit, count how many
of the 256 after-B1 bits change, and whether the change is concentrated in a
contiguous region (structure) or spread (avalanche). Also test ROUND-WISE:
how many rounds before the window bit reaches all 256 state bits.
"""
import hashlib, hmac
M32=0xFFFFFFFF
K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]
IV=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]
def rotr(x,n): return ((x>>n)|(x<<(32-n)))&M32

def blocks_for(d32,z32,adata=bytes(32)):
    K0=bytes(32);V0=b"\x01"*32
    K1=hmac.new(K0,V0+b"\x00"+d32+z32+adata,hashlib.sha256).digest()
    V1=hmac.new(K1,V0,hashlib.sha256).digest()
    K2=hmac.new(K1,V1+b"\x01"+d32+z32+adata,hashlib.sha256).digest()
    V2=hmac.new(K2,V1,hashlib.sha256).digest()
    msg=b"\x36"*32+K2+V2+b"\x00"+d32+z32+adata
    tail=msg[192:]+b"\x80"+bytes((56-(193%64))%64)+((193*8).to_bytes(8,"big"))
    return [msg[0:64],msg[64:128],msg[128:192],tail]

def words(b): return [int.from_bytes(b[i:i+4],"big") for i in range(0,64,4)]

def compress_rounds(state,w,nrounds=64):
    a,b,c,d,e,f,g,h=state; w=list(w)
    for i in range(nrounds):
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
    return [a,b,c,d,e,f,g,h]

import random
random.seed(7)
d=random.randrange(1,1<<256); z=random.randrange(1,1<<256)
d32=d.to_bytes(32,"big"); z32=z.to_bytes(32,"big")
bs=blocks_for(d32,z32)
stB0=compress_rounds(IV,words(bs[0]),64)  # after B0
def after_B1(dbytes):
    bs=blocks_for(dbytes,z32)
    s=compress_rounds(IV,words(bs[0]),64)
    return compress_rounds(s,words(bs[1]),64)

base=after_B1(d32)
def diffbits(a,b): return bin((a ^ b)).count("1")
def state_bits(st): return (st[0]<<(7*32))| 0  # not simple; instead concat
def flat(st): return int.from_bytes(b"".join(x.to_bytes(4,"big") for x in st),"big")

print("=== Which butterfly: window-bit sensitivity of after-B1 (full 64 rounds of B1) ===")
print("window bits = d[0..247] live in B1 bytes 33..63 (abs 97..127). B1 word index:")
# d starts at abs byte 97 = B1 byte 33. B1 words 0..15 -> B1 byte 4w..4w+3.
# B1 byte 33 -> word 8 (bytes 32-35), pos; so window occupies B1 words 8..15.
print("Test: flip one bit at several window positions, count after-B1 bits changed")
b0=flat(base)
for wbit in [0, 64, 130, 200, 247]:
    db=bytearray(d32); byte=wbit//8; bit=wbit%8; db[byte]^=(1<<(7-bit))
    a1=flat(after_B1(bytes(db)))
    print(f"  window bit {wbit:3d} (d byte {byte}): {diffbits(b0,a1):3d}/256 after-B1 bits flip")

print("\n=== Round-by-round: when does a window bit reach all 256 bits? (B1 only) ===")
for wbit in [130, 8]:
    db=bytearray(d32); byte=wbit//8; bit=wbit%8; db[byte]^=(1<<(7-bit))
    bsb=blocks_for(bytes(db),z32)
    print(f" window bit {wbit}:")
    for nr in [1,2,4,8,16,32,63,64]:
        s0=compress_rounds(IV,words(bs[0]),64); s1=compress_rounds(IV,words(bsb[0]),64)
        e0=compress_rounds(s0,words(bs[1]),nr); e1=compress_rounds(s1,words(bsb[1]),nr)
        print(f"   rounds={nr:2d}: {diffbits(flat(e0),flat(e1)):3d}/256 bits differ")
