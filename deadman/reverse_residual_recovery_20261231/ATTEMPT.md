# Reverse-residual Sword recovery attempt

Date: 2026-12-31

## Scope and bottom line

This folder contains a new `ReverseSwordOfOrigin` subclass of the existing
`SwordOfOrigin`, plus public-only recovery cross-checks for the reduced-round
RFC6979 circuit. The original validated solver was not edited.

Two different claims must be kept separate:

1. **Public-only zero-round recovery: successful.** The degenerate zero-round
   nonce is input-independent. Affine ECDSA inversion recovers the planted
   secp256k1 private key from public data, and an independently constructed
   assignment satisfies every clause of the generated CNF.
2. **Recovery by Sword: not established by the completed runs.** The full
   zero-round circuit run returned `ABORTED`, not `SAT` or `UNSAT`. A longer
   optimized, public-folded Sword run is recorded below. No result here is a
   full-round RFC6979 recovery, a general secp256k1 attack, or a polynomial-time
   SAT algorithm.

The reduced value tested is:

```text
d = 0x57800ad7f55f18285b3b2f241f173a5c17eb39527fe3bffe89ffe640bde008eb
k_eff = 0xa827999ced9eba14f1bbcdc8953fd4e8443949fc6c15a2307e0f66ac6f833464
```

The key matches the planted value and public `Q`; the signature `r` check also
passes. These facts alone do **not** mean that Sword found the key.

## Important circuit boundary

The CNF contains the nonce/arithmetic verifier relation. Public elliptic-curve
point `Q` is **not compiled into the CNF as an elliptic-curve constraint**.
It is an independent acceptance gate after solving. A credible Sword recovery
must therefore satisfy all of the following:

- every generated CNF clause;
- the integer affine identity, when the folded arithmetic instance is used;
- `x(k_eff G) mod n == r`;
- `d G == Q`;
- equality with planted `d`, used only as an after-the-fact score.

No planted key or planted CNF assignment is supplied to the Sword constructor.

## Reverse Sword construction

`reverse_sword.py` implements:

- highest-variable-first, output-to-input traversal;
- clause buckets indexed by each clause's highest variable;
- exact existential Davis–Putnam elimination of finished variables;
- direct functional projection for complete AND, OR, XOR, XOR3, MUX, and MAJ
  gate definitions;
- Sword residual cleanup, local forcing, XOR consolidation, and model lifting;
- exact two-sided recursive branching when the live residual exceeds its
  configured limit;
- an explicit `ABORTED` state for timeout/resource exhaustion, never silently
  converted to `UNSAT`;
- full original-CNF model verification before a `SAT` result can escape.

Full-adder metadata is represented by its XOR3 and MAJ gates. The separate
`fa` metadata records are not treated as independent single-output gates.

Two scheduling bugs were found and fixed during testing:

- a variable forced by preprocessing still has to have its activation bucket
  visited, or its pending clauses can be stranded;
- branching on a not-yet-activated variable must not remove its bucket from
  the future schedule.

## Performance work

Whole-formula preprocessing initially prevented any reverse steps: two runs
hit their external 300-second limits during initialization. The large-instance
path therefore supports index-only initialization, with propagation deferred
until reverse buckets activate.

Sparse residual XOR rows were then compacted to only the variables actually
present. Keeping those rows in compact numbering during propagation removed
the dominant 37,659-bit global-bitmask conversion cost. A short profile
improved from 183 reverse steps in 8 seconds to 569; omitting optional residual
ANF inference reached 598 in the same profile configuration.

Removing RUP after every elimination was also tested, but it caused rapid
residual growth and degraded the same profile to 68 steps. That option was
reverted for the actual recovery attempts. Exact elimination and final model
verification remain enabled.

## Completed full-circuit Sword run

Command:

```bash
python -B reverse_residual_recovery_20261231/run_reverse_sword.py 0 280
```

Measured result for the full zero-round instance:

```text
status                    ABORTED
variables                  37,659
clauses                   207,735
elapsed                   262.21 s
reverse steps                 113
eliminations                   85
gate eliminations              85
max new clauses                26
max boundary variables         54
recursive branches              0
```

This run used index initialization and gate elimination but predates the final
compact-basis optimization. It produced no model. Its residual statistics are
measurements of this circuit and schedule, not a general width bound.

## Public-only zero-round recovery

At zero rounds, the compression construction degenerates componentwise to
`H' = 2H mod 2^32`. The resulting RFC6979 output is independent of `d` and `z`.
`public_round0_crosscheck.py` demonstrates input independence with two
different public test inputs, tries the two low-S nonce signs, performs affine
ECDSA inversion, and accepts only the unique result matching `Q` and `r`.

Results are in `public_round0_recovery.json`:

```text
status                     RECOVERED_AND_VERIFIED
nonce input independence   true
Q match                    true
signature r match          true
planted d match            true
general-round claim        false
```

`verify_public_round0_cnf.py` then constructs an assignment from this public
recovery and evaluates the circuit gates. Results in
`public_round0_cnf_witness.json`:

```text
gates evaluated             37,144
full CNF clauses           207,735
bad CNF clauses                  0
Q match                     true
planted d match             true
```

This proves that the generated zero-round CNF has a valid public-derived
witness. It does not prove that reverse Sword can find that witness.

## Public-folded Sword recovery attempts

`folded_round0_sword.py` uses only the public zero-round constant nonce. It
builds the remaining affine ECDSA arithmetic relation with symbolic `d` and
quotient, then calls `ReverseSwordOfOrigin`. It tries at most two public nonce
signs and applies the full acceptance gates above.

Early 75-second runs, before the final compact-basis optimization, completed
448 and 452 steps and returned `ABORTED` with zero recursive branches. The
nonce fold reduced the full circuit only from 207,735 to 207,470 clauses; the
large constant-multiplication arithmetic network dominates both encodings.

Final optimized long run, using the first public nonce candidate and a
360-second solver budget:

```text
status                    ABORTED
variables                  37,658
clauses                   207,470
elapsed                   363.37 s
reverse steps                 951
eliminations                  691
gate eliminations             475
recursive branches              0
model                      none
```

Thus the final optimized run did **not** recreate `d` with Sword. Its much
slower later-step throughput compared with the short initial profile shows
that the early profiling rate does not extrapolate through the arithmetic
network. No second nonce-sign attempt was made in this long configuration.

## Correctness validation

All tests use `python -B`; bytecode generation is disabled in the sources.

- `test_reverse_sword.py`: 500 random small formulas checked against brute
  force, 100 binary-equivalence cases, deterministic SAT/UNSAT families,
  pigeonhole cases, relaxed pigeonhole SAT, and XOR cases. All passed and all
  returned SAT models were verified.
- `test_recursive_branches.py`: 500 random small formulas with forced
  branching checked against brute force, plus relaxed PHP(5,4). All passed;
  121 recursive branches were exercised.
- `test_light_reverse.py`: 500 random small formulas in each of light and
  index preprocessing modes checked against brute force. The index case also
  exercises no-ANF and no-RUP optional inference paths. All passed.
- `test_gate_projection.py`: all six gate types matched exhaustive existential
  projection and ordinary Davis–Putnam projection on every assignment.
- `test_gate_elimination.py`: 100 planted random circuits, 200 pinned SAT/UNSAT
  instances, and 100 unpinned SAT instances passed. All verdicts matched
  exhaustive input enumeration and all models verified.

These are finite regression tests, not a proof of universal completeness or
polynomial runtime. Recursive branching remains worst-case exponential.

## Files

- `reverse_sword.py`: modified reverse recursive Sword implementation.
- `run_reverse_sword.py`: full zero-round CNF experiment and acceptance gates.
- `folded_round0_sword.py`: public nonce fold followed by Sword arithmetic solve.
- `public_round0_crosscheck.py`: independent public-only zero-round recovery.
- `verify_public_round0_cnf.py`: independent full-CNF witness evaluation.
- `recover_reverse.py`: earlier snapshot/backtracking streaming baseline.
- `test_*.py`: correctness and regression tests.
- `*_results.json`, `*_recovery.json`, `public_round0_cnf_witness.json`:
  machine-readable observations.
- `reverse_profile.txt`: final short profiling snapshot; profiling settings are
  not themselves a recovery result.

## Remaining limitations and next work

- One-round and full 64-round recovery were not solved or validated by these
  experiments. Zero-round input independence is a degenerate test artifact and
  does not carry over to them.
- No full-circuit Sword model has been accepted so far.
- `Q` remains an external gate. Extending the CNF with elliptic-curve point
  verification would make the input instance larger, not easier.
- The reverse schedule is exact where it completes, but there is no polynomial
  bound on residual size, elimination work, or recursive branches.
- A useful next implementation is word-level arithmetic propagation through
  the multiplier/adder network, with CNF residual solving as a fallback. The
  present bit-level reverse loop spends most of its budget inside that network.
