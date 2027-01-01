import sys,time
sys.path.insert(0,"/root/pinp/lab")
from collections import defaultdict
from rfc6979lab import corpus, circuit, consolidation as C
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
# build relations, eliminate all non-d via min-degree, cap scope at 22 (so tables small), report
# sparsity of relations touching d at the end.
rels=[]; var2rel=defaultdict(set)
for cl in cnf.clauses:
    vs=tuple(abs(l)-1 for l in cl); pos=tuple(l>0 for l in cl)
    order=tuple(sorted(vs)); idx={v:i for i,v in enumerate(order)}
    lits=[(idx[v],p) for v,p in zip(vs,pos)]; tbl=0
    for a in range(1<<len(order)):
        for i,p in lits:
            if ((a>>i)&1)==(1 if p else 0): tbl|=1<<a; break
    ri=len(rels); rels.append([order,tbl]); 
    for v in order: var2rel[v].add(ri)
alive=[True]*len(rels)
import heapq
deg={v:len(var2rel[v]) for v in var2rel}
heap=[(deg[v],v) for v in var2rel if v not in D]; heapq.heapify(heap)
t1=time.time(); CAP=22; elim=0; maxscope=0
while heap:
    d,v=heapq.heappop(heap)
    if v in D or v not in var2rel: continue
    if d!=len(var2rel[v]): heapq.heappush(heap,(len(var2rel[v]),v)); continue
    ris=[r for r in var2rel[v] if alive[r]]
    sc=set()
    for r in ris: sc.update(rels[r][0])
    sc.discard(v)
    if len(sc)>CAP:
        heapq.heappush(heap,(d+10**7,v)); 
        if heap[0][0]>10**7: break
        continue
    order=tuple(sorted(sc|{v})); idx={u:i for i,u in enumerate(order)}
    comb=(1<<(1<<len(order)))-1
    for r in ris:
        ro,rt=rels[r]; rp=[idx[u] for u in ro]; nc=0
        for a in range(1<<len(order)):
            ai=0
            for j,p in enumerate(rp): ai|=((a>>p)&1)<<j
            if (rt>>ai)&1: nc|=1<<a
        comb&=nc
        if comb==0: break
    oo=tuple(sorted(sc)); op=[idx[u] for u in oo]; vb=1<<idx[v]; tbl=0
    for a in range(1<<len(order)):
        if not((comb>>a)&1): continue
        oa=0
        for j,p in enumerate(op): oa|=((a>>p)&1)<<j
        tbl|=1<<oa
    ni=len(rels); rels.append([oo,tbl]); alive.append(True)
    if len(oo)>maxscope: maxscope=len(oo)
    for r in ris:
        alive[r]=False
        for u in rels[r][0]: var2rel[u].discard(r)
    for u in oo: var2rel[u].add(ni)
    var2rel.pop(v,None); elim+=1
    for u in oo:
        if u not in D: heapq.heappush(heap,(len(var2rel[u]),u))
    if time.time()-t1>150: print("TIMEOUT",elim,maxscope,flush=True); break
# final relations touching d: report sparsity
nd=0; tot_pop=0; tot_bits=0; maxr=0
for ri in range(len(rels)):
    if alive[ri]:
        sc=set(rels[ri][0])
        if sc&D:
            nd+=1; w=len(rels[ri][0]); pop=bin(rels[ri][1]).count("1"); tot_pop+=pop; tot_bits+= (1<<w); maxr=max(maxr,w)
print(f"elim={elim} MAXSCOPE={maxscope} d-touching-rels={nd} max_w={maxr} total_sat_frac={tot_pop}/{tot_bits} = {tot_pop/max(1,tot_bits):.3e}",flush=True)
