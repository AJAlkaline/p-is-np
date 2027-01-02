"""Measure the TRUE sweep / bucket-elimination width of the m-signature shared-d
circuit, using the Lean's own order: eliminate each variable at its LAST
appearance (the prefix-sweep order), keeping the 256 d-bits as boundary.

This is O(clauses * width) not O(V^2), so it runs. It reports:
  - MAX_WIDTH: max scope of any intermediate factor (= the sweep/elimination
    width the consolidation solver pays; compare to Lean's 256 affine / 8
    truncated / 1723 natural-gate / 779 popcount numbers)
  - final_scope: should be a subset of the d-bits (the affine tail: state=d)
"""
import sys, time
sys.path.insert(0, ".")
from rfc6979lab import corpus, circuit, consolidation as C


def factors_from_cnf(cnf):
    factors = []
    for clause in cnf.clauses:
        scope = tuple(abs(l) - 1 for l in clause)
        sign = tuple(l > 0 for l in clause)
        factors.append((scope, C.factor_relation(scope, _mkpred(scope, sign))))
    return factors


def _mkpred(scope, sign):
    def pred(assign):
        for v, s in zip(scope, sign):
            if bool(assign[v]) == s:
                return True
        return False
    return pred


def last_use_order(factors, boundary):
    """Order = variables by their LAST occurrence, internal vars only.
    Eliminating in last-occurrence order keeps widths near the sweep boundary."""
    last = {}
    for idx, (scope, _rel) in enumerate(factors):
        for v in scope:
            last[v] = idx
    internal = [v for v in last if v not in boundary]
    internal.sort(key=lambda v: last[v])
    return internal


def measure(rounds, m, grind=True, pin_counter=False):
    t0 = time.time()
    meta, pub, truth = corpus.make(seed=0, m=m, mask_bits=0, grind=grind,
                                   low_s=True, core="libsecp", rounds=rounds)
    inst = circuit.build_signed(meta, pub, truth, core="libsecp", rounds=rounds,
                                pin_full=False, m=m, tail=True, counter_bits=5,
                                pin_counter=pin_counter)
    cnf = inst["cnf"]
    d_vars = set(l - 1 for l in inst["d_lits"])
    factors = factors_from_cnf(cnf)
    nvars = max(abs(l) for cl in cnf.clauses for l in cl)
    t_build = time.time() - t0

    order = last_use_order(factors, d_vars)
    t1 = time.time()
    store = C.RelationStore()
    entries = {}
    buckets = {}
    counter = 0
    for scope, rel in factors:
        rid = store.intern(rel)
        entries[counter] = (rid, rel)
        for v in scope:
            buckets.setdefault(v, []).append(counter)
        counter += 1
    max_w = max((rel.arity for _, rel in entries.values()), default=0)
    width_at = {}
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
    final_scope = sorted({v for rel in final for v in rel.scope})
    surv = [v for v in final_scope if v in d_vars]
    other = [v for v in final_scope if v not in d_vars]
    print(f"rounds={rounds:2d} m={m:2d} nvars={nvars:8d} nclauses={len(cnf.clauses):8d} "
          f"MAX_WIDTH={max_w:4d} final={len(final_scope):3d}(d={len(surv)},o={len(other)}) "
          f"build={t_build:5.1f}s elim={t_elim:5.1f}s", flush=True)
    return max_w, final_scope


if __name__ == "__main__":
    for rounds in (9, 16, 64):
        for m in (1, 2):
            try:
                measure(rounds, m)
            except Exception as e:
                print(f"r={rounds} m={m} FAIL {type(e).__name__}: {e}", flush=True)
