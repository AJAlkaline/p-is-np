import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
t=time.time()
c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=16,pin_d=False,m=1)
cl=c["cnf"].clauses; nv=c["cnf"].n
units=sum(1 for cl_ in cl if len(cl_)==1)
pos=set(); neg=set()
for cl_ in cl:
    for l in cl_:
        (pos if l>0 else neg).add(abs(l))
pure=len((pos-neg)|(neg-pos))
print(f"r16 unsigned: vars={nv} clauses={len(cl)} units={units} pure_vars={pure} t={time.time()-t:.1f}s")
