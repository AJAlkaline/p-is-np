# Recursive backward residuals with lazy gates and adder/carry relations

Date: 2026-12-31

## Bottom line

**The construction can be implemented soundly, but this experiment does not
establish a seven-new-clause invariant, a completed `7*N` bound, or polynomial
time.** Lazy functional gate projection substantially improved the early
64-round trajectory, while exact cleanup never reduced an over-seven
elimination back to seven or fewer surviving new clauses.

The clean full-round run stopped at its 45-second solver budget after streaming
2,403 of 6,613,368 clauses. It returned no model and recovered no key. Its
observed active residual and cumulative generation count were below `7*N`, but
only 0.03634% of the input had been processed. This is an observed-prefix
resource check, not an asymptotic result.

The paired adder/carry lookahead was built and indexed, but `_probe_value` was
never called in the full-round run. Therefore it forced no assignments and
cannot explain the measured improvement. Lazy functional projection and the
more frequent cleanup policy changed together; no ablation isolates their
individual contributions.

## Exact interpretation of a step and the bounds

A **variable step** is one variable introduction or one variable elimination.
It is not one input clause. A clause may contain several variables that have
not yet appeared in the backward stream.

That distinction is observed directly in the full-round input histogram:

| New variables in one input clause | Input clauses |
|---:|---:|
| 0 | 1,494 |
| 1 | 395 |
| 2 | 514 |

Thus 1,423 introductions equal `0*1494 + 1*395 + 2*514`. Guaranteeing one new
variable per input clause would require a different representation or added
encoding variables; it does not follow from this CNF or from full-adder
structure.

For each elimination, the implementation records separately:

- `raw_new`: distinct new active clauses admitted by exact projection or DP
  resolution before the requested over-seven cleanup;
- `surviving_new_after_cleanup`: those same clause tuples still present after
  sound propagation, canonicalization, subsumption, and bounded
  self-subsumption cleanup;
- `net_active_delta`: change in total live active clauses across the whole
  elimination, including removal of the eliminated variable's incident clauses;
- cumulative generated resolvents and total admitted clause work.

The cleanup is equivalence-preserving; it is **not an exact minimum-CNF
optimizer**. Consequently, “cleanup did not reach seven” does not prove that no
other equivalent representation with seven clauses exists.

The hard live-residual cap was `7*N - 1`, so exceeding it means reaching or
exceeding `7*N`. A separate cumulative-generated-clause cap had the same value.
The per-step limit was soft in these runs: exceeding seven triggered cleanup
and, if still above seven, the solver retained the larger exact residual. Hard
resource failures raise dedicated abort statuses and never become UNSAT. No
clauses, branches, or assignments are discarded to meet a target.

## Construction

### Backward schedule

The worker reuses the reverse last-use schedule from `affine_backward.py`:

```text
last_reverse[x] = total_clauses - 1 - first_forward_occurrence[x]
```

It iterates `reversed(clauses)` directly. Whole-formula `full_pos`, `full_neg`,
and binary-clause lookahead indices remain disabled.

### Lazy functional definitions

The full build records each gate's output, kind, and signed input literals.
Definitions are indexed by output, but `StreamingSword.register_gate()` is
called only when that output is introduced into the active residual. This
avoids constructing the active-gate database for the entire circuit at solver
initialization.

When all defining clauses and inputs are available, the existing exact gate
projection eliminates the output functionally. Otherwise the solver retains
the ordinary exact Davis–Putnam fallback. No planted private key, nonce, truth
row, or witness is supplied.

### Paired full adders and carries

XOR3 and MAJ records are matched by their canonical signed input-literal tuple.
Each match produces a lookahead record equivalent to

```text
sum   = a XOR b XOR cin
carry = MAJ(a, b, cin)
```

Existing explicit FA records are added when not already paired. These records
are sound consequences of the original circuit encoding and can propagate over
circuit clauses not yet reached by backward streaming. Separate XOR3 and MAJ
functional definitions remain available for exact one-output elimination.

The 769-term pseudo-Boolean invariant from `affine_solve.py` is retained:

```text
c*k_eff + e = q*N + d
```

It is a propagation aid, not a width bound. Public `Q` and signature `r` remain
external acceptance gates for any returned model.

## Correctness tests

Command:

```bash
python -B recursive_carry_stream_20261231/test_carry_stream_sword.py
```

Result: `PASS`.

- 150 random small CNFs, checked in both stream directions against exhaustive
  assignment enumeration: 300 runs;
- two through seven variables, including empty formulas and unit, binary, and
  ternary clauses;
- explicit duplicate-clause cases;
- all eight full-adder input assignments, with sum and carry pinned and both
  exact functional projections checked;
- active-clause, generated-clause, and strict per-step resource caps: all three
  raised their dedicated abort and left the solver's UNSAT flag false.

See `test_results.json`. The independent `analyze_results.py` cross-check also
passed: JSONL step counts, raw-clause sums, maxima, cleanup counts, introduction
histograms, and final worker aggregates agree. See `analysis.json`.

## Zero-round guarded measurement

Command:

```bash
python -B recursive_carry_stream_20261231/run_carry_bounded.py 0 60 30
```

| Measurement | Result |
|---|---:|
| Status | `ABORTED_TIME_LIMIT` |
| Variables | 37,659 |
| Input clauses | 207,735 |
| Clauses streamed | 902 |
| Residual introductions | 553 |
| Completed eliminations | 28 |
| Functional eliminations | 27 |
| Active clauses | 102,162 |
| Cumulative generated resolvents | 150,142 |
| Raw steps over seven | 25 / 28 |
| Over-seven steps reduced to at most seven | 0 / 25 |
| Maximum raw new clauses | 69,960 |
| Maximum surviving new after cleanup | 69,960 |
| Probe calls / contradictions | 4 / 0 |
| Solve time | 30.2920 s |
| Guarded elapsed time | 32.3985 s |
| Minimum available physical memory | 3,304,300,544 bytes |
| Model / key | none |

The largest event was the first elimination, at backward clause index 780:
69,960 raw new clauses and the same 69,960 survivors after cleanup. The
zero-round run therefore gave no support for the seven-clause hypothesis.

Gate indexing paired 10,993 XOR3/MAJ adders and added 7,860 nonduplicate
explicit FA records, for 18,853 selective lookahead records.

## Full 64-round guarded measurement

Initial command:

```bash
python -B recursive_carry_stream_20261231/run_carry_bounded.py 64 90 45
```

The outer 90-second guard fired during an operation that overran the internal
45-second deadline. Its records are preserved as
`carry_r64_external90_attempt.json`, `carry_r64_external90.log`, and
`carry_r64_external90_steps.jsonl`. Repeating with a 150-second outer guard and
the same 45-second solver budget produced the clean snapshot below:

```bash
python -B recursive_carry_stream_20261231/run_carry_bounded.py 64 150 45
```

### Construction and resources

| Measurement | Result |
|---|---:|
| Status | `ABORTED_TIME_LIMIT` |
| Variables `N` | 1,039,925 |
| Input clauses | 6,613,368 |
| Recorded gate metadata | 1,104,815 |
| CNF materialization | 25.212 s |
| Setup through solver initialization | 43.8395 s |
| Solve phase | 45.4181 s |
| Worker elapsed | 89.2576 s |
| Guarded elapsed | 90.8198 s |
| Minimum available physical memory | 1,878,872,064 bytes |
| Memory guard triggered | no |
| Worker reaped | yes |

The solver deadline is checked between clause operations, so one operation can
overrun it. The larger outer guard allowed the worker to exit and write its
final result normally.

### Adder/carry indexing

| Record type | Count |
|---|---:|
| AND | 48,375 |
| XOR | 95,264 |
| XOR3 | 450,435 |
| MAJ | 368,892 |
| MUX | 40,315 |
| OR | 36,129 |
| Explicit FA | 65,405 |
| Paired XOR3/MAJ full adders | 329,151 |
| Additional nonduplicate explicit FAs | 19,120 |
| Total selective adder lookahead records | 348,271 |
| Unmatched XOR3 | 121,284 |
| Unmatched MAJ | 39,741 |

The selective index fit within the external memory guard. It did not require
the much larger all-gate probe-incidence index.

### Residual trajectory and final snapshot

Progress records from the clean run:

| Solve time | Clauses streamed | Active clauses | Eliminations | Raw >7 | Post-cleanup >7 | Generated |
|---:|---:|---:|---:|---:|---:|---:|
| 10.2 s | 1,822 | 14,134 | 227 | 112 | 112 | 39,098 |
| 20.3 s | 2,053 | 22,780 | 293 | 145 | 145 | 64,970 |
| 30.5 s | 2,228 | 30,780 | 343 | 170 | 170 | 88,920 |
| 40.8 s | 2,354 | 37,314 | 379 | 188 | 188 | 108,486 |
| final | 2,403 | 40,030 | 393 | 195 | 195 | 116,620 |

Final accounting:

| Measurement | Result |
|---|---:|
| Input fraction processed | 0.0363355% |
| Residual introductions | 1,423 |
| Completed eliminations | 393 |
| Exact functional eliminations | 393 |
| Ordinary DP eliminations | 0 |
| AND / XOR projections | 197 / 196 |
| Active boundary variables | 1,028 |
| Maximum boundary variables | 1,031 |
| Active clauses | 40,030 |
| Cumulative generated resolvents | 116,620 |
| Streamed inputs plus generated clauses | 119,023 |
| Raw steps at most seven | 198 / 393 |
| Raw steps over seven | 195 / 393 |
| Over-seven steps reduced to at most seven | 0 / 195 |
| Maximum raw new clauses | 1,176 |
| Maximum surviving new after cleanup | 1,176 |
| Maximum net active-clause delta | 389 |
| Probe calls / contradictions | 0 / 0 |
| Decisions / guesses | 0 / 0 |
| UNSAT flag | false |
| Model / recovered key | none |

The largest step was elimination 393 at input index 2,403: an AND-typed carry
role generated 1,176 new clauses, of which 1,176 survived cleanup. The preceding
large carry steps also increased (1,170, 1,164, 1,158, and 1,152), as recorded
in `analysis.json` and the complete JSONL log. This is direct evidence against
assuming that this schedule and cleanup enforce seven new clauses.

### Observed `7*N` checks

For `N = 1,039,925`, strict `7*N` is 7,279,475 and the inclusive cap was
7,279,474.

| Quantity | Observed maximum/final | Observed-prefix check |
|---|---:|---|
| Live active clauses | 40,030 | below cap |
| Cumulative generated resolvents | 116,620 | below cap |
| Streamed inputs + generated clauses | 119,023 | below `7*N` |

These checks cover only the streamed prefix. They say nothing about the
remaining 6,610,965 input clauses, future cleanup cost, or asymptotic scaling.
No hard resource cap fired; the run ended on time.

### Comparison with the preceding full-round run

The preceding `affine_stream_reuse_20261231` run had no lazy functional gate
projection and used its original cleanup policy.

| Final snapshot | Preceding run | This run | Change |
|---|---:|---:|---:|
| Solve time | 46.2967 s | 45.4181 s | similar budget |
| Clauses streamed | 1,430 | 2,403 | +68.04% |
| History eliminations | 115 | 393 | +278 |
| Active clauses | 161,994 | 40,030 | -75.29% |

This is a useful implementation improvement at a similar time budget. It is
not a controlled ablation: lazy projection and over-seven cleanup were changed
together. The selective adder/carry probe relations made zero probe calls and
therefore supplied no measured propagation in this run.

## Why the bounds still do not follow

1. **One-variable elimination does not imply bounded clause growth.** Ordinary
   resolution can generate the product of positive and negative occurrence
   counts. Functional substitution can likewise expand a use clause into
   several or wider clauses.
2. **A full adder is locally small, but its residual uses need not be.** The
   sum/carry definitions constrain their truth table; they do not limit the
   number or width of other residual clauses involving those outputs.
3. **Sound cleanup is not a minimality theorem.** Subsumption and propagation
   preserve equivalence but are not guaranteed to find a seven-clause
   equivalent residual, even if one exists.
4. **The PB equality does not bound CNF width.** Its interval propagation can
   force bits, but it supplies no general invariant on resolvent count or ROBDD
   size.
5. **The run did not reach branching.** Zero probe calls means carry-aware
   branch constraint propagation remains unevaluated by this full-round run.
6. **The run did not finish.** Staying below `7*N` for 0.03634% of the input is
   compatible with later exponential growth and with exponentially expensive
   individual cleanup operations.

Accordingly, this work neither recovers the full-round key nor supplies a
universal polynomial-time 3SAT solver, a polynomial residual-compilation
theorem, or a P=NP proof.

## Files

Implementation and validation:

- `carry_stream_sword.py`: lazy gate registration, adder pairing, exact
  accounting, cleanup attempts, and resource-only aborts;
- `carry_stream_worker.py`: backward full-circuit worker with PB closure and
  public model-acceptance checks;
- `run_carry_bounded.py`: external time/memory guard with worker reaping;
- `test_carry_stream_sword.py`: exhaustive small correctness tests;
- `analyze_results.py`: independent aggregate/log consistency checks.

Measurements:

- `test_results.json`;
- `carry_r0_worker.json`, `carry_r0_attempt.json`, `carry_r0.log`, and
  `carry_r0_steps.jsonl`;
- `carry_r64_worker.json`, `carry_r64_attempt.json`, `carry_r64.log`, and
  `carry_r64_steps.jsonl`;
- preserved initial outer-timeout artifacts with the `external90` label;
- `analysis.json`: checked summaries, largest steps, and baseline comparison.

All prior source files and documents were left unchanged; this attempt is
contained in `recursive_carry_stream_20261231/`.
