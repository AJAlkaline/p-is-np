# Deferred prefix assignment without backtracking

## An exact-or-inconclusive polynomial test of the speculation

**Status: this is not a proof of P=NP.** The experiment implements the strongest tested version of deferred prefix assignment: unit propagation, pure-literal assignment, exact centered-block 2SAT forcing, and scanning every later variable before making a guess. Syntactic residuals remain small and every run has polynomially bounded work, but wrong guesses make the procedure incomplete. A unique-model exact-3CNF provides an explicit counterexample to the claim that local deferral always determines a bit before backtracking is needed.

All files in this directory are new. No prior project file was edited.

---

## 1. The hypothesis tested

The proposed hope is:

> If the current input bit is underdetermined, proceed to later assignments; those assignments will eventually determine the earlier bit, so no backtracking is needed.

There are three materially different operations:

1. **Defer:** leave a bit unassigned and inspect later variables for forced values.
2. **Guess:** permanently choose a value for an underdetermined bit.
3. **Revise:** change an earlier guess after a contradiction. This is backtracking.

Deferral can help, but if no variable is determined, some value must eventually be guessed. If a wrong guess is never revised, a satisfiable instance can be missed. Carrying both possible values instead is no longer one-prefix search; it creates a frontier of residuals that can grow exponentially.

---

## 2. Implemented algorithm

`prefix_deferral.py` implements `DeferredPrefixSearch`.

At each state it maintains one partial assignment and its syntactically simplified residual CNF. It then applies the first available operation:

1. Return the current verdict if there is an empty clause.
2. Return a verified model if every clause has been satisfied.
3. Assign a unit literal.
4. Assign a pure literal to its satisfying polarity.
5. Scan every still-unassigned variable for exact centered-block forcing:
   - both sides locally UNSAT: current residual is UNSAT;
   - only one side locally SAT: assign the forced value;
   - both sides locally SAT: defer this variable and inspect the next one.
6. If no variable is forced, guess the first or last remaining input bit, according to the selected strategy, and continue without backtracking.

Two local modes are implemented:

- `over7`: apply the centered-block test only when more than seven clauses are incident;
- `all`: apply it to every remaining variable, giving the deferral hypothesis a strictly stronger propagation mechanism.

### Honest return contract

- `SAT`: an actual model was constructed and verified.
- `UNSAT`: contradiction was reached without any guesses.
- `INCONCLUSIVE`: contradiction followed at least one guess, or search otherwise cannot decide.
- `ABORTED`: the explicit local-check budget was exhausted.

A contradiction after a guess is **not** a global UNSAT certificate.

---

## 3. Why this run is polynomial but not universal

Substitution only deletes satisfied clauses and falsified literals. Therefore the syntactic residual never exceeds the original CNF size.

There are at most \(n\) variable assignments. Before each guess, the implementation scans at most \(n\) candidates. With the explicit check budget, the total number of local checks is polynomially bounded, and each centered width-at-most-three check reduces to two 2SAT calls.

Consequently, a no-backtracking run is polynomial-time. Its deficiency is **completeness**, not per-run cost.

This exposes the exact trade-off:

| Requirement | Consequence |
|---|---|
| Small syntactic residual and one permanent path | Polynomial partial run, but guesses may be wrong |
| Revise wrong guesses | Backtracking; exponentially many prefixes may be visited |
| Carry all still-possible prefixes | Frontier/residual representation may grow exponentially |
| Always choose a globally viable bit | Requires the missing live-child selector or equivalent mechanism |

The experiment does not construct canonical ROBDDs or perform full auxiliary-variable elimination. Its successful runs therefore do not contradict the earlier fixed-order residual-compilation lower bounds.

---

## 4. Structured-family results

### \(G_k\): grouped independent clauses

For

\[
G_k=\bigwedge_{i=1}^k(x_i\lor y_i\lor z_i),
\]

the solver returned verified SAT models for \(k=1,4,8,12\) under both local modes, with zero guesses. Pure literals immediately provide safe assignments.

This is a successful one-path search result, not a polynomial ROBDD construction under the bad order. The earlier \(2^k\) distinct residual functions remain a lower bound for that explicit compilation task.

### \(F_n\): positive clique formulas

For

\[
F_n=\bigwedge_{i<j<k}(x_i\lor x_j\lor x_k),
\]

verified models were returned for \(n=4,6,8,10\), with zero guesses. Pure-literal assignments select the all-true model.

Again, no transient bucket conjunction was performed. This demonstrates that syntactic prefix search can avoid that particular cost by not compiling the complete residual relation.

### Odd parity triangle

The exact-3CNF parity counterexample from the local-block analysis is globally UNSAT. The no-backtracking algorithm returned `INCONCLUSIVE` after one guess and 11 local checks, correctly refusing to convert a guessed-branch contradiction into global UNSAT.

---

## 5. Exact random-instance tests

The deterministic test generated 300 exact-3CNFs with 3–7 variables and compared every returned verdict against exhaustive ground truth. The stronger `all` local-propagation mode was used.

Observed results:

| Ground truth and outcome | Count |
|---|---:|
| SAT instances solved with a verified model | 225 |
| SAT instances missed after wrong guesses | 13 |
| UNSAT instances certified without guesses | 60 |
| UNSAT instances left inconclusive after guesses | 2 |
| Budget aborts | 0 |

Thus 238 instances were satisfiable: 225 were solved and 13 demonstrated incompleteness. Sixty-two were unsatisfiable: 60 were certified and two remained inconclusive.

No false SAT or false UNSAT verdict was accepted. The experiments therefore support both implementation soundness and lack of completeness.

These are small exact-3CNFs, not a performance claim on the larger corpus.

---

## 6. Explicit unique-model counterexample

The search found a six-variable, 19-clause exact-3CNF with exactly one model:

\[
x_1=x_2=x_3=x_4=x_6=1,\qquad x_5=0.
\]

Its clauses, using signed integer literals, are:

```text
(-1,-5,-6), (2,-3,-5), (-3,4,-6), (3,-4,5),
(3,4,5), (-1,5,6), (1,2,5), (1,3,-5),
(1,-3,6), (2,-3,5), (2,4,-5), (-2,3,4),
(1,4,-5), (-2,-5,6), (-4,5,6), (-1,2,6),
(1,4,6), (3,4,-6), (1,-2,-6)
```

At the root, even the stronger all-variable propagation finds no forced assignment. The first variable is then guessed false.

For that first bit:

- the incident block has a local completion with \(x_1=0\);
- it also has a local completion with \(x_1=1\);
- the full residual after \(x_1=0\) is exhaustively UNSAT;
- the unique global model requires \(x_1=1\).

Thus the first bit is locally underdetermined but globally fixed. No later variable is locally determined at the root. Once the wrong value is permanently assigned, later propagation can expose the contradiction but cannot repair the bit without backtracking.

Using the opposite initial polarity returns SAT with one guess. Success therefore depends on guess polarity, not on a guaranteed later determination.

### Strategy comparison on the same satisfiable instance

| Local mode | Guess position | Guess value | Result | Guesses |
|---|---|---:|---|---:|
| over7 | first | false | INCONCLUSIVE | 1 |
| over7 | first | true | INCONCLUSIVE | 5 |
| over7 | last | false | INCONCLUSIVE | 2 |
| over7 | last | true | INCONCLUSIVE | 2 |
| all | first | false | INCONCLUSIVE | 1 |
| all | first | true | SAT | 1 |
| all | last | false | INCONCLUSIVE | 2 |
| all | last | true | INCONCLUSIVE | 2 |

Assigning later bits first therefore does not generally determine the earlier bit correctly. Seven of the eight tested strategy variants miss this satisfiable instance.

This counterexample rules out completeness of the implemented local-deferral mechanism. It does not prove that every conceivable no-backtracking algorithm must fail; an always-correct polynomial no-backtracking algorithm would itself amount to the desired SAT algorithm.

---

## 7. What would be needed to revive the no-backtracking proof

A proof would need an invariant stronger than local underdetermination, such as:

> Whenever a bit is not determined by the permitted propagation rules, **both** of its values have global completions.

If that invariant held, either value would be safe and no backtracking would be necessary. The unique-model counterexample shows that the current local rules do not establish it.

Equivalently, one could prove:

- every wrong branch produces a contradiction before any irreversible bit choice;
- every guessed bit is globally justified by a later forced assignment without revising earlier choices; or
- the number of unresolved alternatives retained symbolically stays polynomially bounded.

None follows from the over-7 rule or centered 2SAT propagation. The second statement is close to the desired theorem itself and would need a new global argument.

---

## 8. Reproduction

Run from the workspace root:

```bash
python -B prefix_deferral_20261228/prefix_deferral.py
```

The test is deterministic. It checks:

- \(G_k\) through \(k=12\);
- \(F_n\) through \(n=10\);
- the odd parity exact-3CNF;
- 300 random exact-3CNFs against exhaustive ground truth;
- the unique-model counterexample and all eight strategy variants;
- the exact return contract on every run.

Observed headline output:

```text
SAT solved: 225
SAT missed: 13
UNSAT certified: 60
UNSAT inconclusive: 2
ABORTED: 0
first guess x1=False; locally both sides viable=(True, True); globally wrong residual=UNSAT
opposite initial polarity: SAT, guesses=1
```

---

## 9. Bottom line

Deferral is useful and often avoids guessing, but it is not a universal substitute for backtracking. The experiment gives a concrete case where every permitted local rule leaves the first bit undecided, one value is globally impossible, and later-bit-first strategies still fail.

The resulting algorithm is an honest polynomial-time **partial** solver: small syntactic residuals, verified models, sound guess-free UNSAT certificates, and explicit inconclusive outcomes. Turning it into a universal polynomial solver requires a new theorem guaranteeing globally safe bit choices or polynomially bounded unresolved alternatives.
