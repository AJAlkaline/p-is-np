#!/usr/bin/env python3
"""selfsim.py — is the width-2b formula just the width-b circuit plus a
remainder? Clause-level self-similarity across the ECDSA ladder.

The question (user's scale-invariance intuition): if b8 is solved, is
b16 the b8 structure plus a cancellable residue? Three measurements:

Stage 1 (tiling / symmetry): the static gate library (clause width x
sign patterns), the canonical depth-2 local-context library (comparable
across formulas, so |ctx(b) and ctx(2b)| tests whether b8's local
patterns literally recur inside b16), and full WL color refinement —
if the formula had exact automorphism symmetry, WL would stabilize at
few colors; if the per-position constants fingerprint every site, it
goes (near-)discrete.

Stage 2 (wrap coupling): pure constant arithmetic, no CNF. Output bit t
of the accumulated signature sums depends on key bit d_j only through
the set bits of cD[j] = (r*2^j) mod n — carries flow up, never down —
so lsb(cD[j]) is the shallowest position d_j touches. Clean shifts
(r*2^j < n, no mod wrap) inject at position j; wrapped coefficients
inject near position 0. If every key bit injects into the low half,
no "low cone" decoupled from the high key bits exists at any width.

Stage 3 (cancellation): plant the true LOW (resp. HIGH) half of d —
what solving the smaller rung would hand you — propagate to the
fixpoint, and dissect the residual: clause/var survival, and the
connected components of its variable-incidence graph. If the low-half
solve canceled real structure the residual would fragment; if the wrap
couples everything it stays one component. The HIGH-plant row is the
control (it prunes 2x/bit in the tree law — does it also fragment the
formula?).

RESULT (2026-12-07, f=1.0):
  stage 3 (cancel): every residual is ONE connected component spanning
    all surviving clauses; b16-low8 = 28.4k clauses (larger than the
    whole b8 formula, 20.0k) with all 8 unplanted d-bits free; the
    high-plant residual is LARGER (33.1k) yet easier (tree law 2x/bit
    vs 1.7x/bit) — residual size does not track difficulty.
  stage 2 (wrap): median key/nonce coefficient injects at bit 0; half
    inject below b/2; clean unwrapped shifts decay 25% (b8) -> 12%
    (b20). No low cone decoupled from high key bits at any width.
  stage 1 (tiling): gate library = 6 clause shapes at every width;
    depth-2 local contexts 235 -> 506 (b8 -> b20) but only 23% of
    b8's contexts recur in b16; WL refinement 99.1-99.7% discrete in
    19-24 rounds — no exact symmetry to quotient by.
VERDICT: b16 is NOT b8 plus a cancellable remainder. The only thing
shared across widths is the six-shape gate library.

  python selfsim.py   # stage 3 (b=8/12/16), stage 2 + 1 (b=8..20)
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

F = 1.0  # full linear-layer disclosure, matching the headline ladder cells


# ---------------------------------------------------------------------
# Stage 1: WL color refinement on the signed bipartite incidence graph
# ---------------------------------------------------------------------
def _remap(cols):
  ids = {}
  out = []
  for x in cols:
    i = ids.get(x)
    if i is None:
      i = ids[x] = len(ids)
    out.append(i)
  return out, ids


def build_occ(cls, nv):
  occ = [[] for _ in range(nv)]
  for c, clause in enumerate(cls):
    for v, s in clause:
      occ[v].append((c, s))
  return occ


def local_sigs(cls, occ):
  """Canonical depth-1/depth-2 neighborhood signatures (built only from
  base tuples, so they are comparable ACROSS formulas): the static gate
  library (clause width x sign patterns) and the local clause-context
  library (one refinement deep)."""
  cshape = [(len(cl), sum(1 for _, s in cl if not s)) for cl in cls]
  vshape = [tuple(sorted((cshape[c], s) for c, s in ov)) for ov in occ]
  ctx = [(cshape[c], tuple(sorted((vshape[v], s) for v, s in cl)))
         for c, cl in enumerate(cls)]
  return set(cshape), set(ctx)


def wl_colors(cls, occ, max_rounds=64):
  """Stable WL-1 coloring; returns (n_var_colors, n_clause_colors,
  init_clause_colors, rounds, clause_color_signatures,
  clause_class_sizes)."""
  csig = [(len(cl), sum(1 for _, s in cl if not s)) for cl in cls]
  ccol, cmap = _remap(csig)
  init_cc = len(cmap)
  vcol, vmap = _remap([(0, tuple(sorted((ccol[c], s) for c, s in occ[v])))
                       for v in range(len(occ))])
  rounds = 0
  for rounds in range(1, max_rounds + 1):
    csig = [(ccol[c], tuple(sorted((vcol[v], s) for v, s in cl)))
            for c, cl in enumerate(cls)]
    ccol, cmap2 = _remap(csig)
    vsig = [(vcol[v], tuple(sorted((ccol[c], s) for c, s in occ[v])))
            for v in range(len(occ))]
    vcol, vmap2 = _remap(vsig)
    if len(cmap2) == len(cmap) and len(vmap2) == len(vmap):
      break
    cmap, vmap = cmap2, vmap2
  sizes = [0] * len(cmap)
  for c in ccol:
    sizes[c] += 1
  return len(vmap), len(cmap), init_cc, rounds, set(csig), sorted(
      sizes, reverse=True)


# ---------------------------------------------------------------------
# Stage 2: wrap-coupling profile from the constants alone
# ---------------------------------------------------------------------
def lsb(x):
  return (x & -x).bit_length() - 1 if x else -1


def wrap_profile(b, inst):
  p, G, n, d, sigs, hs, ks = inst
  tot = cleanD = cleanK = inj0 = inj_lo = 0
  lsbs = []
  for (r, s) in sigs:
    for j in range(b):
      cD = (r << j) % n
      cK = (s << j) % n
      tot += 2
      cleanD += (r << j) < n
      cleanK += (s << j) < n
      l0 = lsb(cD) == 0 or lsb(cK) == 0
      inj0 += l0
      lsbs.append((lsb(cD), lsb(cK)))
      if lsb(cD) < b // 2 or lsb(cK) < b // 2:
        inj_lo += 1
  med = sorted(min(a, c) for a, c in lsbs)[len(lsbs) // 2]
  return dict(total=tot, clean=cleanD + cleanK, inj0=inj0,
              inj_lo=inj_lo, med_lsb=med)


# ---------------------------------------------------------------------
# Stage 3: cancellation residual after planting a true half of d
# ---------------------------------------------------------------------
def cancel_residual(b, inst, half):
  cnf, dv = L.build(b, F, inst)
  pos, neg, all_c, nv = L.pack(cnf.cls, cnf.nv)
  d_true = inst[3]
  rng = range(b // 2) if half == "low" else range(b // 2, b)
  known = 0
  vals = 0
  for j in rng:
    known |= 1 << dv[j]
    vals |= ((d_true >> j) & 1) << dv[j]
  t0 = time.perf_counter()
  out = jacsat.propagate(pos, neg, all_c, nv, [], known, vals)
  assert out is not None, "true planting must never conflict"
  known2, vals2, unsat = out  # unsat != 0 is the point: it's the residual
  prop_sec = time.perf_counter() - t0

  res_vars_of = []
  res_cls = 0
  for clause in cnf.cls:
    sat = False
    for v, s in clause:
      if (known2 >> v) & 1 and ((vals2 >> v) & 1) == int(s):
        sat = True
        break
    if not sat:
      res_cls += 1
      res_vars_of.append([v for v, _ in clause if not (known2 >> v) & 1])

  # union-find over free vars co-occurring in residual clauses
  parent = {}

  def find(x):
    while parent[x] != x:
      parent[x] = parent[parent[x]]
      x = parent[x]
    return x

  def union(x, y):
    rx, ry = find(x), find(y)
    if rx != ry:
      parent[rx] = ry

  for vs in res_vars_of:
    for v in vs:
      if v not in parent:
        parent[v] = v
    for v in vs[1:]:
      union(vs[0], v)

  comp_vars = {}
  for v in parent:
    r = find(v)
    comp_vars[r] = comp_vars.get(r, 0) + 1
  comp_cls = {}
  for vs in res_vars_of:
    if vs:
      r = find(vs[0])
      comp_cls[r] = comp_cls.get(r, 0) + 1

  tb = (2 * b + 2).bit_length()
  nfree_d = sum(1 for j in range(b) if not (known2 >> dv[j]) & 1)
  big = max(comp_vars, key=lambda r: comp_vars[r]) if comp_vars else None
  return dict(m0=len(cnf.cls), nv0=nv, planted=b // 2,
              derived=known2.bit_count() - (b // 2),
              res_cls=res_cls, res_vars=len(parent),
              ncomp=len(comp_vars),
              big_vars=comp_vars.get(big, 0), big_cls=comp_cls.get(big, 0),
              free_d=nfree_d, prop_sec=prop_sec,
              singletons=sum(1 for r in comp_vars if comp_vars[r] == 1))


def main():
  widths12 = (8, 12, 16, 20)  # b24 excluded: pick_curve's per-x BSGS
  # order hunt at 2^24 costs minutes; nothing essential rides on it

  print("== stage 3: cancellation residual (plant true half of d) ==")
  print("b,half,planted,derived,residual_cls,residual_vars,components,"
        "largest_vars,largest_cls,singletons,free_d,prop_sec")
  for b in (8, 12, 16):
    inst = L.gen_instance(b)
    for half in ("low", "high"):
      r = cancel_residual(b, inst, half)
      print("%d,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%.2f"
            % (b, half, r["planted"], r["derived"], r["res_cls"],
               r["res_vars"], r["ncomp"], r["big_vars"], r["big_cls"],
               r["singletons"], r["free_d"], r["prop_sec"]), flush=True)

  print("\n== stage 2: wrap coupling (constants only) ==")
  print("b,coeffs,clean_shifts,inject_at_bit0,inject_below_b/2,median_lsb")
  for b in widths12:
    inst = L.gen_instance(b)
    w = wrap_profile(b, inst)
    print("%d,%d,%d,%d,%d,%d"
          % (b, w["total"], w["clean"], w["inj0"], w["inj_lo"],
             w["med_lsb"]), flush=True)

  print("\n== stage 1: tiling / symmetry (f=%.1f) ==" % F)
  print("b,vars,clauses,gate_lib,ctx_lib,wl_vcolors,wl_ccolors,rounds,"
        "discreteness")
  ctx_by_b = {}
  for b in widths12:
    inst = L.gen_instance(b)
    cnf, dv = L.build(b, F, inst)
    occ = build_occ(cnf.cls, cnf.nv)
    static_s, ctx_s = local_sigs(cnf.cls, occ)
    ctx_by_b[b] = (static_s, ctx_s)
    t0 = time.perf_counter()
    nvc, ncc, init_cc, rounds, csig, sizes = wl_colors(cnf.cls, occ)
    el = time.perf_counter() - t0
    print("%d,%d,%d,%d,%d,%d,%d,%d,%.3f  (%.1fs)"
          % (b, cnf.nv, len(cnf.cls), len(static_s), len(ctx_s), nvc, ncc,
             rounds, ncc / len(cnf.cls), el), flush=True)
  print("local-context nesting: |ctx(8) and ctx(16)| / |ctx(8)|")
  a = ctx_by_b[8][1]
  c = ctx_by_b[16][1]
  print("b=8 -> 16: %d/%d (%.2f); gate library shared: %s"
        % (len(a & c), len(a), len(a & c) / len(a),
           ctx_by_b[8][0] <= ctx_by_b[16][0]))


if __name__ == "__main__":
  main()
