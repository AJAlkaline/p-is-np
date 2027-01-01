import sys,time
sys.path.insert(0,"/root/pinp/lab")
from collections import defaultdict
from rfc6979lab import corpus, circuit
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]; D=set(l-1 for l in inst["d_lits"])
# For each clause, which d-bits does it touch?
dbits_per_clause=[frozenset(v for v in (abs(l)-1 for l in cl) if v in D) for cl in cnf.clauses]
maxd=max((len(s) for s in dbits_per_clause),default=0)
touch=defaultdict(int)
for s in dbits_per_clause:
    for v in s: touch[v]+=1
# do any single clause reference >1 d-bit? (if all clauses have <=1 d-bit, d-bits never directly interact -> independent at clause level, coupled only via arithmetic carries)
multi=sum(1 for s in dbits_per_clause if len(s)>=2)
print("clauses",len(cnf.clauses),"max d-bits/clause",maxd,"clauses with >=2 d-bits",multi,flush=True)
print("d-bits ever touched:",len(touch),"of",len(D),flush=True)
