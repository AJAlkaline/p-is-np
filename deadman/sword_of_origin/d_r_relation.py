import sys
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import corpus, crypto
from rfc6979lab.sha256_cnf import nonce_bytes_py, counter_extra32
N=crypto.N

def truncate_k(d, zbytes, rounds):
    b=nonce_bytes_py(d, zbytes, core="rfc6979", rounds=rounds)
    return int.from_bytes(b,"big") % N

# full-round planted signature, core rfc6979 (no extra), same d
meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=False, low_s=True, core="rfc6979", rounds=64)
d_true=int(meta["d"],16); row=public[0]
r=int(row["r"],16); s=int(row["s"],16); z=int(row["z"],16)
zbytes=z.to_bytes(32,"big")
Ainv=lambda k: (pow(r,-1,N)*(s*k - z))%N
print("d_true", hex(d_true), flush=True)
for t in (2,4,8):
    # find visible bits by flipping bit j of d=0 (or d_true) and comparing truncated nonce
    base=truncate_k(0,zbytes,t)
    vis=[]
    for j in range(256):
        k=truncate_k(1<<j,zbytes,t)
        if k!=base: vis.append(j)
    # for each visible assignment produce candidate d via affine inverse, check consistency
    sols=[]
    for mask in range(1<<len(vis)):
        dv=0
        for idx,j in enumerate(vis):
            if (mask>>idx)&1: dv|=1<<j
        k=truncate_k(dv,zbytes,t)
        dc=Ainv(k)
        # visible bits of dc must equal dv's visible assignment
        if all(((dc>>j)&1)==((dv>>j)&1) for j in vis):
            sols.append((dv,dc))
    print(f"t={t} visible_bits={len(vis)} sols={len(sols)} match_true={any(dc==d_true for _,dc in sols)}", flush=True)
    if sols:
        dc=sols[0][1]
        print(f"   d_sol={dc:064x} hd(d_sol,d_true)={bin(dc^d_true).count('1')}")
        # compare visible bits of d_sol vs d_true
        vbits_true=[(d_true>>j)&1 for j in vis]
        vbits_sol=[(dc>>j)&1 for j in vis]
        print("   visible true",vbits_true[:12],"..." if len(vbits_true)>12 else "", "sol",vbits_sol[:12], "same_visible",vbits_true==vbits_sol)
# now a signer truncated at t=8: its d_true should be recovered by rung 8
meta8,pub8,tr8=corpus.make(seed=0,m=1,mask_bits=0,grind=False,low_s=True,core="rfc6979",rounds=8)
d8=int(meta8["d"],16); row8=pub8[0]; r8=int(row8["r"],16); s8=int(row8["s"],16); z8=int(row8["z"],16)
# same d if seed same? corpus.make d depends only seed => yes d8==d_true
print("truncated signer r=8 same d as full?", d8==d_true, flush=True)
# solve rung 8 for the truncated signature
z8b=z8.to_bytes(32,"big"); Ainv8=lambda k: (pow(r8,-1,N)*(s8*k - z8))%N
base=truncate_k(0,z8b,8); vis=[j for j in range(256) if truncate_k(1<<j,z8b,8)!=base]
sols=[]
for mask in range(1<<len(vis)):
    dv=0
    for idx,j in enumerate(vis):
        if (mask>>idx)&1: dv|=1<<j
    k=truncate_k(dv,z8b,8); dc=Ainv8(k)
    if all(((dc>>j)&1)==((dv>>j)&1) for j in vis): sols.append(dc)
print("r=8 truncated signature sols",len(sols),"match_true",d8 in sols, flush=True)
