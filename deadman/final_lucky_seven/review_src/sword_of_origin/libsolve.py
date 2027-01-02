import sys,time
sys.path.insert(0,"/root/pinp/lab")
from rfc6979lab import corpus, circuit, consolidation as C
rounds,m=9,1
meta,pub,truth=corpus.make(seed=0,m=m,mask_bits=0,grind=True,low_s=True,core="libsecp",rounds=rounds)
inst=circuit.build_signed(meta,pub,truth,core="libsecp",rounds=rounds,pin_full=False,m=m,tail=True,counter_bits=5,pin_counter=False)
cnf=inst["cnf"]
nv=max(abs(l) for cl in cnf.clauses for l in cl)
t=time.time()
try:
    res=C.solve_cnf(nv,[list(cl) for cl in cnf.clauses],verify=False)
    sw=res.step_widths
    print("SAT",res.sat,"maxwidth",res.width,"maxstep",(max(sw) if sw else 0),"nsteps",len(sw),"t",round(time.time()-t,1),flush=True)
    print("width_hist_pct:",{ "p50":sorted(sw)[len(sw)//2] if sw else 0,"p99":sorted(sw)[int(len(sw)*0.99)] if sw else 0,"max":max(sw) if sw else 0},flush=True)
except Exception as e:
    import traceback; traceback.print_exc()
