import sys, time, json
sys.path.insert(0, "/root/pinp/lab")
from rfc6979lab import corpus, circuit, consolidation as C

rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
t0 = time.time()
meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True, low_s=True,
                               core="libsecp", rounds=rounds)
inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                            pin_full=False, m=m, tail=True, counter_bits=5,
                            pin_counter=False)
cnf = inst["cnf"]
d_vars = set(l - 1 for l in inst["d_lits"])
print(f"build {time.time()-t0:.1f}s clauses={len(cnf.clauses)}", flush=True)

# last-use order
last = {}
scopes = []
for idx, cl in enumerate(cnf.clauses):
    scope = tuple(abs(l) - 1 for l in cl)
    sign = tuple(l > 0 for l in cl)
    scopes.append((scope, sign))
    for v in scope:
        last[v] = idx
internal = sorted((v for v in last if v not in d_vars), key=lambda v: last[v])
print(f"internal vars to eliminate: {len(internal)}", flush=True)

store = C.RelationStore()
entries = {}
buckets = {}
counter = 0
for scope, sign in scopes:
    def _p(a, scope=scope, sign=sign):
        for v, s in zip(scope, sign):
            if bool(a[v]) == s:
                return True
        return False
    rel = C.factor_relation(scope, _p)
    rid = store.intern(rel)
    entries[counter] = (rid, rel)
    for v in scope:
        buckets.setdefault(v, []).append(counter)
    counter += 1

max_w = 0
t1 = time.time()
N = len(internal)
for step, var in enumerate(internal):
    bucket = buckets.get(var)
    if not bucket:
        continue
    idxs = [e for e in bucket if e in entries]
    if not idxs:
        continue
    combined = C.and_many(entries[e][1] for e in idxs)
    out = C.exists_relation(combined, var)
    out_id = store.intern(out)
    if out.arity > max_w:
        max_w = out.arity
    for e in idxs:
        del entries[e]
    entries[counter] = (out_id, out)
    for v in out.scope:
        buckets.setdefault(v, []).append(counter)
    counter += 1
    if step % max(1, N // 20) == 0 or out.arity > 40:
        print(f"step {step}/{N} var={var} out_arity={out.arity} MAX={max_w} "
              f"active={len(entries)} t={time.time()-t1:.1f}s", flush=True)
    if out.arity > 60:
        print(f"STOP: width exceeded 60 at step {step} (out_arity={out.arity})", flush=True)
        break

final = [rel for _, rel in entries.values()]
fscope = sorted({v for rel in final for v in rel.scope})
surv = [v for v in fscope if v in d_vars]
other = [v for v in fscope if v not in d_vars]
print(f"RESULT r={rounds} m={m} MAX_WIDTH={max_w} final={len(fscope)} d={len(surv)} o={len(other)} totaltime={time.time()-t0:.1f}s", flush=True)
