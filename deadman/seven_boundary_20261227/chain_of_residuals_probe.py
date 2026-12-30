"""Chain of valid residuals -- correct, fast version (owner insight #2).

Determined R-round RFC6979 nonce circuit (output pinned to the true nonce for a
known d; z pinned; d the only free input). Walk d-bits MSB-first, fixing each to
its true value (valid chain), unit-propagate to fixpoint (event-driven), and
report at each step:
   liveVars : distinct vars still in unresolved clauses,
   clauses  : unresolved clauses (not yet satisfied, not yet falsified),
   multiD   : unresolved clauses touching >=2 still-free d-bits (the owner's
              'irreducible' cross-boundary constraints; claim: <=7),
   dFree    : still-free d-bits.

If the owner is right, after each decision the residual collapses to a small
frontier and multiD stays bounded, so the chain is O(1)/step (no ROBDD blowup).
"""
import sys

sys.dont_write_bytecode = True
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lab"))

from collections import defaultdict, deque  # noqa: E402
from rfc6979lab.sha256_cnf import CNF, nonce_cnf, rfc6979_rounds_py  # noqa: E402


def build(R=1, dtrue=0x1234567890abcdef112233445566778899aabbccddeeff0011223344556677, msg=0x1234):
    zb = msg.to_bytes(32, "big")
    kref = rfc6979_rounds_py(dtrue, zb, R)
    c = CNF()
    dbits = [c.var() for _ in range(256)]
    zbits = [(msg >> (255 - j)) & 1 for j in range(256)]
    out = nonce_cnf(c, dbits, zbits, rounds=R, core="rfc6979")
    for bi, byte in enumerate(out):
        for j, lit in enumerate(byte):
            bitval = (kref[bi] >> (7 - j)) & 1
            c.add_clause([lit if bitval else -lit])
    return c, dbits, dtrue, kref


def walk(R=1, time_budget=200.0, every=8):
    import time

    c, dbits, dtrue, kref = build(R)
    clauses = [list(cl) for cl in c.clauses]
    ncl = len(clauses)
    val = {}
    occ = defaultdict(list)
    for ci, cl in enumerate(clauses):
        for lit in cl:
            occ[lit].append(ci)
    satcnt = [0] * ncl
    live = [1] * ncl  # 1 if not yet satisfied
    free_d = set(dbits)
    t0 = time.time()

    # unresolved-clause tracking via 'active set'; use sets for correctness
    # active = clauses not yet satisfied (may be unit or >1)
    # We recompute frontier by scanning active set each report; propagation loops
    # only touch affected clauses.

    def assign_lit(lit):
        """assign and propagate; returns unsat flag."""
        stack = deque([lit])
        while stack:
            l = stack.popleft()
            v = abs(l)
            b = 1 if l > 0 else 0
            if v in val:
                if val[v] != b:
                    return True
                continue
            val[v] = b
            free_d.discard(v)
            # clauses containing l become satisfied
            for ci in occ[l]:
                if live[ci]:
                    live[ci] = 0
            # clauses containing -l lose a literal; check if unit
            for ci in occ[-l]:
                if not live[ci]:
                    continue
                un = [x for x in clauses[ci] if abs(x) not in val]
                if not un:
                    return True
                if len(un) == 1:
                    stack.append(un[0])
        return False

    # pin output (constants) -- they are literal 0/1 already folded by CNF;
    # but gate outputs are vars, so pin them:
    # Actually out literals are gate output vars; pin to kref bits:
    # (build already added clauses pinning them, so fine)

    def frontier():
        lv = set()
        multi = 0
        act = 0
        for ci in range(ncl):
            if not live[ci]:
                continue
            act += 1
            for x in clauses[ci]:
                lv.add(abs(x))
            dh = {abs(x) for x in clauses[ci] if abs(x) in free_d}
            if len(dh) >= 2:
                multi += 1
        return len(lv), act, multi

    # fix any d-bit currently decided
    lv, act, multi = frontier()
    print(f"R={R}: vars={c.n} clauses={ncl} dtrue={dtrue:#x}")
    print(f"{'step':>4} {'liveVars':>9} {'activeCl':>9} {'multiD':>7} {'dFree':>6}")
    print(f"{'init':>4} {lv:>9} {act:>9} {multi:>7} {len(free_d):>6}")
    steps = 0
    for step, v in enumerate(dbits):
        if v in val:
            continue
        if time.time() - t0 > time_budget:
            print(f"  [budget hit after {steps} decisions]")
            break
        b = (dtrue >> (255 - step)) & 1
        un = assign_lit(v if b else -v)
        if un:
            print(f"  dtrue child UNSAT at step {step}")
            break
        steps += 1
        if steps % every == 0 or steps < 5:
            lv, act, multi = frontier()
            print(f"{step:>4} {lv:>9} {act:>9} {multi:>7} {len(free_d):>6}")
    lv, act, multi = frontier()
    print(f"FINAL live={lv} active={act} multiD={multi} dFree={len(free_d)} steps={steps} {time.time()-t0:.1f}s")


if __name__ == "__main__":
    print("=" * 70)
    walk(R=1)
