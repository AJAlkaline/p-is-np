"""Toy end-to-end (v2): bounded, fast. Verify that pinning the output and
projecting the residual to the INPUT bits yields exactly the true input, and
that the residual FORCES input bits (propagation) rather than needing full
enumeration.

Fixes over v1: project only once (bounded), with subsumption to stop resolvent
blow-up; small toy; print progressively.
"""
from __future__ import annotations
import itertools
from collections import defaultdict


class CNF:
    def __init__(self):
        self.n = 1
        self.clauses = []

    def var(self):
        self.n += 1
        return self.n

    def add(self, lits):
        out = []
        seen = set()
        for l in lits:
            if l == 1:
                return
            if l == 0:
                continue
            if -l in seen:
                return
            if l not in seen:
                seen.add(l)
                out.append(l)
        if not out:
            u = self.var()
            self.clauses.append([u])
            self.clauses.append([-u])
            return
        self.clauses.append(out)

    def AND(self, a, b):
        if a == 0 or b == 0: return 0
        if a == 1: return b
        if b == 1: return a
        if a == b: return a
        if a == -b: return 0
        o = self.var()
        self.add([-a, -b, o]); self.add([a, -o]); self.add([b, -o])
        return o

    def XOR(self, a, b):
        if a == b: return 0
        if a == -b: return 1
        if a == 0: return b
        if a == 1: return -b
        if b == 0: return a
        if b == 1: return -a
        o = self.var()
        self.add([-a, -b, -o]); self.add([a, b, -o]); self.add([a, -b, o]); self.add([-a, b, o])
        return o

    def OR(self, a, b):
        return self.XOR(self.XOR(a, b), self.AND(a, b))

    def ADD(self, x, y, n):
        out = [0] * n; carry = 0
        for i in range(n):
            s = self.XOR(self.XOR(x[i], y[i]), carry)
            xy = self.AND(x[i], y[i])
            carry = self.OR(xy, self.AND(carry, self.XOR(x[i], y[i])))
            out[i] = s
        return out


def build_toy(n=3, rounds=2, nwords=3):
    """n-bit words, nwords symbolic state words, `rounds` mixing rounds."""
    c = CNF()
    H = [[c.var() for _ in range(n)] for _ in range(nwords)]
    state = [list(w) for w in H]
    for t in range(rounds):
        newstate = []
        for i, w in enumerate(state):
            other = state[(i + 1) % nwords]
            mix = c.ADD(w, other, n)
            const = [(1 + i + t + j) & 1 for j in range(n)]
            newstate.append(c.ADD(mix, const, n))
        state = newstate
    out = [c.ADD(state[i], H[i], n) for i in range(nwords)]
    return c, H, out


def unit_prop(clauses, assign):
    assign = dict(assign)
    clauses = [tuple(cl) for cl in clauses]
    while True:
        changed = False; new = []
        for cl in clauses:
            sat = False; rem = []
            for l in cl:
                v = abs(l)
                if v in assign:
                    if (l > 0) == assign[v]: sat = True; break
                else:
                    rem.append(l)
            if sat: continue
            s = set(rem)
            if any(-x in s for x in s): continue
            if not rem: return None, assign
            new.append(tuple(sorted(s)))
        for cl in new:
            if len(cl) == 1:
                v = abs(cl[0]); val = cl[0] > 0
                if v in assign and assign[v] != val: return None, assign
                if v not in assign:
                    assign[v] = val; changed = True
        clauses = new
        if not changed:
            return clauses, assign


def subsume(clauses):
    """Remove clauses subsumed by shorter ones; dedup. clauses = set of frozensets."""
    cl = sorted(set(clauses), key=len)
    kept = []
    for f in cl:
        if any(g <= f for g in kept):
            continue
        kept.append(f)
    return kept


def project_to_input(clauses, input_set):
    facs = [frozenset(cl) for cl in clauses]
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for lit in f:
            occ[lit].add(i)
    allv = set(abs(l) for f in facs for l in f)
    for v in sorted((x for x in allv if x not in input_set), reverse=True):
        posf = [i for i in occ.get(v, ()) if facs[i] is not None]
        negf = [i for i in occ.get(-v, ()) if facs[i] is not None]
        allf = list(set(posf) | set(negf))
        if not allf:
            continue
        new = []
        if posf and negf:
            for pi in posf:
                cp = facs[pi] - {v}
                for ni in negf:
                    cn = facs[ni] - {-v}
                    r = cp | cn
                    if any(-x in r for x in r):
                        continue
                    new.append(r)
        for i in allf:
            facs[i] = None
        # subsumption occasionally to keep it bounded
        live = [f for f in facs if f is not None] + new
        live = subsume(live)
        occ = defaultdict(set)
        facs = list(live)
        for i, f in enumerate(facs):
            for lit in f:
                occ[lit].add(i)
    return [frozenset(f) for f in facs if f is not None]


def eval_clauses_on(clauses, assign):
    for cl in clauses:
        if not any(((l > 0) == (assign[abs(l)] == 1)) for l in cl if abs(l) in assign):
            return False
    return True


def main(n=3, rounds=2, nwords=3):
    c, H, out = build_toy(n, rounds, nwords)
    invars = [v for w in H for v in w]
    outvars = [v for w in out for v in w]
    print(f"toy n={n} rounds={rounds} words={nwords} vars={c.n} clauses={len(c.clauses)} "
          f"inbits={len(invars)} outbits={len(outvars)}")
    # Build input->output map by full-propagation classification
    mapping = {}
    for bits in itertools.product([0, 1], repeat=len(invars)):
        a = dict(zip(invars, bits))
        res, asg = unit_prop(c.clauses, a)
        if res is None:
            ob = None
        else:
            ob = tuple(asg.get(v) for v in outvars)
        mapping.setdefault(ob, []).append(bits)
    # choose a target output (prefer a unique or small preimage set)
    cands = [(k, v) for k, v in mapping.items() if k is not None]
    cands.sort(key=lambda kv: len(kv[1]))
    target, preimgs = cands[0]
    print(f"target output preimage count = {len(preimgs)}  preimages={preimgs}")
    # pin output, unit-prop, project to input
    assign_out = {v: target[i] for i, v in enumerate(outvars)}
    res, asg = unit_prop(c.clauses, assign_out)
    if res is None:
        print("UNTAG pinned output UNSAT"); return
    residual = project_to_input(res, set(invars))
    # keep only clauses over input
    residual = [f for f in residual if all(abs(l) in invars for l in f)]
    print(f"projected residual clauses over input: {len(residual)}")
    for f in residual:
        print("   ", sorted(f))
    exposed = sorted({abs(l) for f in residual for l in f})
    print(f"exposed input vars = {len(exposed)} of {len(invars)} -> 2^{len(exposed)}={2**len(exposed)}")
    # enumerate exposed
    sols = []
    for bits in itertools.product([0, 1], repeat=len(exposed)):
        a = dict(zip(exposed, bits))
        if eval_clauses_on(residual, a):
            sols.append(a)
    print(f"#residual models over exposed = {len(sols)}")
    for a in sols:
        print("   ", a)
    # check propagation forces bits (no enumeration)
    _, forced = unit_prop(residual, {})
    print(f"unit-prop forced on residual alone: {forced}")
    # compare models' exposed-bits to true preimage
    tproj = {invars[i]: preimgs[0][i] for i in range(len(invars))}
    match = all(all(a[v] == tproj[v] for v in exposed) for a in sols)
    print("all residual models match true input on exposed bits:", match)
    # are the free input bits actually covered? (does residual pin the rest?)
    covered = set(exposed)
    print("input bits NOT in residual (free/irrelevant to this output):",
          sorted(set(invars) - covered))


if __name__ == "__main__":
    main(3, 2, 3)
