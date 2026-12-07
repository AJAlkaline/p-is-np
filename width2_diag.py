#!/usr/bin/env python3
"""width2_diag.py — how much of the consolidated XOR basis is width 2?

Gemini's equivalence-class idea (fold x_u = x_v ^ b pairs during search)
only pays if 2-variable rows are a meaningful share of the basis after
Gauss-Jordan consolidation. This measures exactly that, per family.

MEASURED (shipped solver): tseitin UNSAT-by-GF(2) at build; factor15
29/465 = 6.2% (f=0) and 29/480 = 6.0% (f=1); factor9b 17/171 = 9.9%;
ecdsa8 789/3320 = 23.8%. VERDICT: the cover is real on ecdsa8, but a
cProfile of the ecdsa8 solve showed the lazy basis-row scan at only
~2-5% of runtime (one oversized Newton-probe elimination was ~80%), so
equivalence folding had nothing meaningful to win and was dropped
before implementation. Kept as the record.

  python width2_diag.py            # all families
  python width2_diag.py ecdsa8     # just one

Prints one CSV row per family:
  family,n_vars,n_eqs_raw,rank,width2,share,widths
"""
import sys

sys.path.insert(0, "synthetictest")
sys.path.insert(0, ".")  # repo root FIRST: the real jacsat, not the stale copy
import jacsat


def build(name):
  if name == "tseitin":
    from sat_benchmarks import gen_tseitin_unsat

    pos, neg, all_c, nv, desc = gen_tseitin_unsat(n_vertices=32)
    return pos, neg, all_c, nv
  if name in ("factor15f0", "factor15f1"):
    from structured_factor import build as sf_build, pack as sf_pack

    cls, n, p, q, S = sf_build(15, 1.0 if name.endswith("f1") else 0.0)
    return (*sf_pack(cls, n), n)
  if name == "ecdsa8":
    import ecdsa_ladder as L

    inst = L.gen_instance(8)
    cnf, dv = L.build(8, 1.0, inst)
    return L.pack(cnf.cls, cnf.nv)
  if name == "factor9b":
    from sat_benchmarks import gen_factoring_circuit_sat

    pos, neg, all_c, nv, desc = gen_factoring_circuit_sat(p=251, q=257, bits=9)
    return pos, neg, all_c, nv
  raise ValueError(name)


def widths_of(masks):
  from collections import Counter

  return sorted(Counter(m.bit_count() for m in masks).items())


names = sys.argv[1:] or ["tseitin", "factor15f0", "factor15f1", "ecdsa8", "factor9b"]
for name in names:
  pos, neg, all_c, n = build(name)
  eqs = jacsat.recover_xors(pos, neg, all_c.bit_count())
  lin = jacsat.xor_basis(eqs, n)
  if lin is None:
    print("%s,%d,%d,UNSAT-by-GF(2),-,-,-" % (name, n, len(eqs)))
    continue
  masks = lin[0]
  w2 = sum(1 for msk in masks if msk.bit_count() == 2)
  share = (w2 / len(masks)) if masks else 0.0
  print(
      "%s,%d,%d,%d,%d,%.4f,%s"
      % (name, n, len(eqs), len(masks), w2, share, widths_of(masks))
  )
