# Literal implementation of the exact over-7 rule

## Exact local testing, mandatory symbolic consolidation, and raw verdict validation

**Status: this is not a proof of P=NP.** The requested rule was implemented literally with no final-residual exception and no Boolean-bit guesses. The parity-class merge met the seven-clause requirement on every tested trigger, and no false local-UNSAT termination occurred in the sample. However, the merge destroyed the last global model on 50 satisfiable instances, causing false final UNSAT verdicts under the raw rule.

All files in this directory are new. No prior project file was edited.

---

## 1. Rule implemented

For each new residual/boundary variable:

1. Count its incident residual clauses.
2. If the count is at most seven, continue without consolidation.
3. If the count exceeds seven, perform an exact local satisfiability test.
4. If the local block is UNSAT, immediately return UNSAT.
5. Otherwise, symbolically merge variables and require the incident block to contain at most seven clauses afterward.
6. Continue through all input variables, with no special final-residual exception.
7. Decide the remaining residual exactly and lift a candidate model through the accumulated parity map.

No Boolean value is guessed.

### Concrete merge operator

The symbolic merge is the previously defined parity-class operator based on one exact local model. Variables are merged according to whether they agree or disagree in that model, and the rewrite is applied through the full current residual.

This makes the merge step concrete and reproducible. The results therefore apply to this instantiation of the requested symbolic merge; a different merge operator would require separate validation.

The exact local and final enumerators are exhaustive small-instance test oracles, not proposed polynomial-time subroutines. For width-at-most-three incident clauses, the local decision itself can alternatively be performed by two 2SAT calls.

---

## 2. Separate properties being tested

The experiment distinguishes:

### Trigger property

An over-7 block is tested exactly, and local UNSAT causes immediate termination.

### Size property

After every consolidation, the new boundary variable's incident block must contain at most seven clauses.

### Symbolic property

No Boolean bits are guessed; variables remain parity representatives.

### Global one-model validity

If the original residual is SAT, consolidation must preserve at least one globally extendible model. If the final residual is UNSAT, the raw rule returns UNSAT, so any earlier loss of all models produces a false verdict.

Meeting the first three properties does not imply the fourth.

---

## 3. Unique-model exact-3CNF

The original six-variable formula has exactly one satisfying assignment.

Observed execution:

- one over-7 trigger occurred;
- the local block was exactly SAT, so consolidation was required;
- five unforced symbolic merges occurred;
- the consolidated block contained two clauses, satisfying the size requirement;
- no Boolean bit was guessed;
- the final residual was UNSAT;
- the raw rule returned UNSAT.

The original formula is SAT, so this is a **false UNSAT verdict**.

The local trigger worked as specified, and consolidation achieved the requested size. Global validity failed because the symbolic merge discarded the original's only model.

---

## 4. Odd parity triangle

The original exact-3CNF is UNSAT.

Observed execution:

- one over-7 trigger occurred;
- six unforced symbolic merges occurred;
- the consolidated block contained four clauses;
- the final residual was UNSAT;
- the raw rule returned UNSAT.

The verdict agrees with exhaustive ground truth on this instance.

---

## 5. Random exact-3CNF results

The deterministic test ran 200 exact-3CNFs with 4–7 variables. Exhaustive original ground truth found 195 SAT instances and five UNSAT instances.

| Measurement | Count |
|---|---:|
| Raw rule SAT verdicts | 145 |
| Raw rule UNSAT verdicts | 55 |
| Consolidation aborts | 0 |
| False UNSAT verdicts | 50 |
| False SAT verdicts | 0 |
| SAT candidates that failed model lifting/verification | 0 |
| Exact local-UNSAT terminations | 2 |
| False UNSAT verdicts occurring at a local trigger | 0 |
| False UNSAT verdicts occurring at the final residual | 50 |
| Runs with every post-consolidation block within seven clauses | 200 |
| Boolean-bit guesses | 0 |

### What succeeded

- The over-7 trigger and exact local test were implemented as requested.
- Both local-UNSAT terminations agreed with global UNSAT ground truth.
- Every required consolidation reached seven or fewer incident clauses.
- No run aborted because the size reduction failed.
- Every raw SAT candidate lifted to a model satisfying the original formula.
- No Boolean bits were guessed.

### What failed

Fifty satisfiable originals became UNSAT residuals after symbolic consolidation. Since the rule has no final exception and treats final UNSAT as decisive, all 50 produced false UNSAT verdicts.

Thus the exact trigger and size behavior succeeded in the sample, but the claimed one-model preservation of the symbolic merge did not.

---

## 6. Interpretation

The results separate the rule into sound and unproved components:

| Component | Status in this implementation |
|---|---|
| Over-7 alone triggers an exact test | Implemented exactly |
| Local UNSAT implies UNSAT of the current residual | Mathematically sound |
| Every tested over-7 SAT block consolidated to at most seven clauses | 200/200 runs |
| No Boolean-bit guesses | All runs |
| The symbolic merge preserves at least one original global model | **False for this merge operator** |
| Final UNSAT always implies original UNSAT after merging | **False: 50 counterexamples in the sample** |
| Final SAT with successful model lifting implies original SAT | Sound; 145 verified cases |

A local contradiction after earlier lossy merges would also require provenance analysis, even though no false local-trigger verdict occurred in this particular sample.

---

## 7. What a corrected universal rule requires

The trigger and seven-clause cap can remain unchanged. The missing requirement is a symbolic merge operator with a constructive certificate that:

1. if the current residual has a global model, at least one remains after merging;
2. a model of the merged residual lifts to a model of the current residual;
3. the incident block is reduced to at most seven clauses;
4. all merge and certificate work is polynomial-time.

Under those conditions, local/final UNSAT would be globally sound and the one-solution relaxation would suffice.

The one-local-model parity merge does not supply conditions 1 and 2. The experiment does not prove that no other merge operator can do so.

---

## 8. Reproduction

Run from the workspace root:

```bash
python -B exact_rule_20261228/exact_rule.py
```

The deterministic test checks:

- the unique-model exact-3CNF;
- the odd parity exact-3CNF;
- 200 random exact-3CNFs against exhaustive original ground truth;
- exact over-7 local testing and immediate UNSAT behavior;
- mandatory symbolic consolidation to seven clauses;
- no final-residual exception;
- zero Boolean-bit guesses;
- final candidate lifting and independent original-model verification.

Headline output:

```text
rule SAT: 145
rule UNSAT: 55
rule ABORTED: 0
false UNSAT: 50
false SAT: 0
false UNSAT at local trigger: 0
false UNSAT at final residual: 50
all post-consolidation blocks within 7: 200
bit guesses: 0
```

---

## 9. Bottom line

The requested rule is mechanically implementable, and the tested parity merge achieves its symbolic seven-clause requirement. It is not a sound universal SAT/UNSAT algorithm because symbolic consolidation can eliminate the last global model, after which the raw rule falsely reports UNSAT.

The remaining proof obligation is precise: construct a seven-clause symbolic merge that preserves global extendibility and model lifting on every residual.
