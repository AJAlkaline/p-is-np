# Bounded-resolution certificates for symbolic merging

## A non-model extendibility argument with explicit proof verification

**Status: this is not a proof of P=NP.** The experiment constructs and verifies resolution certificates for variable equivalences used in symbolic merging. Unlike the preceding global-model certificate, these certificates do not supply a satisfying assignment. The method solves the unique-model counterexample without a witness oracle and produces no false verdicts. Hard resolution budgets and the seven-clause requirement leave 74 of 200 random instances undecided.

All files in this directory are new. No prior project file was edited.

---

## 1. Certificate goal

For a candidate symbolic relation between variables \(u,v\), the algorithm seeks a resolution proof that the **full current residual** entails either

\[
u\leftrightarrow v
\]

or

\[
u\leftrightarrow\neg v.
\]

Such a proof certifies that the relation is globally forced. Merging the variables therefore preserves satisfiability and supports model lifting without knowing any satisfying assignment.

The candidate relations are checked over all variable pairs in the over-7 boundary block; no local satisfying assignment is used to justify their validity.

---

## 2. Resolution certificates

A resolution step derives

\[
\frac{A\lor x\qquad B\lor\neg x}{A\lor B}.
\]

The implementation builds a bounded resolution closure from the current residual. Each derived clause stores:

- its two parent clause indices;
- the resolved pivot;
- the resulting canonical clause.

An independent verifier replays every derivation and rejects an incorrect parent, pivot, or resolvent.

Tautologies and duplicate clauses are discarded. A new clause already subsumed by an available stronger clause is treated as redundant for the search. Derived clauses wider than the selected width cap are not added.

### Equality certificate

A proof of \(u\leftrightarrow v\) requires available clauses subsuming

\[
(\neg u\lor v)
\quad\text{and}\quad
(u\lor\neg v).
\]

### Opposition certificate

A proof of \(u\leftrightarrow\neg v\) requires clauses subsuming

\[
(u\lor v)
\quad\text{and}\quad
(\neg u\lor\neg v).
\]

Initial clauses and derived resolution clauses may serve as witnesses. A shorter clause subsuming a target is stronger and therefore also proves the target.

### UNSAT certificates

Two forms are recognized:

1. an explicitly derived empty clause;
2. certified parity relations whose transitive combination is contradictory.

The second form proves UNSAT because the full residual entails incompatible constraints such as \(u=v\) and \(u=\neg v\).

---

## 3. Exact-rule integration

The over-7 rule remains:

1. At most seven incident clauses: continue.
2. More than seven: perform an exact local test.
3. Local UNSAT: return UNSAT.
4. Local SAT: construct a bounded resolution closure for the full residual.
5. If the closure proves UNSAT, return UNSAT.
6. Otherwise, merge every certified parity relation using a parity union structure.
7. Require the new incident block to contain at most seven clauses.
8. Abort explicitly if no certified merge exists or the clause cap fails.

At the end, exact small-instance residual evaluation produces a model or UNSAT. A model is lifted through the cumulative parity maps and verified against the original formula.

### Test-only components

- Exact local model enumeration is used for the small-instance trigger test. For width-at-most-three incident clauses, polynomial 2SAT-based decision is available instead.
- Exact final residual enumeration is test-only ground truth.
- Resolution search is limited to 800 derived clauses per triggered residual and a clause-width cap equal to the current input variable count.

Consequently, this is a **sound partial constructor**, not a universally polynomial complete solver.

---

## 4. Unique-model exact-3CNF

The six-variable formula has one model, but no model was supplied to the algorithm.

Observed execution:

- one over-7 trigger occurred;
- bounded resolution derived 143 clauses;
- 15 parity relations were certified from the full residual;
- one symbolic merge was performed;
- the post-merge block contained one clause;
- the final residual produced a model;
- the lifted model satisfied the original formula;
- result: **SAT**;
- resolution proof verification failures: zero.

This is a substantive improvement over two previous methods:

- safe **local-only** equivalence merging found no equivalences on this instance;
- the global-model-certified merge required the unique satisfying assignment to be supplied.

Full-residual resolution discovered enough globally forced relations to solve the instance without that witness oracle.

---

## 5. Odd parity triangle

The original exact-3CNF is UNSAT.

Observed execution:

- one over-7 trigger occurred;
- the local block was SAT;
- bounded resolution generated 800 derived clauses, reaching the configured search budget;
- the available certificates yielded contradictory transitive parity relations;
- result: **UNSAT**;
- proof verification failures: zero.

Reaching the derivation budget does not invalidate certificates already produced. The contradictory relations were present in the verified partial closure and were sufficient for the verdict.

No universal claim is made that an 800-clause budget will certify other UNSAT instances.

---

## 6. Random exact-3CNF results

The deterministic test used 200 exact-3CNFs with 4–7 variables. Exhaustive original ground truth found 195 SAT instances and five UNSAT instances.

| Measurement | Count |
|---|---:|
| SAT returned with verified lifted model | 121 |
| UNSAT returned | 5 |
| Explicit ABORTED outcomes | 74 |
| False SAT | 0 |
| False UNSAT | 0 |
| Bad lifted SAT candidates | 0 |
| Certified parity relations | 224 |
| Certified merge operations | 75 |
| Resolution derivations generated | 7,008 |
| Proof verification failures | 0 |
| Runs with at least one certified merge | 75 |
| Merged runs meeting the clause cap | 60 |
| Abort: no resolution-certified merge | 59 |
| Abort: certified merge did not meet clause cap | 15 |
| SAT originals aborted | 74 |
| UNSAT originals aborted | 0 |
| Boolean-bit guesses | 0 |

Thus 126 of 200 instances were decided: 121 SAT and five UNSAT. The other 74 were satisfiable instances on which the bounded non-model certificate route did not complete.

Among the 75 runs with certified merges, 60 met the seven-clause requirement and 15 explicitly failed it. Another 59 aborts found no certified merge at the current trigger.

These counts describe this fixed budget and implementation only. They are not an asymptotic hardness result or a probability estimate for all 3CNFs.

---

## 7. Soundness and incompleteness

### Why returned verdicts are sound

- Every resolution derivation is independently replayed.
- Every merge relation is entailed by the full current residual.
- Transitive parity relations preserve the corresponding model equivalences.
- Contradictory certified relations imply UNSAT.
- A final SAT candidate must lift to and verify against the original formula.

The tests observed zero false SAT, zero false UNSAT, zero bad lifted candidates, and zero proof verification failures.

### Why the method is incomplete

- General resolution refutations can require long proofs.
- The search stops after 800 derivations per triggered residual.
- Width restrictions omit wider intermediate clauses.
- A valid residual may have no entailed variable equivalence sufficient to reduce its block.
- Even certified merging may leave more than seven clauses.
- Final residual enumeration is not a general polynomial subroutine.

Therefore the implementation returns ABORTED rather than converting missing proofs into SAT or UNSAT claims.

---

## 8. Complexity interpretation

A hard polynomial bound on proof size, closure work, and the number of triggered residuals would make this a polynomial-time **partial** compiler: exact on return and explicit on abort.

The current experiment does not prove that universally polynomial proof budgets suffice. In particular, the seven-clause cap failed in 15 runs even after certified merging, and 59 runs lacked a certified merge altogether.

A complete P=NP argument would need a theorem guaranteeing, for every arbitrary residual, either:

1. a polynomial-size resolution/refutation certificate;
2. enough polynomial-size equivalence certificates to satisfy the clause cap; or
3. another polynomially verifiable exact residual reduction.

No such universal theorem follows from these experiments.

---

## 9. Reproduction

Run from the workspace root:

```bash
python -B resolution_certificate_20261228/resolution_certificate.py
```

The deterministic test checks:

- parity-union algebra, including transitive opposition and contradiction;
- the unique-model exact-3CNF without a supplied model;
- the odd parity exact-3CNF;
- 200 random exact-3CNFs against exhaustive ground truth;
- independent replay of every resolution derivation;
- certified equality and opposition relations;
- symbolic merging and cumulative model lifting;
- seven-clause caps and explicit abort reasons;
- zero Boolean-bit guesses.

Headline output:

```text
SAT returned: 121
UNSAT returned: 5
ABORTED: 74
false SAT: 0
false UNSAT: 0
proof verification failures: 0
certified relations: 224
certified merges: 75
merged runs meeting clause cap: 60
abort: no certified merge: 59
abort: clause cap after merge: 15
```

---

## 10. Bottom line

Bounded resolution supplies a genuine non-model certificate for symbolic merging and solves the previously troublesome unique-model instance without a witness oracle. It is the first tested consolidation mechanism here that combines global proof-based validity with success on that counterexample.

It remains incomplete: fixed proof budgets and the seven-clause cap leave most of the gap unresolved. The next mathematical target is a universal bound on certified relation discovery or a complementary exact residual rule for cases where resolution-certified merging cannot reach seven clauses.
