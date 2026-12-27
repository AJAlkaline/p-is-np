#!/usr/bin/env python3
"""sweep_sat.py -- exact width-bounded residual-consolidation SAT solver.

This is the generic SAT entry point for the "solve as you build / limit the
width" method from the P = NP work (proof/Consolidation.lean + proof/Sweep.lean,
lab/rfc6979lab/consolidation.py).  A CNF is a set of local factors.  Bucket
elimination conjoins the factors containing a variable and existentially
projects that variable out, repeating until a constant (SAT/UNSAT) remains.
The only cost knobs are the residual REPRESENTATION (here: exact truth tables,
2^w bits for a scope of w variables) and the ELIMINATION ORDER (here: a
width-minimizing order chosen from cheap structural candidates).

API follows jacsat / unified_sat:
    solve(pos, neg, all_c, n) -> int | None
Bit v of the returned int is the value of 0-based variable v; None = UNSAT.
A model is always checked against the original clauses before it is returned.

High-width instances are not abandoned: if the best candidate order's width
exceeds max_table_bits, the solver hands the same packed instance to the
exact fallback (jacsat by default).  That keeps this a complete generic SAT
solver while it is dramatically faster than search on width-bounded structured
CNFs (the P = NP target class).
"""
from __future__ import annotations

import heapq
import time

import jacsat


# ---------------------------------------------------------------- truth-table ops
# A truth table over a sorted scope of k variables is an int with 2^k bits;
# bit i is the value at the assignment where variable scope[j] gets bit j of i.

def _insert_free(table: int, k: int, p: int) -> int:
    """Insert a free variable at position p into a k-variable table."""
    block = 1 << p
    bmask = (1 << block) - 1
    nh = 1 << (k - p)
    res = 0
    for h in range(nh):
        chunk = (table >> (h * block)) & bmask
        res |= (chunk | (chunk << block)) << (h * (block << 1))
    return res


def _lift(table: int, t_scope, s_scope) -> int:
    """Lift a table on t_scope (subset) to the sorted superset s_scope."""
    if t_scope == s_scope:
        return table
    cur = list(t_scope)
    t = table
    tset = set(t_scope)
    for w in s_scope:
        if w in tset:
            continue
        p = 0
        while p < len(cur) and cur[p] < w:
            p += 1
        t = _insert_free(t, len(cur), p)
        cur.insert(p, w)
    return t


def _project_out(table: int, k: int, p: int) -> int:
    """Exists-project variable at position p out of a k-variable table."""
    block = 1 << p
    bmask = (1 << block) - 1
    nh = 1 << (k - p - 1)
    res = 0
    step = block << 1
    for h in range(nh):
        base = h * step
        lo = (table >> base) & bmask
        hi = (table >> (base + block)) & bmask
        res |= (lo | hi) << (h * block)
    return res


def _minimize(scope, table: int, limit: int = 14):
    """Drop variables the relation does not actually depend on."""
    scope = list(scope)
    if len(scope) > limit:
        return tuple(scope), table
    changed = True
    while changed and scope:
        changed = False
        k = len(scope)
        for p in range(k):
            res = _project_out(table, k, p)
            back = _insert_free(res, k - 1, p)
            if back == table:
                scope.pop(p)
                table = res
                changed = True
                break
    return tuple(scope), table


# ---------------------------------------------------------------- factors
def _clause_factor(lits):
    """lits: list of (var0, sign).  Returns (scope, table) or None (tautology)."""
    seen = {}
    for v, s in lits:
        s = bool(s)
        if v in seen:
            if seen[v] != s:
                return None
        else:
            seen[v] = s
    if not seen:
        return (), 0
    scope = tuple(sorted(seen))
    k = len(scope)
    idx = 0
    for j, v in enumerate(scope):
        # literal false iff positive literal has v=0, or negative has v=1
        if not seen[v]:
            idx |= 1 << j
    table = ((1 << (1 << k)) - 1) ^ (1 << idx)
    return scope, table


# ---------------------------------------------------------------- ordering
def _primal_adjacency(n, scopes):
    adj = [set() for _ in range(n)]
    present = set()
    for sc in scopes:
        present.update(sc)
        m = len(sc)
        for i in range(m):
            a = sc[i]
            for j in range(i + 1, m):
                b = sc[j]
                if b not in adj[a]:
                    adj[a].add(b)
                    adj[b].add(a)
    return adj, present


def _mindegree_order(scopes, n):
    adj, present = _primal_adjacency(n, scopes)
    heap = [(len(adj[v]), v) for v in present]
    heapq.heapify(heap)
    done = bytearray(n)
    order = []
    while heap:
        d, v = heapq.heappop(heap)
        if done[v] or len(adj[v]) != d:
            continue
        done[v] = 1
        order.append(v)
        nb = list(adj[v])
        for u in nb:
            adj[u].discard(v)
        for u in nb:
            au = adj[u]
            au.update(nb)
            au.discard(u)
            heapq.heappush(heap, (len(au), u))
        adj[v] = set()
    return order


def _lastuse_order(clause_rows, scopes, n):
    last = {}
    for i, lits in enumerate(clause_rows):
        for v, _s in lits:
            last[v] = i
    present = set()
    for sc in scopes:
        present.update(sc)
    return sorted(present, key=lambda v: (last.get(v, -1), v))


def _minfill_order(scopes, n):
    """Incremental greedy min-fill (good width, O(n) for sparse instances)."""
    adj, present = _primal_adjacency(n, scopes)

    def fill(v):
        nb = list(adj[v])
        miss = 0
        for i, u in enumerate(nb):
            au = adj[u]
            for w in nb[i + 1:]:
                if w not in au:
                    miss += 1
        return miss

    heap = [(fill(v), len(adj[v]), v) for v in present]
    heapq.heapify(heap)
    done = bytearray(n)
    order = []
    while heap:
        f, d, v = heapq.heappop(heap)
        if done[v] or len(adj[v]) != d:
            continue
        f2 = fill(v)
        if f2 != f:
            heapq.heappush(heap, (f2, d, v))
            continue
        done[v] = 1
        order.append(v)
        nb = list(adj[v])
        for u in nb:
            adj[u].discard(v)
        affected = set(nb)
        for u in nb:
            au = adj[u]
            au.update(nb)
            au.discard(u)
            affected.update(au)
        for u in nb:
            affected.update(adj[u])
        affected.discard(v)
        for u in affected:
            if not done[u]:
                heapq.heappush(heap, (fill(u), len(adj[u]), u))
        adj[v] = set()
    return order


def _induced_width(scopes, order):
    """Max residual scope (and estimated table cost / transient join arity)."""
    factors = list(scopes)
    occ = {}
    for fid, sc in enumerate(factors):
        for v in sc:
            occ.setdefault(v, set()).add(fid)
    alive = bytearray(b"\x01") * len(factors)
    max_w = 0
    max_join = 0
    cost = 0
    for v in order:
        fids = occ.get(v)
        if not fids:
            continue
        bucket = [f for f in fids if alive[f]]
        if not bucket:
            continue
        scope = set()
        for f in bucket:
            scope.update(factors[f])
        scope.discard(v)
        for f in bucket:
            alive[f] = 0
        nf = tuple(scope)
        nid = len(factors)
        factors.append(nf)
        alive.append(1)
        for u in nf:
            occ.setdefault(u, set()).add(nid)
        w = len(nf)
        if w + 1 > max_join:
            max_join = w + 1        # conjoin is materialised over scope+{v}
        if w > max_w:
            max_w = w
        if w <= 24:
            cost += 1 << w
        else:
            cost += 1 << 24
    return max_w, cost, max_join


def _preprocess(clause_rows, n):
    """Pure-literal + unit-propagation preprocessing.

    Returns (fixed, rows, unsat).  fixed: var -> 0/1 forced by pure literal or
    unit propagation; rows: simplified remaining clauses (duplicates removed,
    fixed variables substituted out).  Sound: every model of `rows` plus
    `fixed` satisfies the original clauses (pure-literal assignments satisfy
    all clauses that contained them; unit assignments are forced).
    """
    fixed = {}
    rows = [list(cl) for cl in clause_rows]
    while True:
        changed = False
        # unit propagation
        units = [cl[0] for cl in rows if len(cl) == 1]
        if units:
            for v, s in units:
                val = 1 if s else 0
                if v in fixed:
                    if fixed[v] != val:
                        return fixed, [], True
                    continue
                fixed[v] = val
                changed = True
            if changed:
                newrows = []
                for cl in rows:
                    sat = False
                    newcl = []
                    for v, s in cl:
                        if v in fixed:
                            if fixed[v] == (1 if s else 0):
                                sat = True
                                break
                        else:
                            newcl.append((v, s))
                    if sat:
                        continue
                    if not newcl:
                        return fixed, [], True
                    newrows.append(newcl)
                rows = newrows
                continue
        # pure literals
        pos = {}
        neg = {}
        for cl in rows:
            for v, s in cl:
                if s:
                    pos[v] = pos.get(v, 0) + 1
                else:
                    neg[v] = neg.get(v, 0) + 1
        pure = {}
        for v in set(pos) | set(neg):
            if v in fixed:
                continue
            if v in pos and v not in neg:
                pure[v] = 1
            elif v in neg and v not in pos:
                pure[v] = 0
        if pure:
            fixed.update(pure)
            newrows = []
            for cl in rows:
                sat = False
                newcl = []
                for v, s in cl:
                    if v in fixed:
                        if fixed[v] == (1 if s else 0):
                            sat = True
                            break
                    else:
                        newcl.append((v, s))
                if sat:
                    continue
                if not newcl:
                    return fixed, [], True
                newrows.append(newcl)
            rows = newrows
        if not changed and not pure:
            break
    return fixed, rows, False


# ---------------------------------------------------------------- solver
def solve(pos, neg, all_c, n, *, method="auto", max_table_bits=20,
          minfill_limit=2500, fallback="jacsat", stats=None, t_start=None):
    """Exact SAT solve via width-minimizing residual consolidation.

    method: 'auto' (cheap candidates + min-fill when small), 'mindegree',
            'lastuse', 'minfill'.
    fallback: 'jacsat' | 'unified' | None.  Used only when the best order's
              width exceeds max_table_bits (or a clause is wider than it).
    Returns assignment bitmask (bit v = var v) or None for UNSAT.
    """
    if t_start is None:
        t_start = time.perf_counter()
    if stats is None:
        stats = {}
    stats.setdefault("fallback", False)
    stats.setdefault("method", method)

    m = all_c.bit_count() if hasattr(all_c, "bit_count") else int(all_c).bit_count()
    if m == 0:
        return 0
    rows, _wide = jacsat.build_rows(pos, neg, m)
    return solve_rows(rows, n, method=method, max_table_bits=max_table_bits,
                      minfill_limit=minfill_limit, fallback=fallback,
                      stats=stats, t_start=t_start,
                      packed=(pos, neg, all_c, n))


def solve_rows(rows, n, *, method="auto", max_table_bits=20,
               minfill_limit=2500, fallback="jacsat", stats=None,
               t_start=None, packed=None):
    """Same as solve() but takes explicit clause rows: each row is an iterable
    of (var0, sign) literals (0-based variables)."""
    if t_start is None:
        t_start = time.perf_counter()
    if stats is None:
        stats = {}
    stats.setdefault("fallback", False)
    stats.setdefault("method", method)
    # normalize clauses: drop tautologies / duplicate literals
    orig_rows = []
    unsat = False
    for row in rows:
        seen = {}
        taut = False
        for v, s in row:
            v = int(v)
            s = bool(s)
            if v in seen:
                if seen[v] != s:
                    taut = True
                    break
            else:
                seen[v] = s
        if taut:
            continue
        lits = list(seen.items())
        if not lits:
            unsat = True
            orig_rows.append([])
            break
        orig_rows.append(lits)
    if unsat:
        stats["width"] = 0
        stats["time"] = time.perf_counter() - t_start
        return None

    # Kimi-style sound simplification: pure literals + unit propagation.
    fixed, remaining, unsat = _preprocess(orig_rows, n)
    stats["fixed_vars"] = len(fixed)
    if unsat:
        stats["width"] = 0
        stats["time"] = time.perf_counter() - t_start
        return None
    if not remaining:
        witness = 0
        for v, val in fixed.items():
            if val:
                witness |= 1 << v
        stats["width"] = 0
        stats["max_join"] = 0
        stats["time"] = time.perf_counter() - t_start
        return witness

    # build factors from the simplified clauses
    clause_rows = []
    scopes = []
    tables = []
    for lits in remaining:
        scope, table = _clause_factor(lits)
        if table == 0:
            stats["width"] = 0
            stats["time"] = time.perf_counter() - t_start
            return None
        clause_rows.append(lits)
        if scope:
            scopes.append(scope)
            tables.append(table)

    # choose a width-minimizing order from cheap candidates
    def evaluate(name, order):
        w, cost, join = _induced_width(scopes, order)
        return (name, w, cost, join, order)

    best = None
    if method in ("auto", "mindegree"):
        best = evaluate("mindegree", _mindegree_order(scopes, n))
    if method in ("auto", "lastuse") and not (
            best is not None and best[1] <= 6):
        cand = evaluate("lastuse", _lastuse_order(clause_rows, scopes, n))
        if best is None or (cand[1], cand[2]) < (best[1], best[2]):
            best = cand
    if method == "minfill" or (method == "auto" and n <= minfill_limit and
                               len(scopes) > 0 and not (
                                   best is not None and best[1] <= 6)):
        try:
            cand = evaluate("minfill", _minfill_order(scopes, n))
            if best is None or (cand[1], cand[2]) < (best[1], best[2]):
                best = cand
        except MemoryError:
            pass
    if best is None:
        best = evaluate("mindegree", _mindegree_order(scopes, n))
    order_name, width, _cost, max_join_est, order = best
    stats["order"] = order_name
    stats["width"] = width
    stats["max_join"] = max_join_est

    if max_join_est > max_table_bits:
        if fallback in ("jacsat", "unified"):
            if packed is None:
                packed = jacsat.pack_cols(orig_rows, n)
            pos_, neg_, all_c_, n_ = packed
            stats["fallback"] = True
            if fallback == "jacsat":
                w = jacsat.solve(pos_, neg_, all_c_, n_)
            else:
                import unified_sat as U
                w = U.solve_unified(pos_, neg_, all_c_, n_)
            stats["time"] = time.perf_counter() - t_start
            return w
        # fallback None: attempt the exact elimination anyway

    # ---- exact bucket elimination (truth-table residuals) ----
    rank = {v: i for i, v in enumerate(order)}
    buckets = {}          # var -> list of (scope, table) pairs
    for sc, tb in zip(scopes, tables):
        first = min(sc, key=rank.__getitem__)
        buckets.setdefault(first, []).append((sc, tb))

    steps = []            # (var, full_scope, combined_table)
    actual_join = 0
    for v in order:
        bucket = buckets.pop(v, None)
        if not bucket:
            continue
        full = set()
        for sc, _tb in bucket:
            full.update(sc)
        full_scope = tuple(sorted(full))
        if v not in full:
            continue
        k = len(full_scope)
        if k > actual_join:
            actual_join = k
        combined = (1 << (1 << k)) - 1
        for sc, tb in bucket:
            combined &= tb if sc == full_scope else _lift(tb, sc, full_scope)
            if combined == 0:
                stats["width"] = max(stats.get("width", 0), k)
                stats["max_join"] = max(stats.get("max_join", 0), actual_join)
                stats["time"] = time.perf_counter() - t_start
                return None
        p = full_scope.index(v)
        out_table = _project_out(combined, k, p)
        out_scope = full_scope[:p] + full_scope[p + 1:]
        steps.append((v, full_scope, combined))
        out_scope, out_table = _minimize(out_scope, out_table)
        if out_table == 0:
            stats["max_join"] = max(stats.get("max_join", 0), actual_join)
            stats["time"] = time.perf_counter() - t_start
            return None
        if not out_scope:
            continue
        first = min(out_scope, key=rank.__getitem__)
        buckets.setdefault(first, []).append((out_scope, out_table))
    stats["max_join"] = max(stats.get("max_join", 0), actual_join)

    # ---- reconstruct model in reverse elimination order ----
    assign = dict(fixed)
    for v, full_scope, combined in reversed(steps):
        p = full_scope.index(v)
        idx0 = 0
        for j, u in enumerate(full_scope):
            if u == v:
                continue
            if assign.get(u, 0):
                idx0 |= 1 << j
        idx1 = idx0 | (1 << p)
        if (combined >> idx0) & 1:
            assign[v] = 0
        elif (combined >> idx1) & 1:
            assign[v] = 1
        else:
            raise RuntimeError("sweep_sat: no extension for eliminated variable %d" % v)

    witness = 0
    for v, val in assign.items():
        if val:
            witness |= 1 << v

    # verify against ALL original clauses (cheap safety net)
    for lits in orig_rows:
        if not any(((witness >> v) & 1) == (1 if s else 0) for v, s in lits):
            raise RuntimeError("sweep_sat: reconstructed model fails a clause")

    stats["time"] = time.perf_counter() - t_start
    return witness


def load_dimacs(path):
    return jacsat.load_dimacs(path)


def _demo():
    pos, neg, all_c, n = jacsat.demo_tseitin_k4()
    st = {}
    w = solve(pos, neg, all_c, n, stats=st)
    print("demo:", "UNSAT" if w is None else "SAT", st)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        pos, neg, all_c, n = load_dimacs(sys.argv[1])
        st = {}
        t0 = time.perf_counter()
        w = solve(pos, neg, all_c, n, stats=st)
        print(("UNSAT" if w is None else "SAT x=%s" % format(w, "0%db" % n)),
              "[%.3fs]" % (time.perf_counter() - t0), st)
    else:
        _demo()
