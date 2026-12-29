# Resolution-budget scaling and nonlocal certified relations

## Question

Can increasing the bounded-resolution budget, or allowing certified relations between a boundary block and variables elsewhere in the active residual, recover the 74 instances on which the local-only certificate method aborted?

## Scope and status

This experiment tests one sound but incomplete residual-compilation method. It does **not** establish P=NP, a universal polynomial-time 3SAT solver, or an asymptotic bound on residual compilation.

The implementation preserves soundness by aborting when it cannot certify a required merge. It never uses an unforced parity merge or guesses a Boolean value.

## Method

The deterministic corpus is the same 200 exact-3CNFs used by the baseline:

- 4–7 variables per instance;
- 8–16 clauses per instance;
- random seed `20261228`;
- exhaustive ground truth: 195 SAT and 5 UNSAT instances.

For each input variable, the implementation:

1. Finds the clauses incident to its current boundary representative.
2. Skips the block if it contains at most seven clauses.
3. Otherwise decides the local block exactly. Local UNSAT correctly implies global UNSAT.
4. Builds a resolution closure of the **entire active residual**, with derived clauses bounded by the configured budget and clause width bounded by the original variable count.
5. Verifies every recorded resolution step.
6. Searches for entailed equality or opposite-value relations, witnessed by two binary clauses (or stronger clauses subsuming them).
7. In the nonlocal variant, considers pairs joining every block variable to every active-residual variable, rather than pairs inside the block only.
8. Applies only these certified parity relations, rewrites the residual, and aborts if the boundary block still exceeds seven clauses.
9. Exactly decides the final residual and lifts any model through the cumulative variable mapping, then checks it against the original CNF.

An abort therefore means “this implementation could not certify the next required step,” not “the formula is UNSAT.”

## Results

The baseline was reproduced exactly: **121 SAT, 5 UNSAT, and 74 aborted**. All 74 aborted instances are satisfiable according to exhaustive ground truth.

“Recovered” below is cumulative recovery relative to those original 74 baseline aborts, not recovery relative to the preceding row.

| Configuration | SAT | UNSAT | Aborted | Baseline aborts recovered | Merges | Certified relations | Nonlocal relations | Resolution derivations | Budget-exhausted closures |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline, local-only, budget 800 | 121 | 5 | 74 | — | 75 | 224 | 0 | 7,008 | 0 |
| Nonlocal, budget 200 | 121 | 5 | 74 | 0 | 75 | 224 | 0 | 7,008 | 0 |
| Nonlocal, budget 800 | 121 | 5 | 74 | 0 | 75 | 224 | 0 | 7,008 | 0 |
| Nonlocal, budget 3,200 | 121 | 5 | 74 | 0 | 75 | 224 | 0 | 7,008 | 0 |

The reason breakdown is identical at budgets 200, 800, and 3,200:

- **59 aborts:** no certified relation was found;
- **15 aborts:** certified merges occurred but did not reduce the boundary block to seven clauses.

The deep pass used budget **12,800 only on the 74 instances still aborted after budget 3,200**:

- additional SAT results: 0;
- additional UNSAT results: 0;
- additional recoveries: 0;
- still aborted: 74;
- derivations across those 74 deep runs: 4,586.

All recorded resolution proofs, returned verdicts, and lifted models passed the implementation’s checks. There were no false SAT results, false UNSAT results, bad lifted models, or proof-verification failures in this run.

## Interpretation

### What is measured

- Increasing the derivation budget from 200 through 3,200 changed nothing. No closure exhausted its budget in those runs, and all produced the same 7,008 derivations. For this implementation and corpus, the limiting factor at those budgets is not the numerical derivation allowance.
- Extending the pair search beyond the local block found **zero nonlocal certified relations** at every budget. All 224 certified relations were local under the run’s classification.
- The budget-12,800 targeted pass also recovered no instance.
- The method remains sound on the tested outputs because it proves each merge or abstains. Its 74 aborts are unresolved SAT cases, not negative verdicts.

### What is not established

- These results do not show that no model-preserving merge exists. They show only that this resolution-closure and binary-relation certificate search did not find one.
- They do not show that every larger resolution proof system, nonlocal relation type, elimination order, or residual representation would fail.
- Finite measurements on formulas with at most seven variables provide no asymptotic upper or lower bound.
- Increasing a fixed experimental budget does not prove a polynomial bound on proof size or construction time.

## Remaining barriers to a P=NP claim

1. **Certificate completeness:** 59 runs found no certified relation even though the original instance was satisfiable. A complete method needs a polynomially constructible certificate or another guaranteed model-preserving reduction whenever compression is required.
2. **Clause-cap completeness:** in 15 runs, certified relations were available but insufficient to meet the seven-clause cap. Sound merges alone do not guarantee the stipulated cap.
3. **Resolution cost:** the closure enumerates pairs of available clauses. Without a proved polynomial bound on closure size, this can require exponential time and space.
4. **Local exact-test cost:** the exact local-block decision enumerates local assignments. No general polynomial bound on neighborhood size follows from having more than seven incident clauses.
5. **Final decision cost:** the final residual is decided by exhaustive model enumeration over its representatives. Preserving at least one model does not by itself make finding that model polynomial.
6. **Residual-size bound:** seven clauses incident to one boundary variable is not a bound on total residual width, total residual size, or the number of symbolic components.

Thus the experiment improves coverage by **zero cases**. The current certificate route is sound but incomplete, and the central open problem remains a universally applicable, polynomial-time residual construction with a polynomially verifiable final decision.

## Reproduction

From the workspace root:

```bash
python -B resolution_scaling_20261228/resolution_scaling.py
```

Implementation: `resolution_scaling_20261228/resolution_scaling.py`.
