# Certified post-elimination cleanup: full 12-variable run

## Outcome

The previously blocking 12-variable SAT instance now completes under the stipulated residual bounds.

- Variables eliminated: **12/12**.
- Final result: **SAT**, with a model verified against the original formula.
- Maximum retained new clauses in any step: **5**.
- Maximum total residual clauses: **32**, below `7N = 84`.
- Maximum residual clause width: **5**.
- Boolean guesses: **0**.
- Semantic model enumeration used by the solver: **none**.

RUP, width-3 resolution, exact existential elimination, and reverse model lifting supply the soundness certificates. This is a successful polynomial certified run on this instance, not a universal completeness proof.

## What changed

Earlier processing applied redundancy checks only before elimination. After the first elimination, every raw second elimination emitted at least eight clauses.

The new experiment also applies certified cleanup **after each candidate elimination**. This matters because many resolvents are redundant once the other resolvents are present.

For a candidate transformation:

1. Start with the current certified residual F.
2. Existentially eliminate one variable by exact resolution.
3. Run RUP over all clauses in the candidate residual.
4. If necessary, use width-3 resolution to certify additional redundancy.
5. Count only clauses retained in the final cleaned residual:

```text
new = |cleaned_residual \ F|.
```

Proof intermediates are certificates, not residual clauses, so they count toward proof-construction work but not toward residual new-clause count.

## Second-step rescue

After initial preprocessing and the first elimination, the second residual had 30 clauses and 20 models. Two further RUP removals reduced it to 28 clauses without changing those models.

Before post-elimination cleanup, the raw second-step counts ranged from 8 to 15. After exact cleanup, eight targets qualified. Certified RUP/width-3 cleanup reproduced seven of those qualifying targets:

```text
1, 4, 6, 8, 9, 10, 11
```

The best certified post-cleanup results emitted five new clauses. Thus the second-step obstruction was an artifact of counting raw resolvents before their redundant members were removed.

## Complete measured sequence

| Step | Eliminated variable | Raw new clauses | Retained new after cleanup | Total after | Width after | Post-cleanup removals |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 3 | 6 | 4 | 28 | 4 | 2 |
| 2 | 11 | 11 | 5 | 25 | 5 | 6 |
| 3 | 1 | 12 | 5 | 21 | 5 | 7 |
| 4 | 9 | 9 | 3 | 17 | 5 | 6 |
| 5 | 8 | 2 | 2 | 15 | 5 | 0 |
| 6 | 4 | 5 | 4 | 12 | 5 | 1 |
| 7 | 2 | 3 | 3 | 7 | 4 | 0 |
| 8 | 5 | 1 | 1 | 4 | 4 | 0 |
| 9 | 12 | 0 | 0 | 2 | 3 | 0 |
| 10 | 6 | 0 | 0 | 0 | 0 | 0 |
| 11 | 7 | 0 | 0 | 0 | 0 | 0 |
| 12 | 10 | 0 | 0 | 0 | 0 | 0 |

The empty final residual is satisfiable. Reversing all elimination steps produced a full assignment satisfying every original clause.

## Soundness argument

### Preprocessing and post-cleanup

For RUP, a conflict from `(F \ {C}) ∧ ¬C` proves that the other clauses entail C. Removing C preserves every model.

For width-3 resolution, every derivation is checked as a valid resolvent. Deriving C, or a stronger clause subsuming C, from the other clauses proves redundancy. Removal again preserves every model.

### Elimination

Each exact variable elimination is equisatisfiable with its input residual. Any model of the eliminated residual extends to at least one value of the eliminated variable.

### Composition

Every cleanup preserves its current model set, and every elimination preserves satisfiability with a lifting map. By induction, the final empty residual implies that the original formula is satisfiable. Reverse elimination produces the witnessed original assignment.

No unforced parity merge, clause-value guess, or model-guided consolidation is used.

## Polynomial interpretation

RUP is polynomial in current formula size. Fixed-width resolution retains at most polynomially many clauses for fixed width, and the implementation also imposes explicit derivation budgets. Trying each remaining variable and performing these checks adds only polynomial factors.

Therefore:

> If a run accepts every step and eliminates all variables, its returned SAT/UNSAT verdict and lifted model are sound, and the accepted computation is polynomial in the tested fixed-width implementation.

This run demonstrates that the previously found pure-elimination counterexample does not defeat the broader certified-preprocessing method.

## What remains unproved

- No argument shows that every 3CNF admits a sequence of candidates whose **post-cleanup** retained growth is at most seven.
- RUP and width-3 resolution are incomplete redundancy checks. Another instance can require a wider proof or a non-resolution transformation.
- The candidate search is greedy. Failure of this schedule would not prove that no other schedule exists.
- The 12-variable success does not give an asymptotic bound on the number or size of proof attempts.
- Fixed width three can make each individual check polynomial, but a universal proof must also bound the total number of checks before successful elimination or abort.
- A single SAT instance provides no large UNSAT scalability evidence.

The proper status is therefore **sound polynomial certified solution of this formerly obstructing instance, with universal completeness still open**.

## Reproduction

```bash
python -B post_cleanup_solver_20261228/post_cleanup_solver.py
python -B post_elimination_20261228/post_cleanup.py
python -B second_step_20261228/second_step.py
```
