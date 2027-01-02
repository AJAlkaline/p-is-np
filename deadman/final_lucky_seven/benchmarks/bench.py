"""Scaling benchmark for unlimited_sword.

Workloads (all with secret x recovered from known y, z, out):

  xor-round    ((x + y) <<< 1) ^ z = out            propagation-only path
  xor-chain-R  R stacked rounds, fresh y_i, z_i      propagation-only, deeper
  and-first    ((x + y) <<< 1) & z = out, 1st sol    search path (many sols)
  xy-sum-xor   x + y = S, x ^ y = D (both unknown)   search path, 1st sol

Micro-benchmarks:

  gf2-insert   cost of GF2System.add_row vs. number of variables
  coppersmith  resolve() vs. number of local variables u (omega = 2^u)

Prints a table and least-squares log-log slopes (empirical exponent).
"""
from __future__ import annotations

import math
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unlimited_sword import Circuit, GF2System, Poly, UnlimitedSword, resolve

MASK = lambda n: (1 << n) - 1


def rotl(v, k, n):
    return ((v << k) | (v >> (n - k))) & MASK(n)


def build_xor_chain(n, rounds, rng):
    c = Circuit()
    x = c.new_word(n, "x")
    x0 = rng.getrandbits(n)
    cur_bits, cur_val = x, x0
    for i in range(rounds):
        y, z = rng.getrandbits(n), rng.getrandbits(n)
        s = c.add_mod(cur_bits, c.const_word(y, n, f"y{i}"), f"s{i}")
        o = c.xor(Circuit.rotl(s, 1), c.const_word(z, n, f"z{i}"), f"o{i}")
        cur_val = rotl((cur_val + y) & MASK(n), 1, n) ^ z
        cur_bits = o
    c.fix(cur_bits, cur_val)
    c.decision_order = list(x)
    return c, x, x0


def build_and_round(n, rng):
    c = Circuit()
    x = c.new_word(n, "x")
    x0, y, z = rng.getrandbits(n), rng.getrandbits(n), rng.getrandbits(n)
    s = c.add_mod(x, c.const_word(y, n, "y"), "s")
    o = c.and_(Circuit.rotl(s, 1), c.const_word(z, n, "z"), "o")
    c.fix(o, rotl((x0 + y) & MASK(n), 1, n) & z)
    c.decision_order = list(x)
    return c, x, x0


def build_xy_sum_xor(n, rng):
    c = Circuit()
    x = c.new_word(n, "x")
    y = c.new_word(n, "y")
    x0, y0 = rng.getrandbits(n), rng.getrandbits(n)
    s = c.add_mod(x, y, "s")
    d = c.xor(x, y, "d")
    c.fix(s, (x0 + y0) & MASK(n))
    c.fix(d, x0 ^ y0)
    c.decision_order = list(x) + list(y)
    return c, x, x0


def build_arx_keyrec(n, rounds, rng, alpha=3, beta=2):
    """Key recovery through R generic ARX Feistel rounds with one reused key:
         x <- ((x >>> a) + y) ^ k ;   y <- (y <<< b) ^ x
    Plaintext (x0, y0) and ciphertext both known, n-bit key k unknown.
    Unlike state recovery (which is round-by-round invertible), this is the
    hard case: for R >= 2 the key enters non-linearly via the adder carries."""
    c = Circuit()
    k = c.new_word(n, "k")
    k0 = rng.getrandbits(n)
    x0, y0 = rng.getrandbits(n), rng.getrandbits(n)
    xb, yb = c.const_word(x0, n, "x0"), c.const_word(y0, n, "y0")
    xv, yv = x0, y0
    for i in range(rounds):
        s = c.add_mod(Circuit.rotr(xb, alpha), yb, f"s{i}")
        xb = c.xor(s, k, f"x{i+1}")
        yb = c.xor(Circuit.rotl(yb, beta), xb, f"y{i+1}")
        xv = ((rotl(xv, n - alpha, n) + yv) & MASK(n)) ^ k0
        yv = rotl(yv, beta, n) ^ xv
    c.fix(xb, xv)
    c.fix(yb, yv)
    c.decision_order = list(k)
    return c, k, k0


def timed(fn, repeats=3):
    best = math.inf
    for _ in range(repeats):
        t0 = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t0)
    return best, out


def slope(xs, ys):
    lx = [math.log2(v) for v in xs]
    ly = [math.log2(v) for v in ys]
    mx, my = sum(lx) / len(lx), sum(ly) / len(ly)
    num = sum((a - mx) * (b - my) for a, b in zip(lx, ly))
    den = sum((a - mx) ** 2 for a in lx)
    return num / den if den else float("nan")


def run_family(name, sizes, builder, solve, repeats=3):
    print(f"\n--- {name} ---")
    print(f"{'n':>6} {'time[s]':>10} {'decisions':>10} {'conflicts':>10} {'ratio':>7}")
    times = []
    prev = None
    for n in sizes:
        rng = random.Random(1234 + n)
        c, x, x0 = builder(n, rng)

        def once():
            eng = UnlimitedSword(c)
            sol = solve(eng)
            return eng, sol

        t, (eng, sol) = timed(once, repeats)
        assert sol is not None
        times.append(t)
        ratio = f"{t / prev:.2f}" if prev else ""
        prev = t
        print(f"{n:>6} {t:>10.4f} {eng.stats['decisions']:>10} {eng.stats['conflicts']:>10} {ratio:>7}")
    print(f"empirical exponent (log-log slope): {slope(sizes, times):.2f}")
    return times


def bench_gf2():
    print("\n--- gf2-insert: add N random rows over N vars (full RREF) ---")
    print(f"{'N':>6} {'time[s]':>10} {'per-row[us]':>12}")
    sizes = [64, 128, 256, 512, 1024, 2048]
    times = []
    for N in sizes:
        rng = random.Random(N)
        rows = [(rng.getrandbits(N) | 1, rng.getrandbits(1)) for _ in range(N)]

        def once():
            g = GF2System()
            for m, r in rows:
                try:
                    g.add_row(m, r)
                except Exception:
                    pass
            return g

        t, _ = timed(once, 2)
        times.append(t)
        print(f"{N:>6} {t:>10.4f} {1e6 * t / N:>12.1f}")
    print(f"empirical exponent: {slope(sizes, times):.2f}  (theory: N rows x N pivots x N/64 words = N^3/64)")


def bench_coppersmith():
    print("\n--- coppersmith resolve(): random degree-2 g in u vars, r=8, t=2 ---")
    print(f"{'u':>3} {'omega':>6} {'time[s]':>10} {'method':>16}")
    us = [1, 2, 3, 4, 5, 6]
    times = []
    for u in us:
        rng = random.Random(u)
        vs = list(range(u))
        # draw random quadratics until one has a *unique* Boolean root mod 2^8
        for _attempt in range(2000):
            g = Poly.const(0)
            for i in vs:
                g = g + Poly.var(i) * rng.randrange(1, 256)
            for _ in range(u):
                a, b = rng.sample(vs, 2) if u > 1 else (0, 0)
                g = g + Poly.var(a) * Poly.var(b) * rng.randrange(1, 256)
            root = {v: rng.getrandbits(1) for v in vs}
            g = g - g.evaluate(root)
            roots = resolve(g, 8, 2, use_lattice=False).solutions
            if len(roots) == 1:
                break
        else:
            print(f"{u:>3} {'--':>6} {'(no unique-root sample found)':>30}")
            continue
        t, res = timed(lambda: resolve(g, 8, 2, enum_max_vars=0), 1)
        times.append(t)
        print(f"{u:>3} {res.omega:>6} {t:>10.4f} {res.method:>16}")
    print(f"empirical exponent in u: {slope(us, times):.2f}  (omega = 2^u, LLL ~ omega^4..5 -> exponential in u)")


if __name__ == "__main__":
    sizes = [8, 16, 32, 64, 128, 256]
    run_family("xor-round (propagation only)", sizes, lambda n, r: build_xor_chain(n, 1, r), lambda e: e.solve())
    run_family("xor-chain-4 (4 stacked rounds)", sizes, lambda n, r: build_xor_chain(n, 4, r), lambda e: e.solve())
    run_family("and-first (first of 2^k solutions)", sizes, build_and_round, lambda e: e.solve(), repeats=2)
    run_family("xy-sum-xor (x,y unknown; first sol)", sizes, build_xy_sum_xor, lambda e: e.solve(), repeats=2)
    bench_gf2()
    bench_coppersmith()
    if "--hard" in sys.argv:
        for R in (2, 3, 4):
            run_family(f"arx-keyrec-{R} (unknown key, {R} rounds, known pt/ct; first sol)",
                       [4, 6, 8, 10, 12, 14, 16],
                       lambda n, r, R=R: build_arx_keyrec(n, R, r), lambda e: e.solve(), repeats=1)
