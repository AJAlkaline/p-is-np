#!/usr/bin/env python3
"""coremap.py — where does jacsat actually spend its search nodes?

blowup.py showed time = nodes x ms/node and that only node-killing
techniques matter. ab_add.py then showed jacsat's root fixpoint already
subsumes the degree-2 closure's linear facts. So the residual tree lives
in the nonlinear core — this script localizes exactly WHERE.

Passive instrumentation (both hooks inert: BRANCH_HOOK returns 0,
DECIDE_HOOK observes; node counts must match the baselines exactly —
155 at b8, 1249 at b12 — asserted below):

  per branch node   (depth, free bits, unsat clauses)
  per branch point   the chosen variable

Decision variables are classified by encoder structure (no encoder
changes; ranges and gate records suffice):

  d-bit / k-bit / t-bit   the primary unknowns (key, nonces, quotients)
  and-out / carry-out     quadratic gate outputs (the nonlinear core)
  xor-wire                linear-layer intermediates
  core / not-core         membership in the quad-collapse residual

plus the key-bit ledger: how many d bits were already forced at the
root, decided by search, or fell out of mid-search propagation.

  python synthetictest/coremap.py [b=8]
"""
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat
from calibrate import pack
import ecdsa_ladder as L
import quadcollapse as QC

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

WANT_NODES = {8: 155, 12: 1249}


def main():
  b = int(sys.argv[1]) if len(sys.argv) > 1 else 8
  inst = L.gen_instance(b)
  cnf, dv = L.build(b, 1.0, inst)
  cls, n = cnf.cls, cnf.nv
  M, tb = L.M_SIGS, (2 * b + 2).bit_length()

  # --- variable classes ------------------------------------------------------
  d_set = frozenset(range(0, b))
  k_set = frozenset(range(b, b + M * b))
  t_set = frozenset(range(b + M * b, b + M * b + M * tb))
  and_out, or_out, quad_wires = set(), set(), set()
  for w, cw, u, cu, v, cv in cnf.quads:
    (or_out if cw else and_out).add(w)
    quad_wires.update((w, u, v))
  basis, core, qc = QC.collapse(n, cnf.lin_rows, cnf.quads)
  core_wires = set()
  for w, cw, u, cu, v, cv in core:
    core_wires.update((w, u, v))

  def classify(v):
    if v in d_set:
      return "d-bit"
    if v in k_set:
      return "k-bit"
    if v in t_set:
      return "t-bit"
    if v in or_out:
      return "carry-out"
    if v in and_out:
      return "and-out"
    return "xor-wire" if v in quad_wires else "other"

  # --- root state (for the key-bit ledger) -----------------------------------
  pos, neg, all_c, n = pack(cls, n)
  eqs = jacsat.recover_xors(pos, neg, all_c.bit_count())
  known0, vals0, _ = jacsat.propagate(pos, neg, all_c, n, eqs, 0, 0)

  # --- instrumented solve ------------------------------------------------------
  nodes, decs = [], []
  jacsat.BRANCH_HOOK = lambda f, k, v, u, d, c: (nodes.append(
      (d, f.bit_count(), u.bit_count())), 0)[1]
  jacsat.DECIDE_HOOK = lambda bv, d: decs.append((bv, d))
  st = {}
  try:
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n, stats=st)
    dt = time.perf_counter() - t0
  finally:
    jacsat.BRANCH_HOOK = None
    jacsat.DECIDE_HOOK = None
  assert w is not None and L.extract_d_jacsat(w, b) == inst[3]
  if b in WANT_NODES:
    assert st["nodes"] == WANT_NODES[b], "hooks not inert!"
    print("inert-check: nodes=%d == baseline %d OK" % (st["nodes"],
                                                       WANT_NODES[b]))

  # --- report ------------------------------------------------------------------
  print("coremap b=%d: %d nodes, %d branch points, %.1fs, max_depth=%d"
      % (b, st["nodes"], len(decs), dt, st["max_depth"]))
  dep_hist = Counter(d for _, d in decs)
  print("depth histogram (decisions): %s"
      % ", ".join("%d:%d" % x for x in sorted(dep_hist.items())))
  frees = [f for _, f, _ in nodes]
  uns = [u for _, _, u in nodes]
  frees.sort()
  uns.sort()
  print("free vars per node: median=%d p10=%d p90=%d"
      % (frees[len(frees) // 2], frees[len(frees) // 10],
         frees[9 * len(frees) // 10]))
  print("unsat clauses per node: median=%d p10=%d p90=%d"
      % (uns[len(uns) // 2], uns[len(uns) // 10], uns[9 * len(uns) // 10]))

  cls_ct = Counter(classify(v) for v, _ in decs)
  print("decision classes: %s"
      % ", ".join("%s=%d (%.0f%%)" % (c, k2, 100.0 * k2 / len(decs))
                  for c, k2 in cls_ct.most_common()))
  core_ct = sum(1 for v, _ in decs if v in core_wires)
  print("decisions touching the nonlinear core: %d/%d (%.0f%%)"
      % (core_ct, len(decs), 100.0 * core_ct / max(1, len(decs))))

  for c in ("d-bit", "k-bit", "t-bit", "carry-out", "and-out"):
    ds = [d for v, d in decs if classify(v) == c]
    if ds:
      print("  %-9s n=%-4d depths min=%d med=%d max=%d"
          % (c, len(ds), min(ds), sorted(ds)[len(ds) // 2], max(ds)))

  # key-bit ledger
  root_d = [j for j in range(b) if (known0 >> j) & 1]
  dec_d = sorted({v for v, _ in decs if v in d_set})
  prop_d = [j for j in range(b) if not (known0 >> j) & 1 and j not in dec_d]
  print("key-bit ledger (d, %d bits): root-forced=%s, search-decided=%s,"
      " propagated-mid-search=%s" % (b, root_d, dec_d, prop_d))
  root_k = sum(1 for v in k_set if (known0 >> v) & 1)
  print("nonce bits (%d total): root-forced=%d" % (len(k_set), root_k))

  print("first decisions: %s"
      % ", ".join("%s@d%d" % (classify(v), d) for v, d in decs[:24]))


if __name__ == "__main__":
  main()
