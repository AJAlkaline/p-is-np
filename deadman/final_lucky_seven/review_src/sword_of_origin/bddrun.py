import sys,time
sys.path.insert(0,"/root/pinp/lab")
from rfc6979lab import corpus, circuit, consolidation as C, bdd
for rounds in (9,):
    meta,pub,truth=corpus.make(seed=0,m=1,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
    inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=1,tail=True,counter_bits=5,pin_counter=False)
    cnf=inst["cnf"]; nv=max(abs(l) for cl in cnf.clauses for l in cl)
    t=time.time()
    try:
        res=bdd.solve_bdd_cnf(nv,[list(cl) for cl in cnf.clauses],verify=False)
        print(f"r={rounds} SAT={res.sat} BDD_nodes={getattr(res,'width',None)} t={time.time()-t:.1f}s",flush=True)
        # res may carry trace; node_count via trace manager not exposed; width field?
        print("fields", [a for a in dir(res) if not a.startswith('_')],flush=True)
    except Exception as e:
        import traceback;traceback.print_exc()
