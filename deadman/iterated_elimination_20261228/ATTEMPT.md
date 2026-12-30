# Soundness and polynomial-bound attempt for iterated exact elimination

## Claim under examination

Process a 3CNF by exact existential variable elimination. At every accepted step:

- at most **7 new clauses** are emitted;
- the residual contains at most **7N clauses total**, where N is the original variable count.

Determine whether these conditions yield a sound polynomial-time solver, and whether every 3SAT instance admits an elimination schedule satisfying them.

## Exact elimination lemma

Let F be a CNF and x a variable. Write

```text
F = R ∧ P ∧ N,
```

where R contains no occurrence of x, P contains the clauses with literal x, and N contains the clauses with literal ¬x. For

```text
P = {x ∨ A_i | 1 ≤ i ≤ p},
N = {¬x ∨ B_j | 1 ≤ j ≤ q},
```

form all resolvents

```text
Q = {A_i ∨ B_j | 1 ≤ i ≤ p, 1 ≤ j ≤ q},
```

discarding tautologies, duplicate clauses, and subsumed clauses. Then

```text
∃x F  ≡  R ∧ Q.
```

### Forward direction

Any assignment satisfying F satisfies R. Resolution is sound, so it also satisfies every member of Q: if both A_i and B_j were false, then x would have to be both true and false to satisfy the two parent clauses.

### Reverse direction and model lifting

Suppose an assignment satisfies R ∧ Q. Hold every variable other than x fixed.

- If every A_i is true, setting x = false satisfies P, while N is already satisfied by ¬x.
- If every B_j is true, setting x = true satisfies N, while P is already satisfied by x.
- If neither holds, some A_i and some B_j are both false. Their resolvent A_i ∨ B_j is then false, contradicting satisfaction of Q. A discarded tautological resolvent cannot be false.

Therefore at least one value of x extends the assignment. Trying x = false and then x = true reconstructs a witness.

Tautology deletion, duplicate deletion, and subsumption preserve equivalence. Repeating the lemma over an elimination order therefore preserves satisfiability, and reversing the order reconstructs an original model.

## Clause-count identities

Let C_{s-1} and C_s be the residual clause sets before and after step s. Define

```text
A_s = C_s \ C_{s-1}       (new clauses),
D_s = C_{s-1} \ C_s       (deleted clauses).
```

Then, exactly,

```text
|C_s| = |C_{s-1}| + |A_s| - |D_s|.
```

Before duplicate and subsumption reduction, eliminating x produces at most pq resolvents. Consequently,

```text
|A_s| ≤ pq.
```

A cheap sufficient condition for seven new clauses is therefore pq ≤ 7. It is not necessary: tautologies, duplicates, existing clauses, and subsumption can reduce the retained number when pq > 7.

## What seven-new alone proves

If there are at most N elimination steps and every step has |A_s| ≤ 7, summing the recurrence gives

```text
|C_s| ≤ |C_0| + 7s ≤ |C_0| + 7N.
```

If |C_0| ≤ 7N, this yields |C_s| ≤ 14N. That is a linear, hence polynomial-size, residual bound.

It does **not** prove the sharper |C_s| ≤ 7N. Deletions or an initial-clause allocation must also be included in the accounting. The exact 7N invariant can instead be checked explicitly after every step; if it fails, a sound implementation must abort rather than claim UNSAT.

Thus the two accepted-step conditions have different roles:

- seven-new controls incremental growth;
- the explicit 7N check enforces the stipulated total on accepted runs.

## Conditional polynomial theorem

Suppose that, for a given input F:

1. an elimination order eliminates all N variables;
2. every step retains at most seven new clauses;
3. every residual, including the initial one under the stipulated accounting, contains at most 7N clauses;
4. the order and steps are constructed by a polynomial-time procedure.

Then the accepted computation decides SAT for F in polynomial time and returns a correct model when F is satisfiable.

### Proof

By the exact elimination lemma, every residual is equisatisfiable with F. Each residual has at most 7N clauses. No clause can contain more than N distinct variables after duplicate-literal deletion, so its representation contains O(N) literals and the whole residual contains O(N²) literals.

At a step with residual size m ≤ 7N, there are at most m² = O(N²) candidate resolution pairs. Canonicalization and subsumption use polynomially many comparisons on clauses of size O(N). Across N eliminations this is polynomial. A naive implementation that tries every remaining variable at every step adds only another polynomial factor.

After all variables are eliminated, the residual is either:

- the empty CNF, which is satisfiable; or
- a CNF containing the empty clause, which is unsatisfiable.

For SAT, reverse the elimination history. At each step all other variables have already been assigned, so the two-value extension check finds a value for the eliminated variable by the lifting lemma. Verification of the resulting assignment is linear in the input size. ∎

This proves soundness and polynomial cost **for accepted schedules**. It does not prove that a qualifying schedule always exists.

## If elimination stops early

Bounding only the residual to 7N clauses does not make its SAT decision polynomial. An O(N)-clause CNF can still encode an NP-hard problem. A polynomial theorem therefore needs at least one of:

- elimination of all variables under the bounds;
- a separately proved polynomial decision procedure for the remaining residual structure; or
- a polynomially constructible witness/refutation for that residual.

The first option is used in the conditional theorem above.

## Explicit one-step growth example

Consider 17 variables and eight exact-3 clauses:

```text
(x ∨ a_i ∨ b_i)       for i = 1,2,3,4,
(¬x ∨ c_j ∨ d_j)      for j = 1,2,3,4,
```

with all auxiliary variables distinct.

The formula is satisfiable: set x and every c_j true, and assign the other variables arbitrarily. Eliminating x creates sixteen distinct non-tautological resolvents

```text
(a_i ∨ b_i ∨ c_j ∨ d_j),  1 ≤ i,j ≤ 4.
```

Thus this exact elimination emits **16 new clauses**, exceeding seven, although the original formula and its local x-block are SAT. This example disproves a universal per-variable pq-independent bound of seven. It does not by itself disprove the existence of a different schedule, because singly occurring auxiliary variables can be eliminated first.

## Iterated experiment

The accompanying implementation tests the actual accepted-step conditions rather than only the sufficient pq test. At every step it:

1. computes exact elimination for every remaining variable;
2. counts new clauses as `|C_s \ C_{s-1}|` after tautology removal, deduplication, and subsumption;
3. retains only candidates with at most seven new clauses and at most 7N total clauses;
4. chooses the candidate with the fewest new clauses, then smallest total, width, and variable number;
5. aborts if no candidate qualifies;
6. after complete elimination, either proves UNSAT from the empty clause or reconstructs and verifies an original model.

The implementation also retains variables that no longer occur, scheduling their trivial elimination when necessary. This ensures that reverse lifting has assignments for every variable eliminated later.

## A finite counterexample to universal seven-new scheduling

The deterministic search found a 12-variable, 32-clause exact-3CNF at seed `20261233` with all of the following properties:

- the all-True assignment satisfies the entire formula;
- every variable occurs four times positively and four times negatively;
- every variable therefore has exactly eight incident clauses, so every variable is in the over-7 regime;
- every variable's local block is satisfiable;
- every possible first exact elimination considers sixteen raw resolution pairs;
- after all simplifications, the actual number of new clauses for the twelve possible first eliminations is between **10 and 13**, never at most seven;
- the resulting totals are 34–37 clauses, below `7N = 84`, so the first-step obstruction is specifically the seven-new condition.

Every exact one-variable elimination schedule must choose one of these twelve variables first. Therefore **no all-variable exact-elimination schedule satisfying seven-new exists for this SAT instance**.

The full formula and every first-step count are stored in `results.json`. The script checks the planted model, occurrence counts, local-block SAT results, and every elimination count. This is stronger than a greedy failure: it exhausts every possible first exact elimination.

This counterexample refutes universal seven-new scheduling **for exact one-variable elimination**. It does not rule out a different symbolic transformation, merge rule, residual representation, or proof system.

## Small deterministic corpus

On the same 200 exact-3CNFs used in the earlier experiments, the iterated greedy rule returned:

- 195 verified SAT results;
- 5 correct UNSAT results;
- 0 aborts.

Across accepted steps, the maximum new-clause count was 4, maximum residual total was 16, and maximum clause width was 4. All SAT models lifted and verified against their original formulas.

This shows that the conditional mechanism can work throughout the small corpus. It does not override the explicit counterexample or establish scalability.

## Larger planted-SAT measurements

Twenty planted satisfiable exact-3CNFs were tested at each size, with 3N clauses per instance. The all-True assignment was withheld from the solver and used only to certify that every test instance was SAT.

| Variables N | Clauses | Verified SAT | Aborted | Accepted-step max new | Max total | Max width |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 30 | 20 | 0 | 7 | 30 | 6 |
| 20 | 60 | 3 | 17 | 7 | 60 | 7 |
| 30 | 90 | 0 | 20 | 7 | 92 | 6 |
| 40 | 120 | 0 | 20 | 7 | 120 | 7 |

Every abort occurred on a known SAT instance because no candidate met the accepted-step bounds. No abort was interpreted as UNSAT. The planted family is biased and these rates are not a general lower bound; they measure only this greedy construction.

## Final proof status

### Proved

- Exact existential elimination, including tautology removal and subsumption, is sound and supports reverse model lifting.
- If every step meets the bounds and all variables are eliminated, the accepted computation is polynomial and correctly decides the instance.
- Seven-new over at most N steps implies a linear `|C_0| + 7N` clause bound.
- An explicit runtime 7N check enforces 7N on every accepted run.
- Universal seven-new scheduling for exact one-variable elimination is false, as shown by the 12-variable counterexample.

### Not proved

- No universal polynomial-time 3SAT solver follows.
- Seven-new alone does not imply the exact 7N bound; it gives 14N when |C_0| ≤ 7N and deletions are not credited.
- A residual containing at most 7N clauses is not by itself polynomial-time decidable.
- The experiments do not show whether a broader set of sound transformations could handle the counterexample while maintaining polynomial size.

The correct conclusion is therefore:

> The bounded exact-elimination procedure is sound on every returned verdict and polynomial on accepted runs, but it is incomplete. The seven-new requirement cannot be guaranteed universally by exact variable elimination alone.

Any further attempt must introduce a different sound rule for the obstruction instances and prove that the combined rules always make progress without merely moving exponential work into certificate discovery, local solving, schedule search, or final residual decision.

## Reproduction

From the workspace root:

```bash
python -B iterated_elimination_20261228/elimination_bounds.py
```

Generated files:

- `iterated_elimination_20261228/elimination_bounds.py`
- `iterated_elimination_20261228/results.json`
- `iterated_elimination_20261228/ATTEMPT.md`
