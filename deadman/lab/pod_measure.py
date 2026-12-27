"""Pod measurement: bucket-elimination (sweep) width of the m-signature shared-d
circuit, using the LAST-USE order (the Lean sweep order). Reports MAX_WIDTH and
the surviving scope. Runs the real corpus z-values AND synthetic, several m, in
parallel via multiprocessing.

The width is the number that decides runnable recovery:
  - if it stays near 256 -> state is d, tables are 2^256 (poly in a 2^20 circuit
    but not runnable),
  - if it drops well below 256 as m grows -> over-determined same-d shrinks the
    live set -> runnable.
"""
import sys, time, json, os
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rfc6979lab import corpus, circuit, consolidation as C


def factors_from_cnf(cnf):
    out = []
    for clause in cnf.clauses:
        scope = tuple(abs(l) - 1 for l in clause)
        sign = tuple(l > 0 for l in clause)
        out.append((scope, sign))
    return out


def last_use_order(factors_scopes, boundary):
    last = {}
    for idx, scope in enumerate(factors_scopes):
        for v in scope:
            last[v] = idx
    internal = [v for v in last if v not in boundary]
    internal.sort(key=lambda v: last[v])
    return internal


def measure_cfg(args):
    tag, rounds, m, real = args
    t0 = time.time()
    if real:
        rows = []
        with open("/root/pinp/corpus/sample.jsonl") as f:
            for line in f:
                o = json.loads(line)
                rows.append((int(o["r"]), int(o["s"]), int(o["z"])))
                if len(rows) >= m:
                    break
        d = 0x1234567890ABCDEF * 0x9E3779B97F4A7C15 % 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
        pub = [{"r": r, "s": s, "z": z} for (r, s, z) in rows]
        meta = {"d": d}
        truth = None
    else:
        meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=True,
                                       low_s=True, core="libsecp", rounds=rounds)
    inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                                pin_full=False, m=m, tail=True, counter_bits=5,
                                pin_counter=False)
    cnf = inst["cnf"]
    d_vars = set(l - 1 for l in inst["d_lits"])
    t_build = time.time() - t0
    fscopes = factors_from_cnf(cnf)
    nvars = max(abs(l) for cl in cnf.clauses for l in cl)
    order = last_use_order([s for s, _ in fscopes], d_vars)
    t1 = time.time()
    store = C.RelationStore()
    entries = {}
    buckets = {}
    counter = 0
    for scope, sign in fscopes:
        def _p(assign, scope=scope, sign=sign):
            for v, s in zip(scope, sign):
                if bool(assign[v]) == s:
                    return True
            return False
        rel = C.factor_relation(scope, _p)
        rid = store.intern(rel)
        entries[counter] = (rid, rel)
        for v in scope:
            buckets.setdefault(v, []).append(counter)
        counter += 1
    max_w = max((rel.arity for _, rel in entries.values()), default=0)
    for var in order:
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
    t_elim = time.time() - t1
    final = [rel for _, rel in entries.values()]
    fscope = sorted({v for rel in final for v in rel.scope})
    surv = [v for v in fscope if v in d_vars]
    other = [v for v in fscope if v not in d_vars]
    print(f"[{tag}] rounds={rounds} m={m} {'REAL' if real else 'synth'} "
          f"nclauses={len(cnf.clauses)} vars={nvars} "
          f"MAX_WIDTH={max_w} final={len(fscope)}(d={len(surv)},o={len(other)}) "
          f"build={t_build:.1f}s elim={t_elim:.1f}s", flush=True)
    return dict(tag=tag, rounds=rounds, m=m, real=real, max_w=max_w,
                final=len(fscope), d_bits=len(surv), other=len(other),
                nclauses=len(cnf.clauses), build=t_build, elim=t_elim)


if __name__ == "__main__":
    cfgs = []
    for rounds in (9, 64):
        for m in (1, 2, 4):
            cfgs.append((f"synth_r{rounds}_m{m}", rounds, m, False))
    # real corpus signature set (z differ); rounds is the model round count
    for rounds in (9, 64):
        for m in (1, 2, 4):
            cfgs.append((f"real_r{rounds}_m{m}", rounds, m, True))
    with Pool(min(len(cfgs), 12)) as pool:
        results = pool.map(measure_cfg, cfgs)
    with open("/root/pinp/width_results.json", "w") as f:
        json.dump(results, f, indent=1)
    print("DONE", flush=True)
