#!/usr/bin/env python3
"""Correctness oracle and small benchmarks for unified_sat.py.

  python unified_sat_test.py validate [trials]    targeted + exhaustive oracle
  python unified_sat_test.py fuzz [trials]        arbitrary + planted circuits
  python unified_sat_test.py bench                rand3/streaming/xor families
  python unified_sat_test.py b8 [rounds] [chunks] ECDSA-ladder throughput probe

Validation includes the proposal's reversed-XOR regression, exact-window
coverage, monomial factoring, budget=UNKNOWN behavior, random gates, duplicate
literals, tautologies, empty clauses, and exhaustive model comparison.
fuzz additionally exercises every rewrite/limit combination; it treats
UNKNOWN as acceptable and checks both verdicts and concrete witnesses.
b8's caps are a cost knob, not a pass/fail threshold: the ladder is SAT, the
search budget merely samples an astronomically large prefix space.
"""
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import jacsat  # noqa: E402
import unified_sat as U  # noqa: E402


def brute_models(n, clauses):
  return [x for x in range(1 << n)
          if all(any(bool((x >> v) & 1) == sign for v, sign in clause)
                 for clause in clauses)]


def xor_clauses(variables, rhs):
  """Exact CNF for XOR(variables)=rhs, using its forbidden parity coset."""
  result = []
  width = len(variables)
  for pattern in range(1 << width):
    if pattern.bit_count() & 1 != (rhs ^ 1):
      continue
    result.append([(v, not ((pattern >> i) & 1))
                   for i, v in enumerate(variables)])
  return result


def targeted():
  # Both XOR polarities, including nonzero known parity. The proposal's sample
  # code selects the complement in precisely the wrong direction.
  for rhs in (0, 1):
    status, witness = U.evaluate_window([], [(0b111, rhs)], 3, [0, 1, 2])
    assert status == "SAT" and (witness & 7).bit_count() % 2 == rhs
    assert witness == (1 if rhs else 0)
    status, witness = U.evaluate_window([], [(0b111, rhs)], 3, [1, 2],
                                        known=1, vals=1)
    assert status == "SAT" and (witness & 7).bit_count() % 2 == rhs
  status, witness = U.evaluate_window([], [(0b11, 0)], 2, [0, 1])
  assert status == "SAT" and witness == 0
  status, _ = U.evaluate_window([[(0, True)], [(1, False)]], [(0b11, 0)], 2, [0, 1])
  assert status == "UNSAT"

  # Partial exact windows are programmer errors, not implicit false literals.
  try:
    U._window([[(0, True), (1, True)]], [], 2, [0], 0, 0)
    raise AssertionError("window coverage guard did not fire")
  except ValueError:
    pass
  valid, _ = U._window([[(0, True)], [(0, False)],
                        [(1, True), (2, True)]], [], 3, [0], 0, 0,
                       project=True)
  assert valid == 0  # contained contradiction is globally sound

  # Unit nonlinear monomials: product=1 forces inputs; product=0 is a nogood.
  one = U._read_lift([0b1001], [0b011, 0b100, 0b1000], 3)
  assert one[0] == {0: 1, 1: 1}
  zero = U._read_lift([0b0001], [0b011, 0b100, 0b1000], 3)
  assert zero[1] == [((0, False), (1, False))]
  pure = U._read_lift([0b1110], [0b011, 0b100, 0b1000], 3)
  assert pure[2] == [(0b1100, 1)]
  assert U._read_lift([0b1000], [0b011, 0b100, 0b1000], 3) is None

  # Non-numeric prefix order, a dependent pure-prefix pivot, counter pruning,
  # and the specialized cached-suffix XOR path.
  prefix_clauses = [[(2, True), (3, True)]]
  stats = dict(chunks=0, prefix_pruned=0)
  witness = U._prefix_search(prefix_clauses, [(0b1100, 0)], 4,
                             [3, 2], [0, 1], 0, 0, None, stats,
                             prefix_clauses)
  assert witness == 0b1100 and stats["prefix_pivots"] == 1
  assert stats["prefix_candidates"] == 2 and stats["prefix_pruned"] == 1
  stats = dict(chunks=0, prefix_pruned=0)
  witness = U._prefix_search([], [(0b1001, 1)], 4,
                             [3, 2], [0, 1], 0, 0, None, stats, [])
  assert witness == 1  # suffix parity=1, not its complement

  # A finite prefix cap means UNKNOWN, never UNSAT.
  clauses = [[(0, True), (1, True), (2, True), (3, True)]]
  args = jacsat.pack_cols(clauses, 4)
  try:
    U.solve_unified(*args, max_window_bits=2, use_lift=False, max_chunks=0,
                    fallback=None)
    raise AssertionError("search budget did not fire")
  except U.SearchBudgetExceeded:
    pass
  print("targeted regressions passed", flush=True)


def validate(trials=300):
  targeted()
  rng = random.Random(99173)
  for trial in range(trials):
    n = rng.randint(1, 7)
    clauses = []
    if rng.random() < 0.25:
      z, u, v = rng.sample(range(n), 3) if n >= 3 else (0, 0, 0)
      if n >= 3:
        gate = (z, min(u, v), max(u, v), rng.randrange(2),
                rng.randrange(2), rng.randrange(2))
        clauses.extend(jacsat.build_rows(*jacsat.pack_cols(
            __import__("gate_lift").gate_clauses(gate), n)[:3])[0])
    for _ in range(rng.randint(0, 14)):
      if rng.random() < 0.03:
        clauses.append([])
        continue
      width = rng.randint(1, min(4, n))
      clause = [(rng.randrange(n), bool(rng.randrange(2)))
                for _ in range(width)]
      if rng.random() < 0.08 and clause:
        clause.append(clause[0])
      clauses.append(clause)
    args = jacsat.pack_cols(clauses, n)
    models = brute_models(n, clauses)
    stats = {}
    witness = U.solve_unified(*args, max_window_bits=1 + trial % min(4, n),
                              max_lift_cols=256, max_lift_rows=1000,
                              max_algebra_rounds=6, max_clusters=64,
                              max_pair_clauses=64, use_lift=trial % 2 == 0,
                              stats=stats)
    if models:
      assert witness is not None, (trial, "false UNSAT", clauses)
      assert all(any(bool((witness >> v) & 1) == sign for v, sign in clause)
                 for clause in clauses), (trial, "bad witness", clauses, witness)
    else:
      assert witness is None, (trial, "false SAT", clauses, witness)
  print("exhaustive oracle: %d random CNFs passed" % trials, flush=True)


def bench():
  rng = random.Random(7331)
  print("family seed verdict unified_s jacsat_s nodes chunks alg_rounds")
  for seed in range(6):
    n, m = 14, 59
    clauses = []
    while len(clauses) < m:
      vs = sorted(rng.sample(range(n), 3))
      clause = tuple((v, bool(rng.randrange(2))) for v in vs)
      if clause not in clauses:
        clauses.append(clause)
    args = jacsat.pack_cols(clauses, n)
    stats = {}
    t0 = time.perf_counter()
    witness = U.solve_unified(*args, max_window_bits=10, max_lift_cols=2048,
                              max_algebra_rounds=6, max_clusters=64,
                              max_pair_clauses=64, stats=stats)
    ut = time.perf_counter() - t0
    jstats = {}
    t0 = time.perf_counter()
    reference = jacsat.solve(*args, stats=jstats)
    jt = time.perf_counter() - t0
    assert (witness is None) == (reference is None)
    if witness is not None:
      assert U._satisfies(clauses, witness)
    print("rand3 %d %s %.4f %.4f %d %d %d" %
          (seed, "UNSAT" if witness is None else "SAT", ut, jt,
           jstats["nodes"], stats["chunks"], stats["algebra_rounds"]), flush=True)

  print("streaming seed verdict unified_s jacsat_s nodes chunks candidates pruned mixed")
  for seed in range(6):
    n, m = 18, 76
    clauses = []
    while len(clauses) < m:
      vs = sorted(rng.sample(range(n), 3))
      clause = tuple((v, bool(rng.randrange(2))) for v in vs)
      if clause not in clauses:
        clauses.append(clause)
    args = jacsat.pack_cols(clauses, n)
    stats = {}
    t0 = time.perf_counter()
    witness = U.solve_unified(*args, max_window_bits=8, use_lift=False,
                              max_clusters=0, max_pair_clauses=0, stats=stats)
    ut = time.perf_counter() - t0
    jstats = {}
    t0 = time.perf_counter()
    reference = jacsat.solve(*args, stats=jstats)
    jt = time.perf_counter() - t0
    assert (witness is None) == (reference is None)
    if witness is not None:
      assert U._satisfies(clauses, witness)
    print("stream3 %d %s %.4f %.4f %d %d %d %d %d" %
          (seed, "UNSAT" if witness is None else "SAT", ut, jt,
           jstats["nodes"], stats["chunks"], stats["prefix_candidates"],
           stats["prefix_pruned"], stats["mixed_clauses"]), flush=True)

  n = 16
  planted = rng.randrange(1 << n)
  clauses = []
  for i in range(n - 2):
    rhs = sum((planted >> v) & 1 for v in (i, i + 1, i + 2)) & 1
    clauses.extend(xor_clauses((i, i + 1, i + 2), rhs))
  args = jacsat.pack_cols(clauses, n)
  stats = {}
  t0 = time.perf_counter()
  witness = U.solve_unified(*args, max_window_bits=14, stats=stats)
  elapsed = time.perf_counter() - t0
  assert witness is not None and U._satisfies(clauses, witness)
  print("xor_chain 0 SAT %.4f chunks=%d alg_rounds=%d" %
        (elapsed, stats["chunks"], stats["algebra_rounds"]), flush=True)


def b8(rounds=6, chunk_cap=2000):
  import ecdsa_ladder as L
  inst = L.gen_instance(8)
  cnf, _dv = L.build(8, 1.0, inst)
  args = L.pack(cnf.cls, cnf.nv)
  stats = {}
  started = time.perf_counter()
  try:
    witness = U.solve_unified(*args, max_window_bits=20,
                              max_algebra_rounds=rounds, max_chunks=chunk_cap,
                              max_clusters=2000, max_pair_clauses=2000, stats=stats)
    result = "UNSAT" if witness is None else "SAT"
    if witness is not None:
      assert L.extract_d_jacsat(witness, 8) == inst[3]
  except U.SearchBudgetExceeded:
    result = "UNKNOWN"
  print("b8 result=%s sec=%.3f stats=%s" %
        (result, time.perf_counter() - started, stats), flush=True)


def fuzz(trials=1500):
  """Differential soundness fuzz against brute force, including rewrite modes.

  Two families:
    * arbitrary CNFs (empty/unit/wide/duplicate/tautological clauses);
    * planted gate+XOR circuits, which exercise the exact group rewrites in
      anf_lift.build_sparse_system.  Every UNKNOWN is fine; a false UNSAT or a
      witness failing the *original* clauses is a bug.
  """
  import random

  def brute(n, clauses):
    return [x for x in range(1 << n)
            if all(any(bool((x >> v) & 1) == s for v, s in cl) for cl in clauses)]

  def xor_group(vs, forbidden_parity):
    out = []
    for pat in range(1 << len(vs)):
      if (pat.bit_count() & 1) != forbidden_parity:
        continue
      out.append([(v, not ((pat >> i) & 1)) for i, v in enumerate(vs)])
    return out

  def options(rng, n):
    return dict(
        max_window_bits=rng.choice([0, 1, 2, 3, 4, min(n, 20)]),
        max_lift_cols=rng.choice([16, 64, 512, 4096]),
        max_lift_rows=rng.choice([32, 256, 2000]),
        max_algebra_rounds=rng.choice([0, 1, 2, 6]),
        rewrite_xor=rng.random() < 0.75,
        rewrite_gates=rng.random() < 0.55,
        gate_multiples=rng.random() < 0.5,
        max_clusters=rng.choice([0, 8, 128]),
        max_pair_clauses=rng.choice([0, 16, 128]),
        max_cluster_bits=rng.choice([2, 4, 10]),
        # XL is off by default in the solver; exercise one run in five.
        xl_rounds=rng.choice([0, 0, 0, 0, 1]),
        xl_degree=rng.choice([3, 4]),
        fallback=rng.choice(["jacsat", None]),
        max_chunks=rng.choice([None, 1, 50, 5000]))

  rng = random.Random(20261208)
  sat = uns = unknown = 0

  # arbitrary small CNFs: exhaustive verdict check
  for trial in range(trials):
    n = rng.randint(1, 9)
    clauses = []
    for _ in range(rng.randint(0, 4 * n + 5)):
      k = min(rng.choice([0, 1, 1, 2, 2, 3, 3, 3, 4, 5]), n)
      vs = rng.sample(range(n), k)
      clauses.append([(v, bool(rng.randrange(2))) for v in vs])
    models = brute(n, clauses)
    opts = options(rng, n)
    try:
      w = U.solve_unified(*jacsat.pack_cols(clauses, n), stats={}, **opts)
    except U.SearchBudgetExceeded:
      unknown += 1
      continue
    if w is None:
      assert not models, ("false UNSAT", trial, clauses, opts)
      uns += 1
    else:
      assert U._satisfies(clauses, w), ("bad witness", trial, w, opts)
      assert models, ("SAT without a model?", trial, w)
      sat += 1

  # planted gate/XOR circuits: SAT is guaranteed, so UNSAT is always a bug
  import gate_lift
  for trial in range(trials):
    n = rng.randint(4, 18)
    planted = rng.randrange(1 << n)
    clauses = []
    for _ in range(rng.randint(0, 7)):
      vs = rng.sample(range(n), 3)
      allowed = 0
      for v in vs:
        allowed ^= (planted >> v) & 1
      clauses += xor_group(vs, 1 ^ allowed)
    for _ in range(rng.randint(0, 10)):
      z, u, v = rng.sample(range(n), 3)
      pz, pu, pv = (rng.randrange(2) for _ in range(3))
      lu = ((planted >> u) & 1) ^ pu
      lv = ((planted >> v) & 1) ^ pv
      pz = (lu & lv) ^ ((planted >> z) & 1)
      clauses += [list(c) for c in gate_lift.gate_clauses((z, u, v, pz, pu, pv))]
    for _ in range(rng.randint(0, 24)):
      vs = rng.sample(range(n), rng.randint(1, min(6, n)))
      lit = [(v, bool(rng.randrange(2))) for v in vs]
      if not any(bool((planted >> v) & 1) == s for v, s in lit):
        lit[0] = (vs[0], bool((planted >> vs[0]) & 1))
      clauses.append(lit)
    if rng.random() < 0.2:
      clauses.append([(0, True), (0, False)])
    opts = options(rng, n)
    try:
      w = U.solve_unified(*jacsat.pack_cols(clauses, n), stats={}, **opts)
    except U.SearchBudgetExceeded:
      unknown += 1
      continue
    assert w is not None, ("false UNSAT", trial, n, hex(planted), opts)
    assert U._satisfies(clauses, w), ("bad witness", trial, hex(w), opts)
    sat += 1

  print("fuzz: %d SAT, %d UNSAT, %d UNKNOWN, no soundness failures"
        % (sat, uns, unknown), flush=True)


def main():
  mode = sys.argv[1] if len(sys.argv) > 1 else "validate"
  if mode == "validate":
    validate(int(sys.argv[2]) if len(sys.argv) > 2 else 300)
  elif mode == "bench":
    bench()
  elif mode == "b8":
    b8(int(sys.argv[2]) if len(sys.argv) > 2 else 2,
       int(sys.argv[3]) if len(sys.argv) > 3 else 0)
  elif mode == "fuzz":
    fuzz(int(sys.argv[2]) if len(sys.argv) > 2 else 1500)
  else:
    raise SystemExit("mode must be validate, bench, b8, or fuzz")


if __name__ == "__main__":
  main()
