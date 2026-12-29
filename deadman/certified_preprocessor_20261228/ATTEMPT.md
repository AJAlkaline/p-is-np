# Certified RUP + width-3 redundancy preprocessing

## Result

A model-free, certificate-producing preprocessor reproduces both useful redundancy removals on the 12-variable instance:

1. `(-3, 4, 6)` is certified by **width-3 resolution**.
2. `(3, 10, -11)` is then certified by **RUP**.

The resulting formula has 30 clauses and exactly the same 22 satisfying assignments. Its best safe exact first elimination emits **6 new clauses**, matching the exact semantic-reduction diagnostic.

After that elimination, however, no next candidate meets seven-new. The iterated bounded run therefore **aborts after one elimination**.

## RUP scope

RUP is checked over **all other clauses in the current residual**, not only newly emitted clauses.

For each candidate clause C = (l₁ ∨ … ∨ l_k), the checker:

1. removes C temporarily;
2. assumes ¬l₁,…,¬l_k;
3. runs unit propagation using every remaining residual clause;
4. certifies redundancy if a conflict results.

After any certified removal, preprocessing restarts over the full reduced residual. Thus later RUP checks include both retained original clauses and any current resolvents.

## Width-restricted resolution

If RUP fails, the preprocessor constructs a resolution closure of all other current clauses, restricting retained derived clauses to width at most three. It then checks whether the candidate clause, or a stronger clause subsuming it, appears.

For `(-3, 4, 6)`:

- RUP: no certificate;
- full-width closure at budget 800: no witness, budget exhausted;
- full-width closure at budget 3,200: no witness, budget exhausted;
- width-3 closure: **303 derivations**, no budget exhaustion;
- witness: the target clause itself;
- actual proof dependency subgraph: **43 derived clauses**.

Width restriction helped because the full-width search spent its budget on wider derivations before reaching this proof. This is a search-order/coverage improvement, not evidence that unrestricted resolution cannot prove the clause.

## Soundness

### RUP

A conflict from `(F \ {C}) ∧ ¬C` proves that `F \ {C}` entails C. Removing C therefore preserves every model.

### Resolution

Every derived clause in the width-3 closure is checked as a valid resolvent of earlier clauses. A derivation of C from `F \ {C}` proves entailment; a stronger derived clause subsuming C also entails C. Removal again preserves every model.

The preprocessor does not use the 22-model enumeration to choose or validate candidates. Exhaustive model comparison is performed afterward only as an independent experimental check.

## Polynomial status

RUP is polynomial in the current formula size. For any fixed maximum clause width k, the number of possible retained clauses is polynomial in the number of variables; naive closure construction is therefore polynomial for fixed k, although potentially high-degree. The explicit derivation budget also bounds work when a closure fails to saturate.

The combined method is consequently a **sound polynomial preprocessing heuristic**. It remains incomplete: a valid redundancy without a RUP or retained width-3 proof can be missed.

## Measured sequence

| Stage | Clauses | Certified removals | Best next safe elimination |
|---|---:|---|---:|
| Original | 32 | — | 10 new |
| RUP only | 31 | 1 RUP | 8 new |
| RUP + width-3 resolution | 30 | 1 width-3 proof + 1 RUP | 6 new |
| After one safe elimination | — | No qualifying next elimination | ABORT |

The exact exponential redundancy heuristic also aborted after one elimination when applied repeatedly. Thus the polynomial preprocessor matches the useful exact preprocessing on this instance, but neither completes the full seven-new schedule.

## Conclusion

The reliable-heuristic request is answered positively for the first obstruction:

> A sound, model-free, polynomial RUP + width-3 resolution heuristic finds both useful redundant clauses and exposes a six-new safe elimination.

It does not solve the instance completely under seven-new and does not establish a universal polynomial-time 3SAT solver. The next obstruction must be handled by a new certified transformation or shown impossible for the current rule set.

## Reproduction

```bash
python -B certified_preprocessor_20261228/certified_preprocessor.py
python -B targeted_redundancy_20261228/width_limited.py
```
