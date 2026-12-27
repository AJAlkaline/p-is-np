import time,random
N=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
P=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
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
        if k&1:R=add(R,Pt)
        Pt=add(Pt,Pt);k>>=1
    return R
t=time.time()
for _ in range(50): mul(random.randrange(1,N))
print("50 EC muls: %.3fs -> %.1f us each"%(time.time()-t,(time.time()-t)/50*1e6))
