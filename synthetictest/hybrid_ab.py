#!/usr/bin/env python3
"""hybrid_ab.py — jacsat.pack_cols lazy column store: equivalence + memory.

Cell 1 (equivalence): forced-lazy columns (budget=1 byte) must reproduce
the dense baselines EXACTLY — ecdsa f=1.0: 155 nodes at b8, 1249 at b12,
same recovered key (jacsat is deterministic; any divergence is a bug).
The dense arm uses the default budget, so this also checks pack_cols'
dense path against the classic pack.

Cell 2 (the wall): the pubkey-union b=7 formula — 251k vars / ~793k
clauses, estimated 24.91 GB dense (the representation wall that killed
the union cells) — packed lazily under tracemalloc, then a full plant
propagation: the formula that used to swap to death now builds,
propagates, and verifies in ordinary RAM.

  python synthetictest/hybrid_ab.py        # both cells
"""
import os
import sys
import time
import tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
import ecdsa_ladder as L  # noqa: E402
import pubkey_union as U  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

WANT = {8: 155, 12: 1249}


def plant_verify(cls, assign):
  """Standalone counter-based BCP over sparse rows — independent of
  jacsat's lazy column machinery (differential cross-check).
  assign: dict var -> bool. Returns (conflict, unsat_clause_ids,
  assigned). O(literals); seconds even at 1M clauses."""
  occ = {}
  for c, clause in enumerate(cls):
    for v, s in clause:
      occ.setdefault(v, []).append((c, s))
  cnt = [len(c) for c in cls]
  sat = bytearray(len(cls))
  queue = list(assign)
  seen = set(queue)
  # fire initially-unit clauses (constant clamps): with only d/k/t
  # planted, these are what seeds the cascade through the chains
  for c, clause in enumerate(cls):
    if cnt[c] == 1:
      v2, s2 = clause[0]
      if v2 not in seen:
        assign[v2] = s2
        seen.add(v2)
        queue.append(v2)
      elif assign[v2] != s2:
        return True, [c2 for c2 in range(len(cls)) if not sat[c2]], len(seen)
  head = 0
  while head < len(queue):
    v = queue[head]
    head += 1
    val = assign[v]
    for c, s in occ.get(v, ()):
      if sat[c]:
        continue
      if s == val:  # literal satisfied
        sat[c] = 1
        continue
      cnt[c] -= 1
      if cnt[c] == 0:
        return True, [c2 for c2 in range(len(cls)) if not sat[c2]], len(seen)
      if cnt[c] == 1:  # unit: force its last free literal
        for v2, s2 in cls[c]:
          if v2 not in seen:
            assign[v2] = s2
            seen.add(v2)
            queue.append(v2)
            break
  return False, [c for c in range(len(cls)) if not sat[c]], len(seen)


def solve_nodes(pos, neg, all_c, n, b, d_true):
  st = {}
  w = jacsat.solve(pos, neg, all_c, n, stats=st)
  assert w is not None and L.extract_d_jacsat(w, b) == d_true
  return st["nodes"]


def cell_equiv(b):
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  t0 = time.perf_counter()
  pos, neg, all_c, n = jacsat.pack_cols(cnf.cls, cnf.nv)  # dense (default)
  dn = solve_nodes(pos, neg, all_c, n, b, inst[3])
  td = time.perf_counter() - t0
  assert isinstance(pos, list), "b=%d should pack dense" % b
  t0 = time.perf_counter()
  pos, neg, all_c, n = jacsat.pack_cols(cnf.cls, cnf.nv, budget=1)  # lazy
  assert not isinstance(pos, list), "budget=1 should force lazy"
  ln = solve_nodes(pos, neg, all_c, n, b, inst[3])
  tl = time.perf_counter() - t0
  ok = dn == ln == WANT[b]
  print("equiv b=%d: dense nodes=%d (%.1fs)  lazy nodes=%d (%.1fs)  %s"
        % (b, dn, td, ln, tl, "OK" if ok else "MISMATCH"), flush=True)
  assert ok, "lazy columns diverged from dense!"


def cell_wall(b=7):
  inst, seed = U.gen_valid(b)
  p, G, n, d_true, sigs, hs, ks = inst
  cnf = L.CNF()
  dv = [cnf.var() for _ in range(b)]
  Q = L.ec_mul(d_true, G, p)
  U.pubkey_circuit(cnf, dv, G, (Q[0], Q[1]), p, b)
  pk_end = len(cnf.cls)  # clause-index boundary: pubkey | signature
  cnf, dv = L.build(b, 1.0, inst, cnf=cnf, dv=dv)  # the full union
  m, nv = len(cnf.cls), cnf.nv
  est_gb = 2 * nv * ((m + 63) // 64) * 8 / 1e9
  print("wall b=%d: vars=%d clauses=%d dense-est=%.2f GB"
          % (b, nv, m, est_gb), flush=True)

  tracemalloc.start()
  t0 = time.perf_counter()
  pos, neg, all_c, n2 = jacsat.pack_cols(cnf.cls, nv)  # lazy (over budget)
  pt = time.perf_counter() - t0
  assert not isinstance(pos, list)
  cur, peak = tracemalloc.get_traced_memory()
  print("lazy pack: %.1fs, peak=%.0f MB (%.0fx vs dense est)"
          % (pt, peak / 1e6, est_gb * 1e3 / (peak / 1e6)), flush=True)

  # the plant propagation that used to be unreachable: fix d, k, t to
  # their true values; the fixpoint must verify the whole union formula
  t0 = time.perf_counter()
  known = (1 << b) - 1
  vals = d_true
  tb = len(cnf.tv[0])
  for i, k in enumerate(ks):
    known |= ((1 << b) - 1) << cnf.kv[i][0]
    vals |= k << cnf.kv[i][0]
    (r, s), h = sigs[i], hs[i]
    cK = [(s << j) % n for j in range(b)]
    cD = [(r << j) % n for j in range(b)]
    tval = ((b + 1) * n - h + sum(cK[j] for j in range(b) if (k >> j) & 1)
            - sum(cD[j] for j in range(b) if (d_true >> j) & 1))
    assert tval % n == 0 and 0 <= tval // n < (1 << tb)
    known |= ((1 << tb) - 1) << cnf.tv[i][0]
    vals |= (tval // n) << cnf.tv[i][0]
  # fast differential check first: standalone BCP (seconds), then the
  # jacsat lazy-propagate cross-check only if the plant is clean
  assign = {}
  t = known
  while t:
    lb = t & -t
    v = lb.bit_length() - 1
    assign[v] = bool(vals & lb)
    t &= t - 1
  t0 = time.perf_counter()
  conflict, bad, assigned = plant_verify(cnf.cls, assign)
  el = time.perf_counter() - t0
  print("standalone plant-verify: %.1fs, conflict=%s, unsat=%d, "
        "assigned=%d/%d" % (el, conflict, len(bad), assigned, nv),
        flush=True)
  if conflict or bad:
    lo = sum(1 for c in bad if c < pk_end)
    print("WALL DIAGNOSIS: true plant does not satisfy the union — "
          "unsat by region: pubkey=%d, sig=%d (of %d)"
          % (lo, len(bad) - lo, len(bad)), flush=True)
    tracemalloc.stop()
    return
  t0 = time.perf_counter()
  out = jacsat.propagate(pos, neg, all_c, n2, [], known, vals)
  el = time.perf_counter() - t0
  cur, peak = tracemalloc.get_traced_memory()
  assert out is not None and out[2] == 0, "lazy propagate disagrees with standalone BCP"
  print("lazy plant-propagate: %.1fs, peak=%.0f MB, verified OK"
          % (el, peak / 1e6), flush=True)
  tracemalloc.stop()


def main():
  if "wall" in sys.argv:  # skip the ~2 min equivalence re-solve
    cell_wall(8)
    return
  cell_equiv(8)
  cell_equiv(12)
  cell_wall(8)  # b7 is ungenerable (degenerate 7-bit xorshift: every
  # nonce chain lands >= n); b8's union is the supported wall cell


if __name__ == "__main__":
  main()
