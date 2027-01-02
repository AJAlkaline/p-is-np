"""Memory-lean DYNAMIC sweep-width probe ("build while solving").

Replaces the naive full-CNF + scope-list bucket elimination (width_orders.py),
which holds every clause twice and can OOM at large rounds.  Idea:

  * SHA/HMAC/RFC6979 is generated as a recursive straight-line circuit in
    topological order.  Every emitted clause is a local gate over <=4
    variables and, once emitted, a variable stays alive only until its LAST
    clause.
  * Pass 1 streams generated clauses through a counting CNF (no clause
    storage) and records each variable's last-clause index (and first
    appearance).  Memory O(#vars).
  * Pass 2 re-streams the same deterministic circuit (identical variable ids)
    and runs exact bucket elimination in LAST-USE order, eliminating a
    variable the moment its last clause has been emitted.  Only live factor
    SCOPES are tracked; the largest factor in a bucket is mutated in place so
    a big residual scope is never copied.  d-bits stay as the boundary, so
    every internal variable is projected away and the residual collapses to
    the input cone (bits of d).

Reported: max_live (sweep boundary width), max_scope (largest residual factor
scope), and the final boundary scope.
"""
import sys, os, time, ctypes
from ctypes import wintypes

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "rfc6979lab"))
import circuit
import random
from sha256_cnf import CNF


def peak_rss_mb():
    try:
        class PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]
        psapi = ctypes.WinDLL("psapi")
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE,
                                               ctypes.POINTER(PMC),
                                               wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(),
                                   ctypes.byref(pmc), pmc.cb)
        return pmc.PeakWorkingSetSize / 1e6
    except Exception:
        return -1.0


class StreamCNF(CNF):
    """CNF that folds literals exactly like CNF.add_clause but emits instead of
    storing clauses.  Reproduces CNF.add_clause's folding (including the
    contradictory-unit pair for an empty clause) so variable ids and clause
    indices match the normal builder exactly."""

    def __init__(self, on_clause):
        super().__init__()
        self._on_clause = on_clause

    def add_clause(self, lits):
        seen = set(); out = []
        for l in lits:
            if l == 1:
                return
            if l == 0:
                continue
            l = int(l)
            if -l in seen:
                return
            if l not in seen:
                seen.add(l); out.append(l)
        if not out:
            u = self.var()
            self._on_clause([u])
            self._on_clause([-u])
            return
        self._on_clause(out)


def run_build(rounds, on_clause):
    random.seed(1)
    d = random.randrange(1, 2 ** 256)
    z = random.randrange(1, 2 ** 256)
    orig = circuit.CNF
    circuit.CNF = lambda: StreamCNF(on_clause)
    try:
        res = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979",
                            rounds=rounds, pin_d=False, m=1)
    finally:
        circuit.CNF = orig
    return res, d, z


def probe(rounds, log, snap_every=0):
    # ---------------- pass 1: last-use per variable -----------------
    last = {}
    first = {}
    st1 = [0]

    def on1(lits):
        k = st1[0]
        for l in lits:
            v = abs(l)
            last[v] = k
            if v not in first:
                first[v] = k
        st1[0] = k + 1

    t0 = time.time()
    res, d, z = run_build(rounds, on1)
    ncl = st1[0]
    nv = res["cnf"].n
    d_lits = set(res["d_lits"])
    del res
    t1 = time.time()
    log(f"rounds={rounds} pass1: {nv} vars, {ncl} clauses, d={len(d_lits)} "
        f"({t1 - t0:.1f}s)")

    internal = [v for v in last if v not in d_lits]
    internal.sort(key=lambda v: (last[v], v))
    log(f"  internal vars to eliminate: {len(internal)}; boundary d-bits: {len(d_lits)}")

    # ---------------- pass 2: streaming last-use bucket elim ---------
    factors = {}          # fid -> set(scope)
    occ = {}              # var -> set(fid)
    refc = {}             # var -> #alive factors containing it
    nxt = [0]
    live_d = [0]
    D = d_lits
    stats = {"max_live": 0, "max_live_nond": 0, "max_scope": 0,
             "max_scope_at": None, "max_live_at": None, "steps": 0,
             "peak_live_snapshot": None, "snapshots": []}

    def add_factor(scope):
        fid = nxt[0]; nxt[0] += 1
        factors[fid] = scope
        for v in scope:
            if refc.get(v, 0) == 0 and v in D:
                live_d[0] += 1
            refc[v] = refc.get(v, 0) + 1
            occ.setdefault(v, set()).add(fid)
        return fid

    def eliminate(v, where):
        fids = occ.pop(v)          # v is gone; no future clause uses it
        if not fids:
            return
        # largest factor is the merge base (mutated in place, fid reused)
        base_fid = max(fids, key=lambda f: len(factors[f]))
        base = factors[base_fid]
        for fid in fids:
            if fid == base_fid:
                continue
            other = factors[fid]
            for u in other:
                if u == v:
                    refc[v] -= 1
                    continue
                if u not in base:
                    base.add(u)
                    occ[u].add(base_fid)
                    refc[u] = refc.get(u, 0) + 1
                # drop fid from u's incidence / refcount
                occ[u].discard(fid)
                refc[u] -= 1
                if refc[u] == 0:
                    del refc[u]
                    if u in D:
                        live_d[0] -= 1
            del factors[fid]
        # base loses v (and v leaves refc entirely)
        base.discard(v)
        refc[v] -= 1
        if refc[v] == 0:
            del refc[v]
            if v in D:
                live_d[0] -= 1
        if not base:
            del factors[base_fid]
        w = len(base)
        stats["steps"] += 1
        if w > stats["max_scope"]:
            stats["max_scope"] = w
            stats["max_scope_at"] = (where, v, sum(1 for u in base if u in D))
        nl = len(refc)
        if nl > stats["max_live"]:
            stats["max_live"] = nl
            stats["max_live_at"] = (where, v)
            stats["peak_live_snapshot"] = (where, v, nl, live_d[0])
        nond = nl - live_d[0]
        if nond > stats["max_live_nond"]:
            stats["max_live_nond"] = nond

    ptr = [0]
    st2 = [0]

    def snap(k):
        live = list(refc)
        cr = sorted(first[v] for v in live)
        maxf = max((len(s) for s in factors.values()), default=0)
        stats["snapshots"].append(
            (k, len(refc), live_d[0], len(refc) - live_d[0], maxf,
             cr[0] if cr else 0, cr[len(cr)//2] if cr else 0, cr[-1] if cr else 0))

    def on2(lits):
        k = st2[0]
        add_factor(set(abs(l) for l in lits))
        while ptr[0] < len(internal) and last[internal[ptr[0]]] <= k:
            v = internal[ptr[0]]; ptr[0] += 1
            eliminate(v, where=k)
        if snap_every and k and k % snap_every == 0:
            snap(k)
        st2[0] = k + 1

    t1b = time.time()
    run_build(rounds, on2)
    while ptr[0] < len(internal):
        v = internal[ptr[0]]; ptr[0] += 1
        eliminate(v, where=st2[0])

    final_scope = sorted(refc)
    final_d = [v for v in final_scope if v in d_lits]
    final_o = [v for v in final_scope if v not in d_lits]
    ar = sorted(len(sc) for sc in factors.values())
    t2 = time.time()
    log(f"  pass2 ({t2 - t1b:.1f}s): MAX_LIVE={stats['max_live']} "
        f"(nond={stats['max_live_nond']}) MAX_SCOPE={stats['max_scope']} "
        f"at={stats['max_scope_at']}")
    log(f"  peak_live_at={stats['peak_live_snapshot']}")
    log(f"  final alive factors={len(factors)} scope={len(final_scope)} "
        f"(d={len(final_d)}, other={len(final_o)}) "
        f"factor arity min/med/max="
        f"{(ar[0], ar[len(ar)//2], ar[-1]) if ar else (0, 0, 0)}")
    if snap_every:
        for s in stats["snapshots"]:
            log(f"  snap k={s[0]}: live={s[1]} (d={s[2]}, o={s[3]}) "
                f"curmaxfactor={s[4]} first_seen[min/med/max]={s[5]}/{s[6]}/{s[7]}")
    log(f"  peak rss ~ {peak_rss_mb():.0f} MB, total {t2 - t0:.1f}s")
    return stats, final_scope


if __name__ == "__main__":
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    snap = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sweep_result.txt")

    def log(s):
        print(s, flush=True)
        with open(out, "a") as f:
            f.write(s + "\n")

    log(f"=== streaming last-use sweep width: rounds={rounds} "
        f"{time.strftime('%H:%M:%S')} ===")
    probe(rounds, log, snap_every=snap)
    log("=== done ===")
