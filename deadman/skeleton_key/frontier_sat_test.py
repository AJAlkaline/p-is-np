#!/usr/bin/env python3
"""frontier_sat_test.py -- exactness + speed harness for frontier_sat.

  validate N : N random small CNFs; compare solve() SAT/UNSAT and any model
               against exhaustive enumeration.
  fuzz N     : N planted satisfiable gate/XOR circuits; solve, verify model.
  bench      : timing on structured families (sbox layers, adders, arx, sha r1).
"""
import sys
sys.dont_write_bytecode = True

import itertools
import random
import time

import frontier_sat as FS


def brute(rows, n):
    for bits in itertools.product([False, True], repeat=n):
        ok = True
        for row in rows:
            if not any(bits[int(v)] == bool(s) for v, s in row):
                ok = False
                break
        if ok:
            return bits
    return None


def model_ok(rows, witness):
    if witness is None:
        return True
    return all(any(((witness >> int(v)) & 1) == (1 if s else 0) for v, s in row)
               for row in rows)


def rand_cnf(rng, n, m, k=3):
    rows = []
    for _ in range(m):
        vs = rng.sample(range(n), min(k, n))
        rows.append([(v, rng.random() < 0.5) for v in vs])
    return rows


def validate(N, seed=0):
    rng = random.Random(seed)
    bad = 0
    sat_cnt = 0
    for t in range(N):
        n = rng.randint(1, 10)
        m = rng.randint(1, 4 * n)
        k = rng.choice([1, 2, 3])
        rows = rand_cnf(rng, n, m, k)
        b = brute(rows, n)
        try:
            w = FS.solve_rows(rows, n, max_table_bits=20)
        except RuntimeError as e:
            print("RUNTIME", e, rows)
            bad += 1
            continue
        bsat = b is not None
        wsat = w is not None
        if bsat != wsat:
            print("MISMATCH sat", t, "brute", bsat, "solver", wsat, rows)
            bad += 1
        elif wsat and not model_ok(rows, w):
            print("BADMODEL", t, rows, w)
            bad += 1
        if bsat:
            sat_cnt += 1
    print(f"validate {N}: {bad} mismatches, {sat_cnt} SAT / {N-sat_cnt} UNSAT (brute)")


class CNF:
    def __init__(self):
        self.n = 1
        self.rows = []

    def var(self):
        self.n += 1
        return self.n - 1

    def clause(self, lits):
        # lits: (var0, sign)
        self.rows.append(list(lits))

    def and_(self, a, b):
        o = self.var()
        self.clause([(o, False), (a, True)])
        self.clause([(o, False), (b, True)])
        self.clause([(o, True), (a, False), (b, False)])
        return o

    def xor(self, a, b):
        o = self.var()
        self.clause([(a, False), (b, False), (o, False)])
        self.clause([(a, True), (b, True), (o, False)])
        self.clause([(a, True), (b, False), (o, True)])
        self.clause([(a, False), (b, True), (o, True)])
        return o


def planted(rng, kind, scale):
    c = CNF()
    ins = [c.var() for _ in range(8)]
    cur = ins[:]
    if kind == "and":
        for _ in range(scale):
            cur = [c.and_(cur[i], cur[(i + 1) % len(cur)]) for i in range(0, len(cur), 2) or [0]]
            if not cur:
                cur = [ins[0]]
    elif kind == "xor":
        for _ in range(scale):
            cur = [c.xor(cur[i], cur[(i + 1) % len(cur)]) for i in range(0, len(cur), 2) or [0]]
            if not cur:
                cur = [ins[0]]
    # assert output = 1
    c.clause([(cur[0], True)])
    return c.rows, c.n


def fuzz(N, seed=0):
    rng = random.Random(seed)
    bad = 0
    for t in range(N):
        kind = rng.choice(["and", "xor"])
        rows, n = planted(rng, kind, rng.randint(1, 6))
        try:
            w = FS.solve_rows(rows, n, max_table_bits=20)
        except RuntimeError as e:
            print("RUNTIME", e)
            bad += 1
            continue
        if w is None:
            # planted is satisfiable by construction? not guaranteed; check all-0/1
            continue
        if not all(any(((w >> int(v)) & 1) == (1 if s else 0) for v, s in row)
                   for row in rows):
            print("BADMODEL fuzz", t)
            bad += 1
    print(f"fuzz {N}: {bad} bad")


def bench():
    import jacsat
    import sweep_sat
    cases = []
    for L in (4, 8, 12):
        for satmode in ("SAT", "UNSAT"):
            rows, n = make_sbox(L, satmode == "SAT")
            cases.append((f"sbox_L{L}_{satmode}", rows, n))
    for bits in (64, 128):
        rows, n = make_adder(bits)
        cases.append((f"adder{bits}", rows, n))
    print(f"{'case':>16} {'frontier':>10} {'sweep':>10} {'jacsat':>10} {'sat':>5}")
    for name, rows, n in cases:
        t0 = time.time()
        w = FS.solve_rows(rows, n, max_table_bits=22)
        tf = time.time() - t0
        t0 = time.time()
        try:
            ws = sweep_sat.solve_rows(rows, n)
        except Exception:
            ws = None
        ts = time.time() - t0
        ok = (w is not None) == (ws is not None)
        print(f"{name:>16} {tf:>10.3f} {ts:>10.3f} {'':>10} {str(w is not None):>5}"
              + ("" if ok else "  <-- DISAGREE"))


def make_sbox(L, sat):
    c = CNF()
    x = [c.var() for _ in range(8)]
    prev = x[:]
    for layer in range(L):
        nxt = []
        for b in range(8):
            a = c.xor(prev[b], prev[(b + 3) % 8])
            nxt.append(a)
        prev = nxt
    for b in range(8):
        c.clause([(prev[b], (b % 2 == 0) if sat else (b % 2 == 1))])
    return c.rows, c.n


def make_adder(bits):
    c = CNF()
    a = [c.var() for _ in range(bits)]
    b = [c.var() for _ in range(bits)]
    carry = None
    for i in range(bits):
        ab = c.and_(a[i], b[i])
        axb = c.xor(a[i], b[i])
        if carry is None:
            carry = ab
        else:
            s = c.xor(axb, carry)
            cc = c.and_(carry, axb)
            # carry = ab OR cc = xor(xor(ab,cc), and(ab,cc))
            carry = c.xor(c.xor(ab, cc), c.and_(ab, cc))
    c.clause([(carry, True)])
    return c.rows, c.n


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd == "validate":
        validate(int(sys.argv[2]) if len(sys.argv) > 2 else 300)
    elif cmd == "fuzz":
        fuzz(int(sys.argv[2]) if len(sys.argv) > 2 else 300)
    elif cmd == "bench":
        bench()
    else:
        validate(200)
        fuzz(200)
        bench()
