import sys, json
sys.path.insert(0,"/root/pinp/lab")
from rfc6979lab import corpus, circuit
from collections import defaultdict
import statistics
for rounds,m in [(9,1),(9,2),(64,1)]:
    meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
    inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
    cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
    deg=defaultdict(int)
    for cl in cnf.clauses:
        for l in cl: deg[abs(l)-1]+=1
    dv=[deg[v] for v in D if v in deg]
    print(f"r={rounds} m={m} nclauses={len(cnf.clauses)} vars={len(deg)} "
          f"d-bit-degree min/med/max={min(dv)}/{int(statistics.median(dv))}/{max(dv)} "
          f"max-var-degree={max(deg.values())}", flush=True)
