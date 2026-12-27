"""DYNAMIC WIDTH probe: the one unmeasured number.

Build the full verifier CNF for ONE real signature (rounds=64, all d bits,
z pinned, d the only free input). Run EXACT bucket elimination (same as
consolidation.solve) but instrument it: at each eliminated variable record
  - current factor count / live variable set size (the dynamic frontier)
  - the bucket scope (new factor's scope) = local width
  - a cheap BDD node-count proxy for that bucket's residual
Decide: is the DYNAMIC live set small (runnable) or ~256+ (poly but 2^256)?
"""
import sys, time
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
sys.path.insert(0, r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman\lab\rfc6979lab")
try:
    from rfc6979lab import circuit, consolidation
except Exception:
    import circuit, consolidation
import random

# pick a real-ish signature row (use circuit's expectations). Use a planted d,z.
random.seed(1)
d = random.randrange(1, 2**256)
z = random.randrange(1, 2**256)
# build ONE sig, rounds=64, d free, z pinned. Need meta/public/truth.
meta = {"d": d}
public = [{"z": z}]
# truth must carry c and k etc; for a WIDTH probe we can use pin_full False and
# just need the CNF shape (k free via DRBG). Provide minimal truth.
# Build with pin_d=False so d is the free input.
build = circuit.build
try:
    c = build(meta, public, [{}], core="rfc6979", rounds=64, pin_d=False, m=1)
except Exception as e:
    print("build failed (needs truth fields):", e)
    # fall back: generate truth via derive/real corpus
    raise
cnf = c["cnf"]
nclauses = len(cnf.clauses)
nvar = max((abs(l) for cl in cnf.clauses for l in cl), default=0)
d_lits = set(c["d_lits"])
print(f"CNF: {nvar} vars, {nclauses} clauses, d_lits={len(d_lits)}", flush=True)

# factors from clauses (scope = vars in clause). Use consolidation.cnf_factors.
factors = consolidation.cnf_factors(nvar, cnf.clauses)
print(f"factors: {len(factors)}", flush=True)

# Affine d-first order: eliminate d-bits (0..255) FIRST, then the rest ascending
# by index (min-index surrogate; min-fill is expensive at this size).
dset = sorted(1 + i for i in range(256))  # d_lits are var ids; assume d = first 256 vars 1..256
order = list(dset) + [v for v in range(257, nvar + 1)]
# but d_lits may not be 1..256; use actual
d_ids = sorted(c["d_lits"])
das = set(d_ids)
order = d_ids + [v for v in range(1, nvar + 1) if v not in das]

# Instrumented bucket elimination (scopes only; no truth tables) to get widths.
# We track each factor as a set (scope) + id. Exact projection drops eliminated var.
from collections import defaultdict
live_factors = [set(f) for f in factors]  # scopes only (cheap proxy; ignores semantic)
# Danger: this loses semantics (UNSAT detection) but WIDTH is what we want.
# Track max live var-set and per-bucket new scope.
pos = 0
scopes = live_factors
max_scope = 0
max_live = 0
widths = []
t0 = time.time()
elim = set()
# bucket index: var -> factor ids containing it
occ = defaultdict(set)
for fi, sc in enumerate(scopes):
    for v in sc:
        occ[v].add(fi)
alive = [True] * len(scopes)
for var in order:
    if var in elim: continue
    # gather alive factors containing var
    bucket = [fi for fi in occ[var] if alive[fi]]
    if not bucket:
        elim.add(var); continue
    scope = set()
    for fi in bucket:
        scope |= scopes[fi]
    scope.discard(var)
    # new factor
    for fi in bucket: alive[fi] = False
    nf = set(scope)
    nf_id = len(scopes); scopes.append(nf); alive.append(True)
    for v in nf: occ[v].add(nf_id)
    elim.add(var)
    w = len(scope)
    widths.append(w)
    if w > max_scope:
        max_scope = w
        max_scope_at = var
    livevar = set().union(*[scopes[fi] for fi in range(len(scopes)) if alive[fi]]) if any(alive) else set()
    if len(livevar) > max_live:
        max_live = len(livevar)

print(f"eliminated {len(order)} vars in {time.time()-t0:.1f}s", flush=True)
print(f"max bucket scope (static elimination width) = {max_scope} at var {max_scope_at}", flush=True)
print(f"max LIVE variable set (dynamic frontier)     = {max_live}", flush=True)
print(f"median bucket scope = {sorted(widths)[len(widths)//2] if widths else 'NA'}", flush=True)
print(f"final factors alive = {sum(alive)}", flush=True)
