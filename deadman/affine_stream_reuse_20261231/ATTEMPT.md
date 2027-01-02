# Reusing `affine_backward.py` and `affine_solve.py`

Date: 2026-12-31

## Bottom line

**Yes, parts of both files are reusable, and their combination got the 64-round
experiment past its previous initialization barrier.** The successful reuse was:

- the reverse last-use streaming schedule from `affine_backward.py`;
- the exact pseudo-Boolean affine invariant from `affine_solve.py`;
- `StreamingSword`'s incremental active-residual representation, with the large
  whole-formula lookahead indices disabled;
- guessing disabled, external time/memory guards, and full acceptance checks
  reserved for any returned model.

The full 64-round run executed 1,145 residual steps and streamed 1,430 clauses
without triggering the memory guard. It nevertheless ended at its time limit
with 161,994 active clauses and no model. **No key was recovered.**

This is a meaningful implementation improvement over the preceding attempts,
which stopped during solver initialization or bucket indexing before any reverse
step. It is not a full-round SAT result, and the early active-clause growth is a
serious remaining obstacle.

## What the two source files contain

### `affine_backward.py`

Useful mechanisms:

- reverse clause traversal;
- a `last_reverse` schedule computed as
  `total_clauses - 1 - first_forward_occurrence`;
- compact `head` and `next_var` arrays that activate variables when their final
  reversed occurrence arrives;
- incremental `StreamingSword.add_clause()` calls;
- the affine pseudo-Boolean metadata also used by `affine_solve.py`.

Liabilities when used wholesale:

- it retains all input clauses and a reversed list;
- passing `full_clauses` builds `full_pos` and `full_neg` whole-formula indices;
- it also duplicates every binary clause into `binary_clauses`;
- passing `all_gates` builds a large gate-incidence index for probing;
- its default decision policy permits unbacktracked guesses;
- its final output checks planted `d` but does not enforce the complete public
  `Q`/`r` acceptance boundary used in the newer experiments.

### `affine_solve.py`

Useful mechanisms:

- forward last-use scheduling;
- the exact integer invariant

  ```text
  c*k_eff + e = q*N + d
  ```

- conversion of that equality into `pb_terms` and `pb_rhs` over the bit literals;
- sound interval-bounds propagation inside `_probe_value`.

The invariant is a propagation aid, not a solution to the full-round nonlinear
nonce function. The script has the same whole-clause-index and default-guessing
liabilities as the backward script.

The original files under `sword_of_origin/` were not edited.

## Reused configuration

The new direct-stream worker uses the following configuration:

1. Build the same public CNF with `ClauseOnlyCNF`, retaining exact clauses but no
   optional gate-probe records.
2. Compute the reverse schedule from `affine_backward.py` using packed arrays.
3. Iterate `reversed(clauses)` directly instead of allocating a second reversed
   list.
4. Construct `StreamingSword` with:

   ```text
   full_clauses = None
   all_gates = None
   decision_guess = False
   ready_batch = 1
   decision_limit = 8
   ```

5. Install the 769-term full-round pseudo-Boolean equality from
   `affine_solve.py`.
6. Stop with an explicit time/resource status rather than converting exhaustion
   to UNSAT. If a model were returned, verify every original clause and public
   `Q`/`r` before accepting it.

Disabling `full_clauses` avoids `full_pos`, `full_neg`, and the binary-clause
copy. Disabling `all_gates` avoids the gate-probe incidence index. The tradeoff
is weaker lookahead: probing sees the active residual and affine invariant but
not future clauses or the omitted gate-probe metadata.

The shared builder helper in `full_round_recovery_20261231` was generalized to
accept a round count/factory and expose schedule and affine metadata. The
original Sword and the two named affine scripts remain unchanged.

## Schedule smoke tests at zero rounds

Before the full-round run, both direct schedules were compared on the smaller
zero-round circuit.

### Direct backward stream

The last progress record before the 60-second external timeout was:

```text
clauses streamed             853 / 207,735
active clauses                    119,853
residual steps                        539
history eliminations                   16
decisions                               0
guesses                               0
minimum available memory    3,713,142,784 bytes
```

Result: `ABORTED_EXTERNAL_TIMEOUT`; no model. See
`stream_affine_r0_attempt.json` and `stream_affine_r0.log`.

### Direct forward stream

The worker's final snapshot was:

```text
clauses streamed             161 / 207,735
active clauses                    101,399
residual steps                         42
history eliminations                   11
decisions                               0
guesses                               0
solve time                       57.4952 s
```

The nominal 30-second internal budget was exceeded inside an expensive clause
operation that could not be interrupted mid-call. The worker wrote its time-limit
result, and the external 60-second guard fired around worker exit. No model was
found. See `stream_affine_r0_forward_attempt.json`.

The backward schedule made more measured progress in this comparison, so it was
selected for the 64-round test. These zero-round results are implementation
observations, not a general ordering theorem for the two schedules.

### Two-pass forward gate-streaming variant

A second implementation avoided retaining the full clause list altogether:

- pass one recorded only clause counts and last-use positions;
- pass two used `StreamingCNF` to emit clauses and register functional gate
  definitions directly into the solver;
- the affine invariant and no-guessing policy were retained.

At zero rounds, this variant reached `SOLVER_START` but produced no ten-second
progress report before the 60-second external timeout. No model was returned.
See `two_pass_affine_r0_attempt.json`.

Thus the no-retained-clause design did not demonstrate a practical improvement
in its smoke test and was not selected for the full-round run.

## Full 64-round backward-stream result

Command:

```bash
python -B affine_stream_reuse_20261231/run_stream_bounded.py 64 90 45 backward
```

### Construction and resource use

```text
variables                              1,039,925
clauses                                6,613,368
CNF materialization                      25.156 s
setup including reverse schedule        29.8319 s
worker elapsed                          76.1287 s
guarded driver elapsed                  77.9642 s
minimum available physical memory    2,995,843,072 bytes
memory guard triggered                       no
```

This run got past the initialization stages that stopped all three preceding
full-round attempts. It also stayed above the 1 GiB available-memory reserve.

### Search snapshot at termination

```text
status                         ABORTED_TIME_LIMIT
clauses streamed                1,430 / 6,613,368
residual steps                          1,145
history eliminations                    115
active clauses                       161,994
maximum active clauses               161,994
boundary variables                     1,028
maximum boundary variables             1,031
decisions                                  0
forced decisions                         0
common decisions                         1
guesses                                  0
relaxed steps                           56
UNSAT flag                           false
model                                 none
key recovered                          no
```

The internal 45-second budget produced a 46.2967-second solve phase because the
deadline is checked between clause operations and cannot interrupt an expensive
operation already in progress. The 90-second external cap was not reached.

Progress records show the residual growth directly:

| Solve time | Clauses streamed | Active clauses | Residual steps | History |
|---:|---:|---:|---:|---:|
| 10.1 s | 1,311 | 53,466 | 1,111 | 81 |
| 21.7 s | 1,360 | 88,634 | 1,125 | 95 |
| 31.8 s | 1,395 | 121,614 | 1,135 | 105 |
| 42.9 s | 1,423 | 153,290 | 1,143 | 113 |
| final | 1,430 | 161,994 | 1,145 | 115 |

Only about 0.0216% of the input clauses had been streamed. No extrapolation of
the early growth rate is justified, but the observed state does not support a
claim of narrow residuals or practical full-circuit completion.

The pseudo-Boolean invariant contained 769 terms. It was enabled during probing,
but the experiment did not include a PB-disabled ablation, so its individual
contribution cannot be inferred from the single common decision or the step
counts. The clear measured improvement is the streaming schedule and removal of
whole-formula indices.

Machine-readable results:

- `stream_affine_r64_backward_worker.json`: final worker metrics;
- `stream_affine_r64_backward_attempt.json`: external guard and resource record;
- `stream_affine_r64_backward.log`: timestamped progress records.

## What was gained, and what was not

Gained:

- actual 64-round residual steps instead of initialization-only aborts;
- lower memory pressure despite materializing the exact full CNF;
- a no-guessing run with explicit resource status;
- a working integration point for the affine pseudo-Boolean invariant.

Not gained:

- no satisfying assignment or recovered key;
- no isolated evidence that PB propagation improves search;
- no functional gate projection in the selected direct backward stream;
- no polynomial bound on active clauses, eliminations, or future work;
- no evidence that the run could traverse the remaining 6.61 million clauses;
- no P=NP or general secp256k1 consequence.

The two-pass variant demonstrates that removing the clause list is possible,
but its zero-round stall means it has not yet supplied a faster alternative.
The selected direct variant demonstrates progress but accumulates a large active
residual almost immediately.

## Files

Implementation:

- `stream_affine_worker.py`: direct forward/backward streaming with PB closure;
- `run_stream_bounded.py`: direct-stream external resource guard;
- `two_pass_affine_worker.py`: schedule-only first pass and gate-registering
  streaming second pass;
- `run_two_pass_bounded.py`: two-pass external resource guard.

Observations:

- `stream_affine_r0_attempt.json`;
- `stream_affine_r0_forward_attempt.json`;
- `two_pass_affine_r0_attempt.json`;
- `stream_affine_r64_backward_worker.json`;
- `stream_affine_r64_backward_attempt.json`;
- corresponding `.log` files.

## Next technical step

The selected backward stream currently lacks functional gate definitions during
elimination. A targeted next implementation is compact, backward gate-definition
registration without rebuilding the large gate-probe incidence index. That would
test whether exact gate projection reduces the observed active-clause growth
while preserving the memory gain. A PB-enabled/PB-disabled ablation on the same
schedule would then isolate the affine invariant's actual value.
