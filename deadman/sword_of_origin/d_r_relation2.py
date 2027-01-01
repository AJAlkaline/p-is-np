import sys
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab")
from rfc6979lab import corpus, crypto
from rfc6979lab.sha256_cnf import nonce_bytes_py
N=crypto.N
def tk(d,zb,rounds): return int.from_bytes(nonce_bytes_py(d,zb,core="rfc6979",rounds=rounds),"big")%N
def rung_solutions(r,s,z,t):
    zb=z.to_bytes(32,"big"); base=tk(0,zb,t)
    vis=[j for j in range(256) if tk(1<<j,zb,t)!=base]
    Ainv=lambda k:(pow(r,-1,N)*(s*k-z))%N
    sols=[]
    for mask in range(1<<len(vis)):
        dv=0
        for idx,j in enumerate(vis):
            if (mask>>idx)&1: dv|=1<<j
        k=tk(dv,zb,t)
        for cand_k in (k, (-k)%N):
            dc=Ainv(cand_k)
            if all(((dc>>j)&1)==((dv>>j)&1) for j in vis):
                sols.append((vis,dc))
    # dedup
    vis=sols[0][0] if sols else vis
    ds=sorted({dc for _,dc in sols})
    return vis,ds

meta,public,truth=corpus.make(seed=0,m=1,mask_bits=0,grind=False,low_s=True,core="rfc6979",rounds=64)
d_true=int(meta["d"],16); row=public[0]
r,s,z=int(row["r"],16),int(row["s"],16),int(row["z"],16)
print("d_true",f"{d_true:064x}")
for t in (2,4,8):
    vis,ds=rung_solutions(r,s,z,t)
    print(f"FULL signature t={t}: visible={len(vis)} sols={len(ds)} true_in={d_true in ds}")
    for dc in ds[:3]:
        print(f"   d_sol={dc:064x} hd_true={bin(dc^d_true).count('1')} same_vis={all(((dc>>j)&1)==((d_true>>j)&1) for j in vis)}")
meta8,pub8,tr8=corpus.make(seed=0,m=1,mask_bits=0,grind=False,low_s=True,core="rfc6979",rounds=8)
d8=int(meta8["d"],16); row8=pub8[0]
r8,s8,z8=int(row8["r"],16),int(row8["s"],16),int(row8["z"],16)
vis,ds=rung_solutions(r8,s8,z8,8)
print(f"TRUNCATED r=8 signature: sols={len(ds)} true_in={d8 in ds} d_equals_full={d8==d_true}")
