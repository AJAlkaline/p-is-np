# Full 64-round recovery attempt

Date: 2026-12-31

## Bottom line

**The reduced-round affine shortcut did not extend to 64 rounds, and no
full-round key was recovered.** Every private-key byte affected the full-round
nonce in executable dependency tests. The former 8-bit candidate family found
no accepted candidate, and three increasingly memory-conscious Sword
configurations were stopped by the physical-memory safety guard before any
reverse-residual step completed.

These are resource-aborted experiments, not UNSAT results and not a proof that
full-round recovery is impossible. They also do not establish a cryptographic
lower bound. They show that the particular constant-nonce/byte-projection route
used at zero, one, and two rounds is unavailable here, and that the current
in-memory reverse solver did not get far enough to evaluate its search behavior.

## Full-round dependency result

The full construction reads all 16 block words and expands the SHA-256 message
schedule through 64 rounds. Consequently all 32 private-key bytes and all 32
message bytes enter the RFC6979 HMAC/DRBG dataflow. This is fundamentally
different from the one- and two-round block-word truncations.

`probe_full_round.py` tested the executable reference and observed:

```text
private-key byte flips changing nonce       32 / 32
message byte flips changing nonce           32 / 32
random full-input == low-byte projection     0 / 64
structural private input bits                    256
former enumeration family's private bits           8
direct secret-input space                      2^256
```

The `2^256` value describes direct enumeration of the secret input to this
construction. It is **not** a proof that every possible attack requires that
much work. Byte-flip sensitivity similarly demonstrates dependence, not a
lower-bound theorem.

### The former 8-bit recovery family fails

The probe repeated the reduced-round recovery loop with the final private-key
byte varying over 256 values and all other private bytes fixed to zero. This is
not a valid canonical projection at 64 rounds; it was run to test the former
shortcut directly.

```text
candidate final bytes                    256
low-S signs / affine divisions            512
accepted public Q/r candidates               0
full-space search                           no
full-round key recovered                    no
elapsed                               8.2832 s
```

No planted key, nonce, truth row, or witness assignment was supplied to this
recovery loop.

## Why affine division no longer has a known left-hand side

After fixing a nonce candidate, the ECDSA relation still supports the same exact
word-level division:

```text
L = q*N + d,    0 <= d < N,
L = c*k_eff + e,
c = s*r^-1 mod N,
e = -z*r^-1 mod N.
```

At zero, one, and two rounds, a constant nonce or a small enumerable nonce
family made `L` available for each candidate. At 64 rounds, the unguessed
relation is instead

```text
c*k_eff(d,z) + e = q*N + d,
k_eff(d,z) = +/- RFC6979_64(d,z) mod N.
```

Here `d` affects both the nonlinear nonce and the remainder. Without a nonce
candidate or another constraint that determines it, there is no known constant
`L` for `AffineDivisionConstraint.derive()` to divide. Long division cannot
simultaneously discover a 256-bit nonlinear nonce and the private scalar.

Accordingly, the solver attempts used no arithmetic metadata. The standard
`WordLevelReverseSwordOfOrigin` configuration had `arithmetic=None`, meaning its
word shortcut was unavailable and execution was delegated to the exact reverse
fallback. The memory-light variants used the same exact reverse semantics.

## Exact full-round CNF size

`measure_full_round_cnf.py` built the circuit topology with a size-only encoder
that discarded emitted clauses and gate records. It reported:

```text
variables                              1,039,925
clauses                                6,613,368
literal occurrences                   23,273,226
size-only build time                     12.8176 s
rough minimal clause containers         0.4690 GiB
clauses/gates materialized                    no
```

The 0.4690 GiB figure is only a rough container indicator. It excludes literal
integer objects, gate metadata, solver occurrence indices, hash tables,
residual state, and allocator overhead. The later full materializations used
substantially more memory. Both the standard and memory-light full builds that
completed confirmed the same variable and clause counts.

## Bounded solver attempts

Every worker ran under an external driver with a 1 GiB available-physical-memory
reserve. The driver terminated and reaped the worker when that reserve was
crossed. No background solver process was left running.

### Attempt summary

| Configuration | External / solver budget | Observed elapsed | Furthest observed phase | Result |
|---|---:|---:|---|---|
| Standard | 75 s / 40 s | 38.1336 s | solver initialization | `ABORTED_MEMORY_GUARD` |
| Memory-light | 90 s / 45 s | 59.1072 s | bucket indexing, 0 steps | `ABORTED_MEMORY_GUARD` |
| Lean clause-only | 90 s / 45 s | 24.2946 s | circuit build | `ABORTED_MEMORY_GUARD` |

None of these statuses was returned by the SAT algorithm as a logical verdict.
They were assigned by the external resource guard after terminating the worker.
No attempt produced a model, recovered key, or completed reverse-residual step.

### 1. Standard construction

The standard worker retained the complete normalized input representation and
functional gate metadata. Its full CNF build completed:

```text
variables                  1,039,925
clauses                    6,613,368
build time                   34.283 s
```

Memory crossed the guard during solver initialization, before `SOLVER_START`.
Minimum observed available physical memory was 1,066,864,640 bytes, just below
the 1,073,741,824-byte reserve.

Result file: `full_round_solver_attempt.json`.

### 2. Memory-light construction

The memory-light subclass avoided the standard constructor's full normalized
copy of every clause. It retained the builder's exact constant-folded clauses,
including any logically harmless duplicates, and relied on later residual
normalization as usual. Original-CNF model verification remained enabled.

The constructor change was regression-tested on 100 random small CNFs with
explicit duplicate-clause cases. Every verdict matched exhaustive enumeration,
and every returned model verified. Results are in `memory_light_tests.json`.

The full-round build and solver initialization then completed:

```text
build time                   31.993 s
solver start                    reached
progress sample              bucket_index
reverse steps                       0
```

After 11 seconds in bucket indexing, available memory reached 1,057,525,760
bytes and the guard stopped the worker. Result file:
`full_round_solver_light_attempt.json`.

### 3. Lean clause-only construction

A final configuration removed optional functional-gate metadata as well,
leaving exact Davis–Putnam elimination rather than functional gate projection.
This reduced the intended metadata footprint but removed the most efficient
elimination path.

In this run, the guard triggered during circuit construction after 24.2946
seconds, before `BUILD_DONE`. Minimum observed available memory was
1,025,622,016 bytes. It produced no solver steps or model. Result file:
`full_round_solver_lean_attempt.json`.

The different stopping points across runs are resource observations, not
performance rankings. Other processes and allocator behavior affect available
physical memory, and no controlled memory benchmark was attempted.

## Interpretation

The completed experiments support the following narrow conclusions:

1. The zero/one/two-round low-dimensional nonce projection is not valid for the
   full 64-round construction.
2. Fixing only the final private-key byte no longer determines the nonce, and
   the former 512-division candidate family did not recover the key.
3. The exact full-round CNF is large but constructible: about 1.04 million
   variables and 6.61 million clauses in this encoding.
4. The current reverse solver's ordinary in-memory initialization exceeded the
   configured safety margin before useful search occurred.

The experiments do **not** show:

- that the full-round instance is UNSAT;
- that no full-round satisfying witness exists;
- that full-round recovery is exponential for every possible algorithm;
- that a residual width or branch bound holds;
- that reverse Sword would fail given a more memory-efficient representation;
- any P=NP or general secp256k1 result.

## Reproduction

From the workspace root:

```bash
python -B full_round_recovery_20261231/probe_full_round.py
python -B full_round_recovery_20261231/measure_full_round_cnf.py
python -B full_round_recovery_20261231/test_memory_light_sword.py
python -B full_round_recovery_20261231/run_full_round_bounded.py 75 40
python -B full_round_recovery_20261231/run_full_round_bounded.py 90 45 light
python -B full_round_recovery_20261231/run_full_round_bounded.py 90 45 lean
```

The last three commands intentionally enforce the same external time and
memory guards used in this report.

## Files

Observations:

- `full_round_dependency.json`: full-round byte sensitivity and failed reduced
  candidate family;
- `full_round_cnf_size.json`: exact circuit counts from the size-only build;
- `full_round_solver_attempt.json`: standard guarded attempt;
- `full_round_solver_light_attempt.json`: memory-light guarded attempt;
- `full_round_solver_lean_attempt.json`: clause-only guarded attempt;
- `memory_light_tests.json`: small-CNF regression results.

Implementation and logs:

- `probe_full_round.py`;
- `measure_full_round_cnf.py`;
- `full_round_worker.py`;
- `full_round_worker_light.py`;
- `full_round_worker_lean.py`;
- `memory_light_sword.py`;
- `run_full_round_bounded.py`;
- `test_memory_light_sword.py`;
- `full_round_solver.log`, `full_round_solver_light.log`, and
  `full_round_solver_lean.log`.

No earlier source or report was edited.

## Next technical boundary

The immediate obstacle is initialization memory, not an observed explosion of
reverse residuals: no reverse steps were reached. A meaningful next attempt
needs an out-of-core or packed clause representation and streaming activation
buckets, so the 6.6 million input clauses do not coexist in several Python
object-heavy representations. Only after that boundary is crossed can the
full-round residual behavior itself be measured.
