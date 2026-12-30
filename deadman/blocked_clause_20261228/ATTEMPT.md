# Reliable redundancy heuristics and blocked-clause elimination

## Reliability requirement

A redundancy heuristic can be reliable in two different senses:

- **Sound but incomplete:** it removes a clause only when it has a certificate. Every removal is safe, but some redundant clauses are missed.
- **Sound and complete:** it detects every redundant clause without making an unsafe removal.

The first is practical. The second requires solving clause entailment in general:

```text
C is redundant in F  ⇔  F \ {C} entails C
                       ⇔  (F \ {C}) ∧ ¬C is UNSAT.
```

Because ¬C is only a conjunction of unit assumptions, the target query is relatively simple, but the remaining UNSAT problem is still generally coNP-hard. A universal polynomial procedure that is both sound and complete would therefore have major complexity consequences and cannot simply be assumed.

## Practical certificate-producing design

A reliable solver can use cheap heuristics to rank candidates while requiring a certificate before removal:

1. Score clauses by expected elimination benefit, such as reduction in positive/negative resolution products.
2. Try duplicate deletion and subsumption.
3. Try RUP, using unit propagation under the negated clause.
4. Try bounded resolution or another proof-producing entailment check.
5. Remove the clause only when a proof succeeds.
6. Otherwise retain it, try another candidate, or abort if the residual bound cannot be met.

Heuristic candidate ordering affects coverage and runtime, but never soundness. A fixed proof budget makes each attempt polynomial in that budget; it does not guarantee that every valid redundancy will be certified.

An uncertified removal may still be used in an exploratory SAT search if final models are checked against the original formula. However, final UNSAT after such a removal is inconclusive, and recovering completeness requires restoration/backtracking, reintroducing potentially exponential search.

## Blocked-clause elimination

A clause C is blocked on literal l when every resolvent between C and a clause containing ¬l is tautological. Blocked-clause elimination is polynomial and preserves satisfiability, although it need not preserve every model.

Model reconstruction works in reverse removal order. If a restored clause is already satisfied, nothing changes. Otherwise flip its blocked literal. The blockedness condition ensures that this flip does not falsify the other restored clauses.

Unlike RUP redundancy, blocked-clause removal does not require the other clauses to entail C. It is therefore a useful additional SAT-preserving rule in principle.

## Result on the 12-variable instance

- Blocked clauses found: **0**.
- Clauses remaining: **32**.
- Best safe first elimination afterward: still **10 new clauses**.
- Iterated bounded elimination afterward: **ABORTED at step 0**.

The implementation also checked blocked-clause model reconstruction exhaustively on the reduced formula; with no removals, the model sets were identical.

Thus blocked-clause elimination does not help this counterexample.

## Current reliable-check coverage

| Method | Polynomial certificate check | Clauses removed here | Best first elimination afterward |
|---|---|---:|---:|
| RUP | Yes | 1 | 8 new |
| Blocked-clause elimination | Yes | 0 | 10 new |
| Exact semantic redundancy | No; exponential here | 2 | 6 new |
| Bounded full-width resolution | Yes in proof size | Targeted search found no witness by 3,200; budget exhausted | Not determined |
| RUP + width-3 resolution | Polynomial for fixed width | 2 | 6 new |

The combined RUP + width-3 preprocessor certifies both useful clauses without model enumeration and reproduces the six-new step. Its full iterated run nevertheless aborts before the second elimination. Width restriction succeeded where the full-width budgeted search had spent its allowance on wider derivations.

The heuristic is therefore sound and polynomial on accepted checks, but incomplete. The first obstruction is bypassed; universal completeness remains unproved.
