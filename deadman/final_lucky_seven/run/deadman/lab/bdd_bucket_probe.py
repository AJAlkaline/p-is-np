"""BDD bucket elimination probe (inspired by proof_attempt_20261227/).

Combines the sweep's bucket elimination order (sweep_sat order heuristics) with
the ROBDD residual representation (lab/rfc6979lab/bdd.py, the same manager
Kimi's ResidualPrefixOracle uses).  A separate BDD factor per bucket avoids the
monolithic root = AND(all clauses) which blows up in ResidualPrefixOracle.

Measures manager node counts and solves three reference instances:
  1. Kimi's all-positive triple clique family (structural width n-1, SAT).
  2. ecdsa_ladder b=8 M=1 (truth-table value width 40 -> 2^41-bit table;
     does the ROBDD compress it?).
  3. rfc6979 conv-A nonce circuit rounds=1 (25k vars) -- capped to show
     whether the BDD scales to the hash chain.
"""
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "rfc6979lab"))
sys.path.insert(0, os.path.dirname(HERE))                 # deadman
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))  # workspace_backup
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\stage3")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "skeleton_key"))

import sweep_sat as S                     # noqa: E402
from rfc6979lab.bdd import BDDManager     # noqa: E402


def bdd_bucket_solve(n, clauses, order, cap=None, label=""):
    """Exact bucket elimination with ROBDD residuals.

    clauses: iterable of DIMACS 1-based literal tuples.
    order: 0-based variable order covering every relevant var.
    Returns dict(sat, model, nodes, steps, capped, seconds).
    """
    t0 = time.perf_counter()
    order = list(order)
    seen = set(order)
    order += [v for v in range(n) if v not in seen]
    manager = BDDManager(order)
    factors = {}
    occ = {}
    nid = 0
    for cl in clauses:
        r = manager.from_clause(cl)
        sc = tuple(sorted({abs(lit) - 1 for lit in cl}))
        factors[nid] = (r, sc)
        for v in sc:
            occ.setdefault(v, set()).add(nid)
        nid += 1
    steps = []
    capped = False
    for step, v in enumerate(order):
        fids = [f for f in occ.pop(v, ()) if f in factors]
        if not fids:
            continue
        root = 1
        for f in fids:
            root = manager.and_(root, factors[f][0])
        out = manager.exists_var(root, v)
        steps.append((v, root))
        for f in fids:
            del factors[f]
        sc = tuple(sorted(manager.support_vars(out)))
        factors[nid] = (out, sc)
        for u in sc:
            occ.setdefault(u, set()).add(nid)
        nid += 1
        if cap is not None and manager.node_count > cap:
            capped = True
            break
    elapsed = time.perf_counter() - t0
    if capped:
        return dict(sat=None, model=None, nodes=manager.node_count,
                    steps=step, capped=True, seconds=elapsed)
    consts = [r for r, sc in factors.values() if not sc]
    sat = all(r != 0 for r in consts)
    if not sat:
        return dict(sat=False, model=None, nodes=manager.node_count,
                    steps=len(steps), capped=False, seconds=elapsed)
    assign = {}
    for v, root in reversed(steps):
        assign[v] = False
        if not manager.evaluate(root, assign):
            assign[v] = True
    model = [bool(assign.get(v, False)) for v in range(n)]
    return dict(sat=True, model=model, nodes=manager.node_count,
                steps=len(steps), capped=False, seconds=elapsed)


def _lastuse(clauses, n):
    rows = [[(abs(l) - 1, l > 0) for l in cl] for cl in clauses]
    scopes = [tuple(sorted({v for v, _s in cl})) for cl in rows]
    order = S._lastuse_order(rows, scopes, n)
    seen = set(order)
    return order + [v for v in range(n) if v not in seen]


def _clique(n):
    clauses = []
    for i in range(n):
        for j in range(i + 1, n):
            for k in range(j + 1, n):
                clauses.append((i + 1, j + 1, k + 1))
    return clauses


def _ladder_b8_m1():
    import ecdsa_ladder as L
    L.M_SIGS = 1
    inst = L.gen_instance(8)
    cnf, _dv = L.build(8, 1.0, inst)
    clauses = [tuple((v + 1) if s else -(v + 1) for v, s in cl)
               for cl in cnf.cls]
    return cnf.nv, clauses, inst


def main():
    print("== 1. Kimi clique family (n=16, structural width 15) ==")
    n = 16
    cl = _clique(n)
    res = bdd_bucket_solve(n, cl, list(range(n)))
    model = res["model"]
    ok = model is not None and all(
        any(model[abs(l) - 1] == (l > 0) for l in clause) for clause in cl)
    print(f"sat={res['sat']} clauses_ok={ok} nodes={res['nodes']} "
          f"steps={res['steps']} t={res['seconds']:.3f}s", flush=True)

    print("== 2. ecdsa_ladder b=8 M=1 (table value-width 40) ==")
    n, cl, inst = _ladder_b8_m1()
    res = bdd_bucket_solve(n, cl, _lastuse(cl, n))
    model = res["model"]
    d_hat = sum((1 << j) for j in range(8) if model and model[j])
    print(f"sat={res['sat']} d_match={d_hat == inst[3]} nodes={res['nodes']} "
          f"steps={res['steps']} t={res['seconds']:.1f}s", flush=True)

    print("== 3. rfc6979 conv-A nonce circuit rounds=1 (25k vars), cap 3M ==")
    import circuit
    random.seed(1)
    d = random.randrange(1, 2 ** 256)
    z = random.randrange(1, 2 ** 256)
    c = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979",
                      rounds=1, pin_d=False, m=1)
    n = c["cnf"].n
    cl = [tuple(x) for x in c["cnf"].clauses]
    res = bdd_bucket_solve(n, cl, _lastuse(cl, n), cap=3_000_000)
    print(f"capped={res['capped']} nodes={res['nodes']} "
          f"steps={res['steps']}/{n} t={res['seconds']:.1f}s", flush=True)


if __name__ == "__main__":
    main()
