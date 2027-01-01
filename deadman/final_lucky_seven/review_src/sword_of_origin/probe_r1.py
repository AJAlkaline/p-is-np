import sys, time, random
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
import circuit
random.seed(1); d=random.randrange(1,2**256); z=random.randrange(1,2**256)
for r in (1,2):
    t=time.time(); c=circuit.build({"d":d},[{"z":z}],[{}],core="rfc6979",rounds=r,pin_d=False,m=1)
    print("r",r,"vars",c["cnf"].n,"clauses",len(c["cnf"].clauses),"t %.1f"%(time.time()-t), flush=True)
