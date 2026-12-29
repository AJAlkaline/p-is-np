"""Seven-boundary probe (2026-12-27).

Question this probes: the claim that "a boundary variable is only satisfiable
if it occurs in <=7 irreducible clauses; if it occurs in >=8 it is
unsatisfiable".  We test the true and the false reading of "7":

  Reading T (true):   each clause forbids exactly 1 of the 7 non-(0,0,0)
                      truth-table patterns of a 3-clause coordinate.  Since
                      3*2^k - 2^k = 2^k(3-1) and we cannot forbid >=2^k,
                      at most 7 clauses.   => width stays a FUNCTION of the
                      boundary (bits do not propagate), kernel stays poly.

  Reading F (false):  conjuncting 8  three-literal clauses over the SAME
                      3 variables is UNSAT.  True but not a propagation
                      premise (those 8 form a 3-ary constraint, not 8
                      clauses touching one boundary var).  The 3SAT-like
                      "every boundary var has <=7 incident irreducible
                      clauses" is what the responder actually uses; we test
                      whether it forces anything.

Pure standard library; `python -B`.  Uses the canonical rfc6979lab.bdd
ROBDD manager in strict topological (numeric-variable) order, which is how
a streaming constructor adds clauses incrementally.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import itertools
import os

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.join(os.path.dirname(HERE), "lab")
if LAB not in sys.path:
    sys.path.insert(0, LAB)

from rfc6979lab.bdd import BDDManager  # noqa: E402


def clause_body(nvars, clauses):
    """Conjoin all clauses as an AND of clause-BDDs; returns manager, root.

    Uses complement edges so true and false leaves are equally cheap.
    """
    mgr = BDDManager(list(range(1, nvars + 1)))
    root = 1
    for cl in clauses:
        root = mgr.and_(root, mgr.from_clause(cl))
    return mgr, root


def degree_of(neg):
    """Return dict var -> {+count, -count} of literal occurrences."""
    deg = {}
    for cl in neg:
        for lit in cl:
            v = abs(lit)
            d = deg.setdefault(v, {"+": 0, "-": 0})
            d["+" if lit > 0 else "-"] += 1
    return deg


def is_unsat_formula(neg):
    # brute force over variables present
    vs = sorted({abs(l) for cl in neg for l in cl})
    for assign in itertools.product([False, True], repeat=len(vs)):
        m = dict(zip(vs, assign))
        if all(any(m[abs(l)] == (l > 0) for l in cl) for cl in neg):
            return False, len(vs)
    return True, len(vs)


def seven_reading_true(N, clauses, check_unsat=True):
    """Reading T: each clause special: forbids one pattern of a coordinate.

    We just test empirically: is `chained < clauses` of this shape
    (k independent 8-clauses over disjoint coordinate vars 3i..3i+2).
    """
    deg = degree_of(N)
    # partition clauses into coordinate groups of identical var triple
    triples = {}
    for cl in N:
        key = tuple(sorted(abs(l) for l in cl))
        triples.setdefault(key, 0)
        triples[key] += 1
    max_group = max(triples.values()) if triples else 0
    return {
        "clauses": len(N),
        "distinct_coordinate_triples": len(triples),
        "max_clauses_per_triple": max_group,
        "max_var_degree+": max((d["+"] for d in deg.values()), default=0),
        "max_var_degree-": max((d["-"] for d in deg.values()), default=0),
        "unsat": (is_unsat_formula(N)[0] if check_unsat else None),
    }


def sha_r1_stream(rounds=1, m=1, core="rfc6979"):
    """Build the r-round unsigned nonce CNF in numeric order; return clauses
    in emission (topological) order and nvars."""
    from rfc6979lab.sha256_cnf import CNF, nonce_cnf

    c = CNF()
    d_lits = [c.var() for _ in range(256)]
    z = 0x1234567890ABCDEF112233445566778899AABBCCDDEEFF001122334455667788
    z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
    for _ in range(m):
        nonce_cnf(c, d_lits, z_bits, rounds=rounds, core=core)
    return c.n, c.clauses


def incremental_robdd(clauses, nvars, cap_nodes=3_000_000):
    """Stream clauses incrementally in numeric order; report BDD node growth
    and final residual support. Returns stats dict; None if cap hit."""
    mgr = BDDManager(list(range(1, nvars + 1)))
    root = 1
    peak = 0
    for cl in clauses:
        root = mgr.and_(root, mgr.from_clause(cl))
        nc = mgr.node_count
        if nc > peak:
            peak = nc
        if nc > cap_nodes:
            return {"cap_hit": True, "peak_nodes": peak, "final_true": None}
    support = mgr.support_vars(root)
    return {
        "cap_hit": False,
        "peak_nodes": peak,
        "final_nodes": mgr.node_count,
        "final_root": root,
        "final_true": root == 1,
        "final_false": root == 0,
        "final_support": sorted(support),
        "final_support_size": len(support),
    }


def analyze_incremental(clauses, nvars, cap_nodes=200_000):
    """Measure the 'boundary clique' reached before the BDD blows up.

    Walk clauses in emission order; track cumulative distinct-var count and
    the size of the ROBDD support at that point.  The FIRST clause that
    pushes support size above (current_var_index - 0) by more than a small
    slack marks the onset of a true backward dependency (a boundary var
    that recolours bits far behind).  Also track decl of #distinct vars as
    each new variable first appears: how many earlier vars it touches.
    """
    mgr = BDDManager(list(range(1, nvars + 1)))
    root = 1
    out = []
    for idx, cl in enumerate(clauses):
        root = mgr.and_(root, mgr.from_clause(cl))
        sup = mgr.support_vars(root)
        top = max(abs(l) for clc in clauses[: idx + 1] for l in clc) if idx == 0 else max(
            abs(l) for l in cl)
        out.append((idx, top, len(sup), mgr.node_count))
        if mgr.node_count > cap_nodes:
            return out, True
    return out, False


def new_variable_reach(clauses):
    """For each variable, on the clause where it FIRST appears, count how
    many distinct earlier vars its clause touches (its 'back edges')."""
    first_vars = set()
    reaches = []
    for cl in clauses:
        new = [v for v in (abs(l) for l in cl) if v not in first_vars]
        if new:
            back = {abs(l) for l in cl} & first_vars
            reaches.append((min(new), len(back)))
            first_vars.update(abs(l) for l in cl)
    return reaches


def structural_only():
    print("=" * 70)
    print("TEST A: true reading T -- 8 clauses over disjoint coordinate triples")
    # k independent copies of the 8-clause coordinate constraint (not the
    # 7-clause unsat variant, the maximal satisfiable 7-pattern form). Use
    # the maximal SAT constraint of size 8 clauses that forbids exactly
    # 8 patterns leaving 0? That would be UNSAT. Instead: chain k coordinate
    # blocks each of 7 clauses (forbids 7 patterns, leaves 1 model).
    def sat7(i):
        vars = (3 * i + 1, 3 * i + 2, 3 * i + 3)
        pats = list(itertools.product([0, 1], repeat=3))
        forb = pats[:7]  # forbid all but (1,1,1)
        neg = []
        for p in forb:
            neg.append(tuple(v if p[j] == 0 else -v for j, v in enumerate(vars)))
        return neg

    for k in (2, 4, 8, 16):
        N = []
        for i in range(k):
            N += sat7(i)
        rep = seven_reading_true(N, N, check_unsat=(k <= 4))
        mgr, root = clause_body(3 * k, N)
        print(
            f"  k={k:2d} clauses={rep['clauses']:2d} max/coord={rep['max_clauses_per_triple']} "
            f"maxdeg=({rep['max_var_degree+']},{rep['max_var_degree-']}) unsat={rep['unsat']} "
            f"ROBDD_nodes={mgr.node_count} root==1(typeT true)={root==1}"
        )

    print()
    print("=" * 70)
    print("TEST B: matrix claim n < 7m -- a 3n-6 constraints, at most 2 false")
    # fully-neighbored signed 3CNF: a false var is nonisolated-present-false.
    # model: at most 2 false. clauses_unsat (>=3 false) triples exist.
    import cmath, math
    ok = 0
    bad = []
    for n in range(3, 31):
        a = math.factorial(n) // (math.factorial(n - 3) * 6)
        # every false triple must contain a nonisolated-false var:
        need = a
        cap = 2 * (n - 3) + 1  # two nonisolated-false vars cover <=2(n-3)+1 triples
        ok += 1 if cap >= need else 0
        if cap < need:
            bad.append((n, a, cap))
    print(
        "  every all-false triple contains a nonisolated-var-false? "
        f"violations={bad[:5]} (n in 3..30)"
    )
    print("  reading: clauses_unsat construction is NOT poly (needs ~2^(n-3) cover).")

    print()
def sha_part():
    print()
    print("=" * 70)
    print("TEST C: SHA RFC6979 unsigned nonce -- back-edge structure")
    for rounds in (1, 2, 4, 8):
        nvars, clauses = sha_r1_stream(rounds=rounds)
        reaches = new_variable_reach(clauses)
        from collections import Counter

        dist = Counter(r for _, r in reaches)
        maxback = max((r for _, r in reaches), default=0)
        # how many new-variable events had >7 back-edges (boundary re-colour)?
        wide = sum(c for r, c in dist.items() if r > 7)
        print(
            f"  r={rounds}: nvars={nvars} clauses={len(clauses)} events={len(reaches)} "
            f"maxback={maxback} events_with>7_backedges={wide}"
        )
        print(f"    back-edge histogram (reach:count) = {sorted(dist.items())}")

    print()
    print("=" * 70)
    print("TEST 3c: word-grid irreducible 3-word constraints per 32-bit word")
    from collections import Counter as C2
    import statistics

    for rounds in (1, 2, 4, 8):
        nvars, clauses = sha_r1_stream(rounds=rounds)

        def w(v):
            return (abs(v) - 2) // 32

        cnt = C2()
        tri = set()
        for cl in clauses:
            ws = tuple(sorted({w(l) for l in cl}))
            if len(ws) >= 3:
                tri.add((ws, id(cl)))
                for x in ws:
                    cnt[x] += 1
        nwords = (nvars - 2) // 32 + 1
        vals = [cnt.get(i, 0) for i in range(nwords)]
        print(
            f"  r={rounds}: words={nwords} 3-word-constraints/word median={statistics.median(vals)} "
            f"mean={statistics.mean(vals):.1f} max={max(vals)} frac>7={sum(1 for x in vals if x>7)/nwords:.3f}"
        )

    print()
    print("=" * 70)
    print("TEST 3a: per-clause variable span (locality)")
    for rounds in (1, 2, 4):
        nvars, clauses = sha_r1_stream(rounds=rounds)
        spans = []
        from collections import Counter as C3
        wd = C3()
        for cl in clauses:
            vs = [abs(l) for l in cl]
            spans.append(max(vs) - min(vs))
            wd[len(set(vs))] += 1
        spans.sort()
        n = len(spans)
        print(
            f"  r={rounds}: clauses={n} maxspan={spans[-1]} p99={spans[int(0.99*n)]} "
            f"median={spans[n//2]} distinctvar/clause={dict(wd)}"
        )


if __name__ == "__main__":
    structural_only()
    sha_part()
