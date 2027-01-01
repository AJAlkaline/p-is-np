"""Streaming last-use sweep width for the FULL signed circuit.

Includes RFC6979/libsecp nonce derivation (with low-R grind counter bits + the
low-S sign selector) AND the ECDSA affine tail s*k == z + r*d (mod n), with
r, s, z pinned as constants and d the only free input (boundary).  Counters,
sign bits and the division quotient q are existential witness variables and are
projected away.  Multiple signatures share the same d (over-determination).

Same memory-lean two-pass engine as sweep_width.py:
  pass 1: counting CNF -> last-clause index per variable (no clause storage)
  pass 2: re-stream identical circuit -> exact bucket elimination in last-use
          order, scopes only, largest factor mutated in place.
"""
import sys, os, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "rfc6979lab"))
from sweep_width import StreamCNF, peak_rss_mb
from rfc6979lab import corpus, circuit
import rfc6979lab.sha256_cnf as S

_CB = [None]


class BuildStreamCNF(StreamCNF):
    """StreamCNF constructed with no args; emits into _CB[0].  Also keeps the
    inherited CNF.notl staticmethod (sha256_cnf helpers call CNF.notl)."""

    def __init__(self):
        super().__init__(lambda lits: _CB[0](lits))


def run_signed(rounds, m, on_clause, core="libsecp", pin_counter=False,
               seed=0):
    meta, public, truth = corpus.make(
        seed=seed, m=m, mask_bits=0, grind=True, low_s=True,
        core=core, rounds=rounds)
    orig_c, orig_s = circuit.CNF, S.CNF
    _CB[0] = on_clause
    circuit.CNF = BuildStreamCNF
    S.CNF = BuildStreamCNF
    try:
        res = circuit.build_signed(
            meta, public, truth, core=core, rounds=rounds, pin_d=False,
            pin_full=False, m=m, tail=True, counter_bits=5,
            pin_counter=pin_counter)
    finally:
        circuit.CNF, S.CNF = orig_c, orig_s
    return res, meta, public, truth


def probe(rounds, m, log, core="libsecp", pin_counter=False, snap_every=0):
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
    res, meta, public, truth = run_signed(rounds, m, on1, core=core,
                                          pin_counter=pin_counter)
    ncl = st1[0]
    nv = res["cnf"].n
    d_lits = set(res["d_lits"])
    del res
    t1 = time.time()
    log(f"[signed {core}] rounds={rounds} m={m} pin_counter={pin_counter}: "
        f"{nv} vars, {ncl} clauses, d={len(d_lits)} ({t1-t0:.1f}s)")

    D = d_lits
    internal = [v for v in last if v not in D]
    internal.sort(key=lambda v: (last[v], v))
    log(f"  internal to eliminate: {len(internal)}; boundary = d only "
        f"({len(D)} vars)")

    factors = {}
    occ = {}
    refc = {}
    nxt = [0]
    live_d = [0]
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
        fids = occ.pop(v, None)
        if not fids:
            return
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
                occ[u].discard(fid)
                refc[u] -= 1
                if refc[u] == 0:
                    del refc[u]
                    if u in D:
                        live_d[0] -= 1
            del factors[fid]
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
    run_signed(rounds, m, on2, core=core, pin_counter=pin_counter)
    while ptr[0] < len(internal):
        v = internal[ptr[0]]; ptr[0] += 1
        eliminate(v, where=st2[0])

    final_scope = sorted(refc)
    final_d = [v for v in final_scope if v in D]
    final_o = [v for v in final_scope if v not in D]
    ar = sorted(len(sc) for sc in factors.values())
    t2 = time.time()
    log(f"  pass2 ({t2-t1b:.1f}s): MAX_LIVE={stats['max_live']} "
        f"(nond={stats['max_live_nond']}) MAX_SCOPE={stats['max_scope']} "
        f"at={stats['max_scope_at']}")
    log(f"  peak_live_at={stats['peak_live_snapshot']}")
    log(f"  final alive factors={len(factors)} scope={len(final_scope)} "
        f"(d={len(final_d)}, other={len(final_o)}) "
        f"arity min/med/max="
        f"{(ar[0], ar[len(ar)//2], ar[-1]) if ar else (0,0,0)}")
    if snap_every:
        for s in stats["snapshots"]:
            log(f"  snap k={s[0]}: live={s[1]} (d={s[2]}, o={s[3]}) "
                f"curmaxfactor={s[4]} first_seen[min/med/max]={s[5]}/{s[6]}/{s[7]}")
    log(f"  peak rss ~ {peak_rss_mb():.0f} MB, total {t2-t0:.1f}s")
    return stats, final_scope


if __name__ == "__main__":
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    m = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    pin = (sys.argv[3] == "pin") if len(sys.argv) > 3 else False
    snap = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    out = os.path.join(HERE, "sweep_signed_result.txt")

    def log(s):
        print(s, flush=True)
        with open(out, "a") as f:
            f.write(s + "\n")

    log(f"=== signed full-circuit sweep: r={rounds} m={m} pin={pin} "
        f"{time.strftime('%H:%M:%S')} ===")
    probe(rounds, m, log, pin_counter=pin, snap_every=snap)
    log("=== done ===")
