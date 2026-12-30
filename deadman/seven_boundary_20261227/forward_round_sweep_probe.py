"""Forward round-sweep probe (2026-12-27): does projecting each SHA round out,
keeping only the 8 state words (+ message) as boundary, keep the residual O(1)
words with polynomial cumulative cost?

Model: one SHA-256 compression, message block CONSTANT, initial state H
SYMBOLIC (8 words = 256 symbolic bits). After r rounds, produce the 8 output
state words. We eliminate internal gate variables round by round while keeping
the 8 live state word-vectors as the boundary, and measure:
  - boundary word-count (should stay 8),
  - number of residual clauses over the boundary (the carried residue),
  - per-round and cumulative elimination frontier (cost).

If boundary stays ~8 words and residual clauses stay bounded while cost grows
polynomially in r, the owner's recursive build is validated for SHA.
"""
import sys

sys.dont_write_bytecode = True
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "lab", "rfc6979lab"))

from collections import defaultdict  # noqa: E402
import sha256_cnf as S  # noqa: E402


def build_one_compression(r):
    """Build SHA compress with symbolic H (8 words), constant message, r rounds.
    Return CNF, the 8 input-word var lists, the 8 output-word var lists."""
    c = S.CNF()
    H = [[c.var() for _ in range(32)] for _ in range(8)]
    block = [S.word_of_int(0x11111111 * (i + 1)) for i in range(16)]
    out = S.compress(c, H, block, rounds=r)
    return c, H, out


def project_boundary(c, keep_vars):
    """Bucket-eliminate all vars NOT in keep_vars (reverse order); return the
    residual factor scopes (over keep_vars only) and max frontier width."""
    keep = set(keep_vars)
    facs = [frozenset(abs(l) for l in cl) for cl in c.clauses]
    live = [True] * len(facs)
    occ = defaultdict(set)
    for i, f in enumerate(facs):
        for v in f:
            occ[v].add(i)
    maxfront = 0
    for v in range(c.n, 1, -1):
        if v in keep:
            continue
        fs = [i for i in occ[v] if live[i]]
        if not fs:
            continue
        scope = set()
        for i in fs:
            scope |= facs[i]
        scope.discard(v)
        if len(scope) > maxfront:
            maxfront = len(scope)
        ni = len(facs)
        facs.append(frozenset(scope))
        live.append(True)
        for i in fs:
            live[i] = False
            for w in facs[i]:
                occ[w].discard(i)
        for w in scope:
            occ[w].add(ni)
    fin = [facs[i] for i in range(len(facs)) if live[i] and len(facs[i]) > 0]
    return maxfront, fin


if __name__ == "__main__":
    print("=" * 78)
    print("FORWARD ROUND-SWEEP: symbolic H (8 words), constant msg, r rounds")
    print(f"{'r':>3} {'vars':>8} {'boundaryWords':>13} {'residualFac':>11} "
          f"{'residualVars':>12} {'frontier':>9} {'time':>6}")
    import time
    # boundary = 8 input state words + 8 output state words (256 in-bit + out)
    for r in (1, 2, 4, 8, 16):
        t = time.time()
        c, H, out = build_one_compression(r)
        keep = [v for w in H for v in w] + [v for w in out for v in w]
        mf, fin = project_boundary(c, keep)
        res_vars = set()
        for f in fin:
            res_vars |= f
        bnd_words = (len(keep)) / 32.0
        print(
            f"{r:>3} {c.n:>8} {bnd_words:>13.1f} {len(fin):>11} "
            f"{len(res_vars):>12} {mf:>9} {time.time()-t:>5.1f}s",
            flush=True,
        )
