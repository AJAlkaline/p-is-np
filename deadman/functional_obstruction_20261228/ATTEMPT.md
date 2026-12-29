# Functional definitions on the seven-new obstruction

## Question

Can forced literals or exact functional definitions bypass the 12-variable counterexample in which every first exact variable elimination emits at least ten new clauses, while satisfying:

- at most seven new clauses; and
- at most `7N = 84` total clauses?

The planted all-True model was **not** used to discover certified definitions. It was used only as ground truth for the independent semantic analysis.

## Functional-definition certificate

For a target variable z and source variables s₁,…,s_k, a functional definition

```text
z = f(s₁,…,s_k)
```

is represented by one clause for each source assignment. If a source assignment forces z to value b, its defining clause is

```text
¬(s₁=b₁ ∧ … ∧ s_k=b_k) ∨ (z=b).
```

Equivalently, the clause contains the literals falsifying the source assignment plus the required target literal.

If all `2^k` source cases have such a clause, or a stronger clause subsuming it, in the verified resolution closure, the formula entails the complete definition. When both target polarities are witnessed for one source case, that source case is impossible and either truth-table completion is sound.

The implementation discovers these witnesses directly from the resolution closure. This candidate-discovery procedure is model-free.

## Substitution soundness

For each original clause containing z, the implementation evaluates the clause after replacing z by its source table. It constructs an exactly equivalent CNF by adding a blocking clause for every falsifying assignment of the remaining variables, then applies deduplication and subsumption.

For the best substitution found, exhaustive checks established both directions:

- every original model projects to a transformed-residual model;
- every transformed-residual model extends using z = f(sources) to an original model.

Thus the tested transformations are sound and support exact reverse model lifting.

## Semantic classification

The obstruction has exactly **22 satisfying assignments**.

Exhaustive semantic analysis found:

- forced variables: **0**;
- two-input functional dependencies: **0**;
- three-input functional dependencies: **14**.

Therefore:

- no unit assignment or two-input definition of any kind can bypass this obstruction;
- three-input definitions exist, but their substitutions must still be measured;
- resolution-budget failure for two-input definitions is not a proof gap—the definitions do not exist.

## Model-free resolution extraction

| Derived-clause budget | Closure exhausted | Certified units | Certified two-input definitions | Certified three-input definitions |
|---:|---|---:|---:|---:|
| 800 | Yes | 0 | 0 | 0 |
| 3,200 | Yes | 0 | 0 | 4 |

Both closures stopped at their derivation budgets. Consequently, these runs do not certify the absence of proofs for the other ten semantic three-input definitions. That remaining proof gap is irrelevant to the seven-new conclusion because all fourteen semantic substitutions were also measured directly.

## Clause-bound results

### Two-input definitions

No semantic two-input definition exists, so none can provide a qualifying certified substitution.

### Three-input definitions

- Semantic definitions measured: **14/14**.
- Definitions meeting seven-new and 7N-total: **0/14**.
- Best new-clause count: **10**.
- Resulting total in that best case: **34**, within the 84-clause total bound.
- Resulting maximum clause width: **5**.

The best semantic definition was:

```text
target: x5
sources: x2, x4, x10
table for source assignments 000 through 111:
0, 1, 1, 1, 0, 0, 0, 1
```

The budget-3,200 resolution closure independently certified this same best definition without using a model for discovery. Its substitution was exhaustively verified and emitted ten new clauses.

## Conclusion

Functional definitions do **not** bypass this obstruction under the tested class:

> No forced literal, two-input functional definition, or three-input functional definition produces a residual satisfying seven-new on this instance.

The three-input result is not limited to the certificates found at budgets 800 and 3,200: exhaustive semantic measurement of all fourteen definitions shows that even a complete resolution oracle would not yield a qualifying substitution in this class.

This refutes immediate progress through fixed two- and three-input definitions for this counterexample. It does not rule out:

- definitions with four or more inputs;
- guarded or conditional definitions using additional residual structure;
- non-functional sound transformations;
- selecting one model-preserving restriction without an entailment certificate; or
- a combined sequence whose first step changes the clause structure differently.

Higher-arity tables require `2^k` cases and can cause larger CNF substitutions, so their discovery and construction cost must be included explicitly in any polynomial claim.

No universal polynomial-time 3SAT solver or P=NP proof follows from these results.

## Reproduction

From the workspace root:

```bash
python -B functional_obstruction_20261228/functional_definitions.py
```

Generated files:

- `functional_obstruction_20261228/functional_definitions.py`
- `functional_obstruction_20261228/results.json`
- `functional_obstruction_20261228/ATTEMPT.md`
