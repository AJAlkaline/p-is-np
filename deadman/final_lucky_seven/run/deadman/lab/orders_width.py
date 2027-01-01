"""Scopes-only induced-width probe for structural orders, memory-lean.

Unlike width_orders.py (which materialises every clause scope twice), this
captures the *primitive gates* (out = AND/XOR(in1,in2)) while streaming the
circuit.  Each gate is one hyperedge; its primal clique equals the union of its
CNF clause scopes, so bucket-elimination width is identical.  Gate hypergraph
is ~1/3 the size of the clause list.

Orders tested (matching width_orders.py / the handoff):
  d-last  (derived-first): all non-d vars ascending, then d-bits
  d-first (affine):        d-bits ascending, then non-d ascending
  index:                   all vars ascending (same as d-last minus grouping)
Also reports the induced width of a final-residual-boundary-d elimination.
"""
import sys, os, time, gc

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "rfc6979lab"))
import circuit
import random
from sha256_cnf import CNF


class GateCNF(CNF):
    """Streams clauses (for compatibility) and records every primitive
    AND/XOR gate whose output is a fresh variable.  Constants fold in CNF."""

    def __init__(self):
        super().__init__()
        self.gates = []

    def AND(self, a, b):
        n0 = self.n
        r = super().AND(a, b)
        if self.n > n0 and isinstance(r, int) and r > 1:
            self.gates.append((r, abs(a), abs(b)))
        elif self.n > n0:
            # a folded but created a var? shouldn't happen; record defensively
            o = self.n
            if o > 1:
                self.gates.append((o, abs(a) if a not in (0, 1) else 0,
                                   abs(b) if b not in (0, 1) else 0))
        return r

    def XOR(self, a, b):
        n0 = self.n
        r = super().XOR(a, b)
        if self.n > n0 and isinstance(r, int) and r > 1:
            self.gates.append((r, abs(a), abs(b)))
        elif self.n > n0:
            o = self.n
            if o > 1:
                self.gates.append((o, abs(a) if a not in (0, 1) else 0,
                                   abs(b) if b not in (0, 1) else 0))
        return r


def build_gates(rounds):
    random.seed(1)
    d = random.randrange(1, 2 ** 256)
    z = random.randrange(1, 2 ** 256)
    orig = circuit.CNF
    holder = {}

    def make():
        c = GateCNF()
        holder["c"] = c
        return c

    circuit.CNF = make
    try:
        res = circuit.build({"d": d}, [{"z": z}], [{}], core="rfc6979",
                            rounds=rounds, pin_d=False, m=1)
    finally:
        circuit.CNF = orig
    c = holder["c"]
    d_lits = set(res["d_lits"])
    nv = c.n
    gates = []
    for (o, a, b) in c.gates:
        sc = {o}
        if a > 1:
            sc.add(a)
        if b > 1:
            sc.add(b)
        gates.append(tuple(sorted(sc)))
    del c, res
    return nv, d_lits, gates


def elim_width(nv, d_lits, gates, order):
    factors = {}
    occ = {}
    refc = {}
    nxt = [0]
    for sc in gates:
        fid = nxt[0]; nxt[0] += 1
        factors[fid] = sc
        for v in sc:
            refc[v] = refc.get(v, 0) + 1
            occ.setdefault(v, set()).add(fid)
    maxw = 0; maxlive = 0

    def eliminate(v):
        nonlocal maxw, maxlive
        fids = occ.pop(v, None)
        if not fids:
            return
        base_fid = max(fids, key=lambda f: len(factors[f]))
        base = factors[base_fid]
        if not isinstance(base, set):
            base = set(base); factors[base_fid] = base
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
            del factors[fid]
        base.discard(v)
        refc[v] -= 1
        if refc[v] == 0:
            del refc[v]
        if not base:
            del factors[base_fid]
        w = len(base)
        if w > maxw:
            maxw = w
        nl = len(refc)
        if nl > maxlive:
            maxlive = nl

    for v in order:
        eliminate(v)
    return maxw, maxlive, len(refc)


def run(rounds):
    t0 = time.time()
    nv, d_lits, gates = build_gates(rounds)
    print(f"rounds={rounds}: nv={nv} d={len(d_lits)} gates={len(gates)} "
          f"build={time.time()-t0:.1f}s", flush=True)
    nond = [v for v in range(1, nv + 1) if v not in d_lits]
    dd = sorted(d_lits)
    orders = {
        "d-last(derived-first)": nond + dd,
        "d-first(affine)": dd + nond,
    }
    for name, order in orders.items():
        t = time.time()
        mw, ml, fin = elim_width(nv, d_lits, gates, order)
        print(f"  [{name}] MAX_SCOPE={mw} MAX_LIVE={ml} final={fin} "
              f"({time.time()-t:.1f}s)", flush=True)
        gc.collect()
    print(f"  total {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    r = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    run(r)
