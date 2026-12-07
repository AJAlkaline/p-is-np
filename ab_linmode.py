#!/usr/bin/env python3
"""ab_linmode.py — which equation rows should the forcing loop track?

VERDICT (measured): the consolidated RREF basis — and only the basis —
shipped. The union mode (RREF rows + raw recovered rows) was measured
and REJECTED (ecdsa8 f=1: 137.1 s vs 105.6 s consolidated; more rows,
more commit-ripple cost, no forcing benefit). Raw-only loses the
derived higher-weight rows that surface during elimination. Kept as
the record; "union" below is no longer the shipped configuration.

  python ab_linmode.py INSTANCE MODE
    INSTANCE: ecdsa8 | factor15f0 | factor15f1 | rand150
    MODE:     rref (consolidated basis, shipped) | raw (sparse recovered
              rows only; RREF only vetoes 0=1) | union (both; rejected)

One cell per invocation (driver applies timeouts). Prints one CSV row.
"""
import os
import sys
import time

sys.path.insert(0, "synthetictest")
sys.path.insert(0, ".")  # repo root FIRST: the real jacsat, not the stale copy
import jacsat

assert os.path.dirname(os.path.abspath(jacsat.__file__)) == os.path.abspath(".")


def raw_lin(eqs, n):
  """Sparse rows exactly as recovered; no derived rows."""
  masks, rhs_bits, col = [], 0, [0] * n
  width = 0
  for em, rhs in eqs:
    width = max(width, em.bit_count())
    i = len(masks)
    masks.append(em)
    if rhs:
      rhs_bits |= 1 << i
    t = em
    while t:
      lb = t & -t
      col[lb.bit_length() - 1] |= 1 << i
      t &= t - 1
  return masks, rhs_bits, col, max(1, width.bit_length())


def rref_lin(eqs, n):
  rows = [em | (rhs << n) for em, rhs in eqs]
  jacsat.rref(rows, n)
  return raw_lin(
      [(r & ((1 << n) - 1), (r >> n) & 1) for r in rows if r & ((1 << n) - 1)], n
  )


def build(name):
  if name == "ecdsa8":
    import ecdsa_ladder as L

    inst = L.gen_instance(8)
    cnf, dv = L.build(8, 1.0, inst)
    return L.pack(cnf.cls, cnf.nv)
  if name.startswith("factor15"):
    from structured_factor import build as sf_build, pack as sf_pack

    f = 1.0 if name.endswith("f1") else 0.0
    cls, n, p, q, S = sf_build(15, f)
    return (*sf_pack(cls, n), n)
  if name == "rand150":
    from calibrate import gen, pack

    cls, n = gen("rand3", 150, 0)
    return pack(cls, n)
  raise ValueError(name)


if __name__ == "__main__":
  name, mode = sys.argv[1], sys.argv[2]
  if mode == "raw":
    jacsat.xor_basis = raw_lin
  elif mode == "rref":
    jacsat.xor_basis = rref_lin
  elif mode != "union":
    raise ValueError(mode)
  pos, neg, all_c, n = build(name)
  t0 = time.perf_counter()
  w = jacsat.solve(pos[:], neg[:], all_c, n)
  dt = time.perf_counter() - t0
  if w is not None:
    assert jacsat.sat_mask(pos, neg, w, n) == all_c, "invalid witness"
  print(
      "%s,%s,%d,%d,%s,%.3f"
      % (name, mode, n, all_c.bit_count(), "SAT" if w is not None else "UNSAT", dt)
  )
