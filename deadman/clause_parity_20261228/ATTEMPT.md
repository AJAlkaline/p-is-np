# Clause parity, redundancy, and safe variable elimination

## Questions

1. Does the 12-variable obstruction contain parity among its clauses that can be consolidated?
2. Were the preceding elimination counts based on safe variable elimination?

## Safe elimination was included

Yes. The obstruction was constructed by applying **exact existential variable elimination** independently to every possible first variable. Each elimination:

- resolves every positive/negative pair of clauses on the target variable;
- removes tautologies;
- deduplicates clauses;
- applies subsumption;
- preserves satisfiability; and
- supports reverse model lifting.

The actual new-clause counts for variables 1 through 12 were:

```text
10, 10, 13, 11, 10, 13, 11, 11, 13, 10, 11, 12
```

Thus every safe exact first elimination exceeded seven. The later functional-definition experiment was an additional transformation class, not a replacement for this safe-elimination test.

## What “parity among clauses” can mean

For a CNF F = C₁ ∧ … ∧ C_m, every satisfying assignment makes every clause C_i true. Consequently, parity of the clause values themselves is trivial on models of F: every even-sized collection has parity zero and every odd-sized collection has parity one. That observation alone does not identify a removable clause.

Useful interpretations are instead:

1. **Encoded variable-parity constraints:** a clause group semantically enforces an affine relation among variables.
2. **Redundant clauses:** a clause follows from the other clauses, so it can be removed without changing models.
3. **Replaceable clause groups:** a different, smaller formula has the same models or preserves satisfiability with a lifting map.

The first two are checked directly here.

## Arbitrary-arity parity test

The formula has 22 satisfying assignments. For each model x, form the augmented GF(2) vector

```text
(x₁, …, x₁₂, 1).
```

Every affine relation among the variables, of any arity, has the form

```text
a₁x₁ ⊕ … ⊕ a₁₂x₁₂ ⊕ b = 0.
```

Such a relation is a vector orthogonal to every augmented model row. The 22 rows have GF(2) rank **13**, equal to the full augmented dimension `12 + 1`.

Therefore their affine solution space is trivial: **no nonconstant affine relation among the variables is entailed by the formula, of any arity**.

An exhaustive enumeration of all `2^13` possible augmented coefficient vectors independently found zero relations. A separate syntactic scan also found zero four-clause, three-variable parity gadgets.

This rules out hidden variable-parity constraints, including constraints not explicitly grouped as recognizable XOR gadgets. It does not rule out non-affine Boolean redundancy.

## Exact clause redundancy

For each clause C, the diagnostic tests whether

```text
F \ {C} entails C.
```

Equivalently, removing C must not add any new model. The implementation checks this exactly over all `2^12` assignments, removes at most one certified redundant clause at a time, and rechecks the reduced formula.

Results:

- exactly redundant clauses removed: **2**;
- remaining clauses: **30**;
- satisfying assignments before and after: the same **22** models.

After this exact consolidation, the safe first-elimination new-clause counts become:

```text
10, 10, 6, 8, 11, 10, 11, 12, 13, 8, 8, 12
```

Variable 3 can therefore be safely eliminated with only **6 new clauses**. This bypasses the original first-step obstruction.

The exact redundancy test itself enumerates exponentially many assignments, so this observation alone does not provide a polynomial construction.

A separate full diagnostic repeated exact redundancy removal before every elimination. It completed the six-new first elimination, but then found no qualifying candidate at the next step and **aborted after one elimination**. Across the initial reduction and the following step it removed four clauses. Thus exact non-affine redundancy bypasses the original first-step obstruction but does not complete this instance under seven-new.

## Polynomial RUP certificates

Reverse unit propagation (RUP) gives a polynomially checkable redundancy certificate. For a clause C = (l₁ ∨ … ∨ l_k), assume ¬l₁,…,¬l_k and run unit propagation on F \ {C}. A conflict proves that the other clauses entail C.

On this instance:

- RUP-certified clauses removed: **1**;
- remaining clauses: **31**;
- best safe first elimination after RUP: **8 new clauses**;
- iterated RUP plus bounded safe elimination: **ABORTED at step 0**.

RUP alone therefore does not recover the six-new elimination. The remaining question is whether the second exactly redundant clause has a short resolution certificate even though it lacks a RUP certificate.

## Bounded resolution redundancy test

For each candidate clause C, a resolution closure of F \ {C} can certify redundancy if C, or a stronger clause subsuming it, is derived. The initial exhaustive full-width scan over every clause and budgets 800/3,200 exceeded its 720-second runtime limit and produced no usable measurements.

A targeted check of the useful non-RUP clause `(-3, 4, 6)` then found:

- full-width budget 800: no witness, budget exhausted;
- full-width budget 3,200: no witness, budget exhausted;
- width-3 closure: witness found after 303 derivations, with no budget exhaustion;
- actual proof dependency subgraph: 43 derived clauses.

A combined preprocessor using RUP followed by width-3 resolution certified both useful removals, produced the 30-clause residual with the same 22 models, and exposed the six-new safe elimination. The subsequent iterated run aborted before a second elimination. See `certified_preprocessor_20261228/ATTEMPT.md` for the full certified-preprocessor result.

## Scope of the conclusion

The parity answer is negative for affine relations among variables of any arity. The consolidation answer is positive for non-affine redundancy: two certified removals expose a six-new safe elimination. A sound polynomial heuristic can reproduce this first-step improvement, but the complete iterated run still does not satisfy seven-new beyond the first elimination.

No universal polynomial-time claim follows: redundancy discovery remains incomplete, and the next residual presents another obstruction.
