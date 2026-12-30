# Validation of one-solution residual consolidation

## Global SAT preservation and model lifting after variable merging

**Status: this is not a proof of P=NP.** The experiment implements an exact small-instance validator for the proposed one-solution relaxation. It shows that safe local-equivalence merging preserves global SAT and model lifting but does not reliably reach seven clauses. Aggressive merging according to one local model always reaches the size bound in the sample, but frequently destroys the last global model. The results apply to the two implemented consolidation strategies, not to every conceivable consolidator.

All files in this directory are new. No prior project file was edited.

---

## 1. What the one-solution relaxation requires

Preserving every satisfying assignment is unnecessary. A bounded residual reduction is valid for one-solution search if:

1. **SAT preservation:** if the original residual is SAT, the reduced residual is SAT.
2. **No false SAT:** if the reduced residual is SAT, the original residual is SAT.
3. **Model lifting:** a model returned for the reduced residual can be mapped back to a model of the original residual.
4. **Bounded size:** the reduced residual satisfies the seven-clause bound.

The validator checks the stronger condition that **every** model of the reduced residual lifts correctly, not merely one selected model.

Equisatisfiability plus lifting permits dropping satisfying assignments, but not dropping the last one.

---

## 2. Two parity-aware variable-consolidation strategies

Given a boundary variable \(x\), let \(B_x\) be its incident block. The implementation exhaustively enumerates the local models of \(B_x\) on small instances.

### Safe merging

For each local variable \(v\), construct its truth signature over **all** local models.

Two variables are merged when their signatures are equal or complementary. Thus the block entails

\[
u\leftrightarrow v
\quad\text{or}\quad
u\leftrightarrow\neg v.
\]

Because \(B_x\) is a subset of the full residual, these equivalences are also entailed by the full residual. Parity-aware substitution therefore preserves global satisfiability and supports model lifting.

This strategy is exact, but it may find no equivalences or leave more than seven clauses.

### Aggressive merging

Choose the first satisfying assignment of the local block. Merge variables according to whether they agree or disagree **in that one assignment**.

This generally produces many more merges and a much smaller residual. However, agreement in one local model is not an entailed equivalence. The merge can eliminate every globally extendible assignment.

### Common representation

Both strategies rewrite positive and negative literals through a representative variable and a parity bit. They remove duplicate literals, tautological clauses, and duplicate clauses. A lifting map assigns every original variable from its representative and parity.

If the local block is UNSAT, the implementation returns an explicit contradictory residual; this is sound because an unsatisfiable clause subset implies global UNSAT.

---

## 3. Exact validator

For each small input, the test computes:

- every model of the original residual;
- every model of the consolidated residual;
- whether SAT/UNSAT status is preserved;
- whether every consolidated model lifts to an original model;
- whether the consolidated residual has at most seven clauses.

A **valid bounded consolidation** requires all applicable conditions simultaneously.

The exhaustive enumerator is test-only ground truth. It is not proposed as a polynomial-time subroutine.

---

## 4. Unique-model counterexample

The previously discovered six-variable exact-3CNF has exactly one model. For boundary variable \(x_1\):

- nine clauses are incident;
- its local block has 14 satisfying assignments;
- safe merging finds no local equivalences;
- safe merging leaves all 19 clauses and remains globally valid, but exceeds the size bound;
- aggressive merging performs five variable merges and reduces the residual to two clauses;
- the aggressive residual is UNSAT, although the original residual has one model.

Observed result:

```text
unique-model exact-3CNF: original SAT=True, models=1
  safe: local clauses=9, local models=14, merges=0,
        clauses after=19, merged SAT=True, all models lift=True,
        valid bounded=False
  aggressive: local clauses=9, local models=14, merges=5,
              clauses after=2, merged SAT=False, all models lift=True,
              valid bounded=False
```

“All models lift” is vacuously true for the aggressive UNSAT residual. SAT preservation fails: the merge discarded the only global model.

This is a direct example of why small size and global validity are separate requirements.

---

## 5. Odd parity triangle

For the exact-3CNF odd parity triangle:

- the original formula is UNSAT;
- the selected boundary block has eight clauses and 32 local models;
- safe merging performs two merges and leaves four clauses;
- aggressive merging performs six merges and leaves four clauses;
- both residuals remain UNSAT.

Thus both strategies produce valid bounded consolidations on this instance. The earlier counterexample remains important: local block SAT does not itself imply global SAT, but a consolidation that preserves UNSAT is still valid.

---

## 6. Random exact-3CNF results

The deterministic test examined 200 exact-3CNFs with:

- 4–7 variables;
- a selected variable having more than seven incident clauses;
- a satisfiable selected local block;
- exhaustive global ground truth.

Of these instances, 194 were globally SAT and six were globally UNSAT.

| Measurement | Count |
|---|---:|
| Safe merges with at least one merged variable | 68 |
| Safe residuals within seven clauses | 52 |
| Safe valid bounded consolidations | 52 |
| Aggressive merges with at least one merged variable | 200 |
| Aggressive residuals within seven clauses | 200 |
| Aggressive consolidations preserving semantics | 131 |
| Aggressive valid bounded consolidations | 131 |
| Aggressive merges destroying every model of a SAT instance | 69 |
| Aggressive merges introducing SAT on an UNSAT instance | 0 |
| Aggressive SAT residuals with a model that failed lifting | 0 |

Every safe merge passed the semantic validator. Thus all 52 safe residuals within the size bound were valid bounded consolidations. The other 148 safe cases did not achieve the required size, not because they lost correctness.

Every aggressive merge achieved the size bound, but only 131 of 200 were semantically valid. All observed aggressive semantic failures were SAT instances reduced to UNSAT—exactly the forbidden loss of the last global model.

The first random aggressive failure was a seven-variable SAT instance whose 14 clauses collapsed to two and whose consolidated residual was UNSAT.

This sample is not a probability estimate for arbitrary 3CNF. It is an exhaustive correctness test over the generated small instances.

---

## 7. Interpretation

The experiments separate three claims:

| Claim | Experimental/mathematical status |
|---|---|
| Dropping some satisfying assignments is acceptable | **Yes**, if one global model remains and lifting works |
| Equivalences entailed by a local subset are safe to merge globally | **Yes**, proved by entailment and checked exhaustively |
| Safe local-equivalence merging always reaches seven clauses | **No in the tested implementation**: 52/200 reached the bound |
| Agreement in one local model is a safe global equivalence | **False**: 69 SAT instances lost every model |
| Achieving seven clauses proves global validity | **False**: aggressive residuals were small but UNSAT on SAT inputs |
| Some other consolidation algorithm can always pass the validator | **Open; not tested** |
| The current results prove no consolidator can work | **Not claimed** |

A successful new consolidator can be plugged into this validator. To support the proposed polynomial route, it must constructively achieve both semantic validity and bounded size at every step, without using exhaustive global enumeration.

---

## 8. Reproduction

Run from the workspace root:

```bash
python -B consolidation_validation_20261228/consolidation_validator.py
```

The test is deterministic. It checks:

- the six-variable unique-model exact-3CNF;
- the odd parity exact-3CNF;
- 200 random over-7, locally satisfiable blocks against exhaustive global ground truth;
- safe-merge semantic validity on every case;
- SAT preservation, model lifting, and clause count for both strategies.

Headline output:

```text
safe valid bounded: 52
aggressive valid bounded: 131
aggressive lost all SAT models: 69
aggressive introduced SAT on UNSAT: 0
aggressive bad model lifting: 0
```

---

## 9. Bottom line

The one-solution relaxation is valid, and the validator directly tests it. Safe merging supplies correctness but not a universal seven-clause bound; aggressive merging supplies the bound but not correctness.

The missing construction is a polynomial-time consolidator that always achieves **both**. Until such a rule passes this global SAT-preservation and model-lifting invariant—and has a worst-case cost proof—the residual method remains a heuristic partial solver rather than a P=NP proof.
