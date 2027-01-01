# Symbolic `d` and nonce endpoints with targeted adder/carry probing

Date: 2026-12-31

## Bottom line

The requested dual-endpoint construction was implemented without pinning either
secret value. The same 256 symbolic `d` literals feed RFC6979 and the ECDSA
right-hand side. A separate vector of 256 symbolic nonce literals is constrained
bit-for-bit to the RFC6979 output and feeds the effective-nonce/ECDSA path.
Public `Q` and signature `r` remain external acceptance gates for any returned
model.

Targeted adder/carry probing now executes, but it did not improve the measured
64-round residual trajectory. Of 272 targeted attempts, 271 were inconclusive
and one found common forced literals. That event temporarily removed two active
clauses, but the residual reconverged with the no-probe trajectory by the fifth
elimination. All 273 raw clause-generation counts matched the corresponding
no-probe steps. Targeted probing reduced input throughput by 17.48% at a similar
45-second budget.

**No model or key was recovered. Neither the seven-new-clause target nor a
completed `7*N` or polynomial-time bound was established.**

## Endpoint semantics

For each nonce bit, the CNF contains the exact equivalence

```text
nonce_input[i] = computed_RFC6979_output[i]
```

using the clause pair

```text
(NOT nonce_input OR computed_output)
(nonce_input OR NOT computed_output)
```

with the circuit's constant folding where applicable. The fresh nonce variables
then pass through the existing low-S effective-nonce construction. The same
`d_lits` objects—not copies or planted constants—are used in both the RFC6979
seed and the ECDSA expression.

The retained pseudo-Boolean invariant is

```text
c*k_eff + e = q*N + d
```

where `c = s/r mod N` and `e = -z/r mod N`. Thus `d` is symbolically constrained
at the arithmetic end without fixing its value. Neither planted `d` nor planted
nonce is supplied to the solver or pinned into the CNF.

At 64 rounds, the encoding has:

| Quantity | Previous circuit | Dual-endpoint circuit | Difference |
|---|---:|---:|---:|
| Variables | 1,039,925 | 1,040,181 | +256 |
| Clauses | 6,613,368 | 6,613,880 | +512 |
| Gate metadata records | 1,104,815 | 1,104,815 | 0 |

At reduced round counts, fresh endpoint variables can inhibit downstream
constant/literal folding and change the generated tail size. The one-round test
therefore checks exact endpoint relations and shared-`d` identity rather than
assuming a fixed total-size delta. It emitted 384 alias clauses for 256 pairs
because some reduced-round output bits are constants. The full 64-round build
emitted all 512 alias clauses.

## Targeted probing rule

Before an adder/carry functional elimination, the subclass computes

```text
p = positive occurrence count
n = negative occurrence count
```

If the variable has a registered gate definition, is marked as a sum or carry,
and `p*n > 8`, it performs the existing two failed-literal probes. Each variable
is probed at most once at a given backward clause index.

- Both branches contradictory: exact UNSAT from the active residual, full-adder
  relations, and PB invariant;
- one branch contradictory: assign the other value and its exact consequences;
- noncontradictory branches with common consequences: apply those common values;
- no proven consequence: leave the real residual unchanged and perform the
  existing exact functional elimination.

After any state-changing probe, the subclass returns to the ready-variable loop
instead of reusing stale incident clause IDs. Guessing remains disabled. An
inconclusive probe is overhead only; it is not treated as a decision or UNSAT.

## Correctness validation

Command:

```bash
python -B dual_endpoint_carry_20261231/test_dual_endpoint.py
```

Result: `PASS`.

- 300 inherited random-CNF forward/backward runs checked against exhaustive
  assignment enumeration;
- all eight correct full-adder rows accepted with targeted probing enabled;
- all eight deliberately wrong-carry rows rejected;
- three resource-abort cases remained distinct from UNSAT;
- all 256 nonce-equivalence pairs checked against the construction-time
  literals and the circuit's exact `0/1` negation/canonicalization;
- 256 fresh nonce variables disjoint from the 256 shared `d` variables;
- shared `d` identity across RFC6979 and ECDSA checked;
- no planted values pinned and no guesses enabled.

See `test_results.json`. The independent `analyze_dual.py` checks also passed:
event counts, two probes per targeted attempt, outcomes, raw-clause sums,
cleanup counts, introduction histograms, caps, and worker aggregates all agree
with the JSONL records.

## Zero-round smoke test

Command:

```bash
python -B dual_endpoint_carry_20261231/run_dual_bounded.py 0 90 30 8
```

| Measurement | Result |
|---|---:|
| Status | `ABORTED_TIME_LIMIT` |
| Variables / clauses | 110,062 / 621,505 |
| Clauses streamed | 1,810 |
| Exact functional eliminations | 223 |
| Targeted attempts / branch probes | 222 / 444 |
| No-effect probes | 222 |
| Forced / common / contradictory probes | 0 / 0 / 0 |
| Active clauses | 13,684 |
| Raw steps over seven | 110 / 223 |
| Cleanup reductions to at most seven | 0 / 110 |
| Maximum raw new clauses | 666 |
| Solve time | 30.5390 s |
| Minimum available physical memory | 2,050,121,728 bytes |
| Model / key | none |

This degenerate circuit is larger than the previous zero-round encoding because
free nonce variables prevent the earlier input-independent output fold. It is
used only as a guarded implementation smoke test.

## Full 64-round run

### Initialization and memory guard

The first full-round command was:

```bash
python -B dual_endpoint_carry_20261231/run_dual_bounded.py 64 150 45 8
```

It stopped during gate indexing when available physical memory reached
1,063,759,872 bytes, just below the 1 GiB reserve. No solving had begun. Those
records are preserved as `dual_r64_initial_memory_attempt.json` and
`dual_r64_initial_memory.log`.

The worker was then changed only to consume and release the temporary gate
record list during indexing. Indexed gate semantics and solver settings were
unchanged. The retry passed initialization and produced the clean result below.
Its minimum available memory was 1,488,977,920 bytes.

### Final measurement

| Measurement | Result |
|---|---:|
| Status | `ABORTED_TIME_LIMIT` |
| Variables `N` | 1,040,181 |
| Input clauses | 6,613,880 |
| Symbolic `d` / nonce bits | 256 / 256 |
| Nonce equivalence pairs / emitted clauses | 256 / 512 |
| PB terms | 769 |
| CNF materialization | 26.928 s |
| Setup through solver initialization | 46.2197 s |
| Solve phase | 45.3737 s |
| Worker elapsed | 91.5935 s |
| Guarded elapsed | 92.8673 s |
| Minimum available physical memory | 1,488,977,920 bytes |
| Worker reaped | yes |

| Residual/search measurement | Result |
|---|---:|
| Clauses streamed | 1,983 |
| Input fraction processed | 0.0299824% |
| Residual introductions | 1,303 |
| Exact functional eliminations | 273 |
| Ordinary DP eliminations | 0 |
| AND / XOR projections | 137 / 136 |
| Active clauses | 19,930 |
| Maximum boundary variables | 1,031 |
| Cumulative generated clauses | 56,440 |
| Streamed inputs + generated clauses | 58,423 |
| Targeted attempts | 272 |
| Branch probe calls | 544 |
| Inconclusive targeted attempts | 271 |
| Common-forced-literal events | 1 |
| Forced-variable events | 0 |
| Contradictory-probe events | 0 |
| Raw steps over seven | 135 / 273 |
| Cleanup reductions to at most seven | 0 / 135 |
| Maximum raw new clauses | 816 |
| Maximum surviving new after cleanup | 816 |
| Decisions / guesses | 0 / 0 |
| UNSAT flag | false |
| Model / recovered key | none |

The final AND-typed carry elimination generated 816 clauses, all of which
survived sound cleanup. The seven-clause target therefore still fails directly;
these measurements do not prove that another representation cannot be smaller.

### The single common-literal event

At backward clause index 1,035, an XOR-typed sum variable with occurrence
product 9 produced one common-forced-literal event:

```text
active clauses    1,032 -> 1,030
boundary vars     1,030 -> 1,028
raw clauses in following exact elimination: 4
UNSAT: false
```

The event applied only consequences common to both noncontradictory branches;
it was not a guess.

## Direct comparison with no targeted probing

The preceding `recursive_carry_stream_20261231` run used the original endpoint
representation and no targeted probes. At the final time snapshots:

| Measurement | No targeted probes | Dual endpoints + probes | Change |
|---|---:|---:|---:|
| Solve time | 45.4181 s | 45.3737 s | similar |
| Clauses streamed | 2,403 | 1,983 | -17.48% |
| Exact eliminations | 393 | 273 | -120 |
| Active clauses | 40,030 | 19,930 | fewer only because progress differed |
| Generated clauses | 116,620 | 56,440 | fewer only because progress differed |

Comparing those final active-clause counts as though they represented equal
progress would be misleading. At the **same** 1,983 streamed clauses and 273
eliminations, the no-probe run had exactly:

```text
active clauses                  19,930
cumulative generated clauses    56,440
last raw/surviving new clauses  816 / 816
```

These are identical to the targeted run.

The complete transition comparison found:

- 269 of 273 elimination records identical across clause index, gate kind,
  adder role, raw/surviving clauses, active before/after, net change, cumulative
  generation, and UNSAT status;
- only eliminations 2–5 differed, immediately after the common-literal event;
- eliminations 2–4 had two fewer active clauses in the targeted run;
- elimination 5 reconverged to the same active count;
- raw and cumulative generated clause counts matched at every one of the 273
  eliminations.

Thus the successful probe had a temporary two-clause effect but **no lasting
effect on the measured residual trajectory**. The remaining 271 probes were
inconclusive. On this prefix, targeted probing cost time without improving the
elimination path. This does not rule out an effect later in the circuit, but no
such effect was observed.

See `analysis.json` for all four differing transition records and the full
comparison.

## Observed `7*N` checks

For `N = 1,040,181`, strict `7*N` is 7,281,267 and the inclusive cap was
7,281,266.

| Quantity | Observed | Check |
|---|---:|---|
| Maximum live active clauses | 19,930 | below cap |
| Cumulative generated clauses | 56,440 | below cap |
| Streamed inputs + generated clauses | 58,423 | below `7*N` |

No resource cap fired. These are only observed-prefix checks over 0.0299824% of
the input. They do not bound the remaining 6,611,897 clauses, future residual
width, cleanup work, or asymptotic runtime.

## Files

Implementation:

- `dual_endpoint_builder.py`: shared symbolic `d`, 256 free nonce bits, exact
  RFC6979 equivalences, and ECDSA arithmetic;
- `targeted_carry_sword.py`: state-safe targeted failed-literal probing;
- `dual_endpoint_worker.py`: backward stream, PB closure, selective adder index,
  and public acceptance checks;
- `run_dual_bounded.py`: external time/memory guard and worker reaping;
- `test_dual_endpoint.py` and `analyze_dual.py`: correctness and consistency
  checks.

Results:

- `test_results.json`;
- `dual_r0_worker.json`, `dual_r0_attempt.json`, `dual_r0.log`, and
  `dual_r0_steps.jsonl`;
- `dual_r64_worker.json`, `dual_r64_attempt.json`, `dual_r64.log`, and
  `dual_r64_steps.jsonl`;
- preserved initial memory-guard artifacts;
- `analysis.json`.

All work is contained in `dual_endpoint_carry_20261231/`; prior documents and
source files were not edited.
