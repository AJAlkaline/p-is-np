import sys,time
sys.path.insert(0,r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
import random
random.seed(1)
d=random.randrange(1,2**256); z=random.randrange(1,2**256)
for rounds in [9,16,32,64]:
    c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=rounds,pin_d=False,m=1)
    cnf=c["cnf"]; nv=max((abs(l) for cl in cnf.clauses for l in cl),default=0)
    # minimal #clauses for this rounds
    print(f"rounds={rounds}: vars={nv} clauses={len(cnf.clauses)}",flush=True)
