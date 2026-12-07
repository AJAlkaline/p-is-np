#!/usr/bin/env python3
"""pb_factor.py — A/B: pseudo-Boolean column lifting on factoring
circuits (Gemini's adder-lifting direction, tested where it has its
best shot: exact equality, no modular wrap).

The factoring CNF (clausegenerator.gen_factoring_circuit_sat) encodes
A * B = N as a ripple-carry multiplier with EXPLICIT partial-product
vars pp[i][j] = A[i] & B[j] (vars: A = 0..bits-1, B = bits..2bits-1,
pp row-major after). The telescoped lift of the whole adder tree is
one exact integer equation over those pp vars:

    sum_{i,j} 2^(i+j) * pp[i][j]  =  N        (no slack, no modulus)

BCP on the expanded adder chain cannot see this equation globally —
carries hide column parity until the chain resolves. The PB plugin
(pb hook in jacsat._propagate) fires only at full stall and does:

  1. Residual:  R = N - sum(assigned-1 pp weights).  Conflict if
     R < 0, R > sum(unassigned weights), or R mod 2^c* != 0 where c*
     is the lowest column holding an unassigned product (the low
     columns are fully determined — their bits must match N exactly).
  2. Column-c* parity: bit c* of R must equal the parity of the
     unassigned products in column c*.  Exactly one unassigned product
     there => its value is forced (BCP then cascades the AND gates:
     pp=1 forces A_i = B_j = 1).

The AND definitions themselves are entirely BCP's job (all four
directions propagate locally); the plugin contributes ONLY the global
integer structure. This is the honest test of "carry elimination via
positional weighting": if column parity + residual bounds add real
forcing, node counts drop below the clause-only baseline.

VERDICT (2026-12-07): KILLED AS A TREE-SHRINKER — WASH. Cells (base
nodes -> pb nodes): b9 216 -> 210 (3%), b12 1853 -> 276 (6.7x!) then
the distribution check exposed b12 as seed luck: five fresh 12-bit
semiprimes gave 1467->1465, 3359->3295, 23->22, 94->82, 238->238
(0-13%, all tiny), and b15 gave 20709 -> 20193 (2.5%). forced=0 in
EVERY cell: the unit-forcing story (the heart of the walkthrough —
column parity pinning a product bit) never materialized, because at
any stall the lowest unresolved column always holds >= 2 free
products. The residual mod-2^c* conflict check fires but almost never
prunes earlier than carry-chain BCP. Side observation: baseline nodes
at fixed b=12 span 23..3359 across N (146x spread) — per-instance
difficulty is dominated by N's carry structure, so single-cell wins
mean nothing here. The pb hook in jacsat._propagate is KEPT as
opt-in infrastructure (default None = byte-identical behavior;
regression gate 7247/155 green); the factor plugin ships as the
reference user of it.

  python pb_factor.py [bits ...]    # default 9 12 15
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)  # repo root FIRST: the real jacsat, not the stale copy

import jacsat  # noqa: E402
from clausegenerator import gen_factoring_circuit_sat  # noqa: E402
from ecdsa_ladder import pack  # noqa: E402

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == ROOT

# (bits, p, q) cells: mini-4 uses 9-bit (251*257); sat_benchmarks uses
# 12-bit (3989*4001); 15-bit is the ab_eqfold family member.
CELLS = {
    9: (251, 257),
    12: (3989, 4001),
    15: (15401, 15413),
}


def make_pb(bits, N):
  """Build the plugin closure for A*B = N over the explicit pp vars."""
  pp = [[2 * bits + i * bits + j for j in range(bits)] for i in range(bits)]
  wt = [[1 << (i + j) for j in range(bits)] for i in range(bits)]
  col_free = [[] for _ in range(2 * bits)]  # column -> [(var, weight)]
  for i in range(bits):
    for j in range(bits):
      col_free[i + j].append((pp[i][j], wt[i][j]))
  calls = [0, 0]  # [invocations, forced]

  def pb(known, vals):
    calls[0] += 1
    assigned_sum = 0
    free_max = 0
    cstar = None
    free_at = []
    for c in range(2 * bits):
      for v, w in col_free[c]:
        if known >> v & 1:
          if vals >> v & 1:
            assigned_sum += w
        else:
          free_max += w
          if cstar is None:
            cstar = c
    R = N - assigned_sum
    if R < 0 or R > free_max:
      return None
    if cstar is None:
      return (0, 0) if R == 0 else None
    if R & ((1 << cstar) - 1):
      return None  # determined low columns fail to match N
    # parity of column c*
    un = [(v, w) for v, w in col_free[cstar] if not (known >> v & 1)]
    if len(un) == 1:
      v, w = un[0]
      bit = (R >> cstar) & 1
      calls[1] += 1
      return (1 << v, bit << v)
    return 0, 0

  return pb, calls


def extract_ab(w, bits):
  a = sum(((w >> i) & 1) << i for i in range(bits))
  b_ = sum(((w >> (bits + j)) & 1) << j for j in range(bits))
  return a, b_


def cell(bits, p, q):
  N = p * q
  cls, nv, _ = gen_factoring_circuit_sat(p, q, bits)
  pos, neg, all_c, nv2 = pack(cls, nv)
  # baseline
  st = {}
  t0 = time.perf_counter()
  w = jacsat.solve(pos, neg, all_c, nv2, stats=st)
  t_base = time.perf_counter() - t0
  a, b_ = extract_ab(w, bits)
  ok_base = a * b_ == N
  # pb
  pb, calls = make_pb(bits, N)
  st2 = {}
  t0 = time.perf_counter()
  w2 = jacsat.solve(pos, neg, all_c, nv2, stats=st2, pb=pb)
  t_pb = time.perf_counter() - t0
  a2, b2 = extract_ab(w2, bits)
  ok_pb = a2 * b2 == N
  print("bits=%d,N=%d,vars=%d,clauses=%d | base: nodes=%d %.2fs %s | "
        "pb: nodes=%d %.2fs %s (pb_calls=%d forced=%d)"
        % (bits, N, nv2, len(cls), st.get("nodes", -1), t_base,
           "ok" if ok_base else "BAD",
           st2.get("nodes", -1), t_pb, "ok" if ok_pb else "BAD",
           calls[0], calls[1]), flush=True)
  assert ok_base and ok_pb, "factorization must verify"


def main():
  for bits in ([int(x) for x in sys.argv[1:]] or [9, 12, 15]):
    p, q = CELLS[bits]
    cell(bits, p, q)


if __name__ == "__main__":
  main()
