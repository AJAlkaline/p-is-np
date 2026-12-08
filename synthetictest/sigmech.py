#!/usr/bin/env python3
"""sigmech.py — WHY do more signatures shrink the tree? The mechanism probe.

sigcount.py measured the only structural lever that has ever moved the
ECDSA-family tree: at b16, sigs=2 costs 71,507/91,027 nodes (seeds 0/100)
where sigs=4 costs 19,985 — while b8 and b12 are sig-invariant. The
header hypothesis was "more linear rows, deeper root forcing". This
script quantifies the candidate mechanisms per (width, sigs) cell,
WITHOUT paying for full b16 solves:

  shape    vars, clauses
  basis    recover_xors -> xor_basis rank and free dims (n - rank): does
           the GF(2) skeleton grow with sigs?
  root     the depth-0 fixpoint exactly as solve() runs it (root=True:
           full linear_step re-elimination): vars forced at the root,
           split into d-bits / nonce-bits / other, and unsatisfied
           clauses remaining. If the lever is "deeper root forcing",
           these numbers must move with sigs.
  d-rows   basis rows whose support touches any d-bit: how coupled is
           the key to the linear skeleton?
  solve    full solve node counts, b12 only (b16 cells are the known
           71,507 @2 / 19,985 @4 and cost tens of minutes each).

  python synthetictest/sigmech.py        # b12 + b16, sigs 1..8
  python synthetictest/sigmech.py 12     # b12 only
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


def cell(b, sigs, solve=False):
  L.M_SIGS = sigs
  inst = L.gen_instance(b, seed=0)
  cnf, dv = L.build(b, 1.0, inst)
  pos, neg, all_c, n = L.pack(cnf.cls, cnf.nv)
  m = len(cnf.cls)
  dmask = (1 << b) - 1
  kmask = ((1 << (b + sigs * b)) - 1) & ~dmask
  t0 = time.perf_counter()
  eqs = jacsat.recover_xors(pos, neg, m)
  lin = jacsat.xor_basis(eqs, n)
  rank = len(lin[0])
  drows = sum(1 for r in lin[0] if r & dmask)  # basis rows touching d
  rows, wide = jacsat.build_rows(pos, neg, m)
  occ = pos.occ_view() if hasattr(pos, "occ_view") else [
      pos[v] | neg[v] for v in range(n)]
  out = jacsat._propagate(pos, neg, all_c, n, lin, occ, 0, 0,
                          [-1, 0, 0, 0, 0, 0, -1], rows, True, wide)
  if out is None:
    print("b=%-3d sigs=%d: ROOT CONTRADICTION (unexpected!)" % (b, sigs))
    return
  kr, _vr, unsat = out
  setup_s = time.perf_counter() - t0
  line = ("b=%-3d sigs=%d: vars=%-6d clauses=%-6d rank=%-6d free=%-6d "
          "d_rows=%-5d | root: known=%-6d (d=%d/%d k=%d/%d) unsat=%-6d"
          % (b, sigs, n, m, rank, n - rank, drows, kr.bit_count(),
             (kr & dmask).bit_count(), b, (kr & kmask).bit_count(),
             sigs * b, unsat.bit_count()))
  if solve:
    st = {}
    t1 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n, stats=st)
    dt = time.perf_counter() - t1
    ok = w is not None and L.extract_d_jacsat(w, b) == inst[3]
    line += " | solve: nodes=%d %.1fs ok=%s" % (st["nodes"], dt, ok)
  print("%s  (setup %.1fs)" % (line, setup_s), flush=True)


def main():
  bs = [int(x) for x in sys.argv[1:]] or [12, 16]
  for b in bs:
    for sigs in (1, 2, 3, 4, 6, 8):
      cell(b, sigs, solve=(b <= 12))


if __name__ == "__main__":
  main()
