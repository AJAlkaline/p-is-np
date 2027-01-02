"""End-to-end demos for unlimited_sword.

1. 4-bit ARX round  ((x + y) <<< 1) ^ z = out    -> unique x via Hensel ladder
2. 4-bit ARX round  ((x + y) <<< 1) & z = out    -> 4 solutions (masked bits)
3. The AND-gate shift-row example from the design note (g = 4x2 + 8x3 + 4 mod 16)
4. 32-bit ARX round recovery
"""
from __future__ import annotations

import random
import sys
import time

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(__file__)))

from unlimited_sword import Circuit, Poly, UnlimitedSword, resolve, shift_family


def arx_round(n: int, y: int, z: int, out: int, mixer: str) -> tuple[Circuit, list[int]]:
    c = Circuit()
    x = c.new_word(n, "x")
    yw = c.const_word(y, n, "y")
    zw = c.const_word(z, n, "z")
    s = c.add_mod(x, yw, "s")
    r = Circuit.rotl(s, 1)
    if mixer == "xor":
        o = c.xor(r, zw, "out")
    else:
        o = c.and_(r, zw, "out")
    c.fix(o, out)
    c.decision_order = list(x)
    return c, x


def demo_xor4():
    print("=== 1. 4-bit ARX, XOR mixer: y=6, z=5, out=3 ===")
    c, x = arx_round(4, 6, 5, 3, "xor")
    eng = UnlimitedSword(c, verbose=False)
    sols = list(eng.solutions())
    print("solutions for x:", [Circuit.value(x, s) for s in sols])
    print("stats:", dict(eng.stats))
    st = UnlimitedSword(c).propagate_only()
    print("x fully determined by root propagation (no branching)?",
          all(v in st.assignment for v in x))


def demo_and4():
    print("\n=== 2. 4-bit ARX, AND mixer: y=6, z=5, out=4 ===")
    c, x = arx_round(4, 6, 5, 4, "and")
    eng = UnlimitedSword(c)
    sols = sorted(Circuit.value(x, s) for s in eng.solutions())
    print("solutions for x:", sols, "(expected [0, 1, 12, 13])")
    print("stats:", dict(eng.stats))


def demo_shift_rows():
    print("\n=== 3. Shift-row lattice on g = 4*y2 + 8*y3 + 4  (mod 16), t=2 ===")
    g = Poly.var(2) * 4 + Poly.var(3) * 8 + 4
    rows, N = shift_family(g, r=4, t=2)
    for i, alpha, p in rows:
        print(f"  i={i} alpha={sorted(alpha)}: {p}  (mod {N})")
    for centered in (True, False):
        res = resolve(g, r=4, t=2, centered=centered)
        print(f"  centered={centered}: method={res.method} omega={res.omega} "
              f"rows={res.num_rows} short={res.num_short} "
              f"log2det={res.log2_det:.1f} log2HG={res.log2_hg_bound:.1f} "
              f"gemini_bound={res.gemini_bound_ok} -> {res.solutions}")


def demo_32bit(mixer: str, seed: int = 7):
    rng = random.Random(seed)
    n = 32
    x0 = rng.getrandbits(n)
    y = rng.getrandbits(n)
    z = rng.getrandbits(n)
    s = (x0 + y) % (1 << n)
    r = ((s << 1) | (s >> (n - 1))) & ((1 << n) - 1)
    out = (r ^ z) if mixer == "xor" else (r & z)
    print(f"\n=== 4. {n}-bit ARX, {mixer.upper()} mixer (secret x = {x0:#010x}) ===")
    c, x = arx_round(n, y, z, out, mixer)
    eng = UnlimitedSword(c)
    t0 = time.perf_counter()
    if mixer == "xor":
        sol = eng.solve()
        print(f"recovered x = {Circuit.value(x, sol):#010x} in {time.perf_counter()-t0:.3f}s")
    else:
        sols = list(eng.solutions(limit=5))
        print(f"first {len(sols)} solutions in {time.perf_counter()-t0:.3f}s: "
              f"{[hex(Circuit.value(x, s)) for s in sols]}")
        print("expected multiplicity: 2^%d" % (n - bin(z).count("1")))
    print("stats:", dict(eng.stats))


if __name__ == "__main__":
    demo_xor4()
    demo_and4()
    demo_shift_rows()
    demo_32bit("xor")
    demo_32bit("and")
