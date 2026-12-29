# The over-7 local-block rule

## Sound pruning, a polynomial 3CNF local test, and why it does not bound elimination width

**Status: this is not a proof of P=NP or a universal polynomial-time solver.** The immediate-UNSAT inference is sound. The claimed constant bound on neighborhood size is false. For genuine clauses of width at most three that all contain the tested variable, the local SAT test is nevertheless polynomial by reduction to two 2SAT instances. The rule remains an incomplete pruning device: local block satisfiability does not imply global satisfiability, and no bound on residual construction or total elimination work follows.

All files in this directory are new. No prior project file was edited.

---

## 1. The sound inference

Let \(F\) be a CNF, let \(x\) be a variable, and let \(B_x\subseteq F\) be the clauses incident to \(x\).

If \(B_x\) is unsatisfiable, then \(F\) is unsatisfiable:

\[
UNSAT(B_x)\implies UNSAT(F),
\]

because every model of \(F\) must satisfy every clause in the subset \(B_x\).

Thus the proposed immediate return of UNSAT is correct when the local answer is exact. Testing the block only after a clause-count threshold does not affect this soundness argument.

The converse is not valid:

\[
SAT(B_x)\not\Rightarrow SAT(F).
\]

“Over-7 plus no local contradiction” must therefore remain a sample classification, not a SAT certificate. Continuing an exact elimination procedure is sound; declaring SAT because the local block is satisfiable is not.

---

## 2. The threshold requires an exact-3CNF qualification

For an exact 3-clause over a set of \(N\) variables, at most \(2^{N-3}\) complete assignments falsify it. Consequently, \(m\) such clauses falsify at most

\[
m2^{N-3}
\]

assignments. If \(m\le7\), this is strictly less than \(2^N\), leaving a satisfying assignment. Thus an exact-3CNF with at most seven clauses is satisfiable.

Eight clauses suffice for UNSAT by taking all eight sign patterns over three variables. Each pattern excludes one assignment. This also shows that eight is the minimum possible number of clauses in an unsatisfiable exact-3CNF under the usual semantics.

This argument does **not** apply unchanged to residual clauses of width less than three. For example,

\[
(x)\land(\neg x)
\]

has only two clauses and is already unsatisfiable. Empty clauses give an even more immediate contradiction. Any implementation must therefore distinguish:

- exact width-three clauses;
- clauses of width at most three;
- arbitrary derived residual clauses or factors.

The script verifies the all-eight-pattern construction and every seven-clause subset exhaustively.

---

## 3. The neighborhood is not bounded by nine variables

Consider

\[
B_m=\bigwedge_{i=1}^{m}(x\lor a_i\lor b_i),
\]

with all \(a_i,b_i\) distinct.

Every clause contains \(x\). At \(m=8\), the block has

\[
1+2m=17
\]

variables, not at most nine. For arbitrary \(m\), its neighborhood grows as \(2m+1\). The formula is satisfiable by setting \(x=true\), so this is not an artifact of an already contradictory block.

Therefore, clause count alone gives only a linear bound in \(m\) on neighborhood size, not a constant bound. Exhaustive enumeration of the whole neighborhood costs \(2^{2m+1}\) assignments in this family if used naively.

If an implementation checks at exactly eight clauses after every single-clause insertion, then one check has at most 17 variables and hence constant enumeration cost. That would require a separate proof that residual blocks cannot jump from seven to a much larger size in one elimination operation. It still would not bound the rest of the elimination algorithm.

---

## 4. A better cost argument: two 2SAT checks

For clauses of width at most three that all contain \(x\), no neighborhood enumeration is necessary.

Fix \(x=0\). Clauses satisfied by that assignment disappear; every remaining incident clause has at most two literals. The residual is therefore a 2CNF. The same holds after fixing \(x=1\). Hence

\[
SAT(B_x)\iff SAT(B_x|_{x=0})\;\lor\;SAT(B_x|_{x=1}),
\]

and both instances are decidable in linear time by the standard implication-graph/SCC algorithm for 2SAT.

This gives an exact local test polynomial in the block representation, regardless of whether its neighborhood has 9, 17, or many more variables.

It also gives a stronger sound propagation rule:

| Local \(x=0\) side | Local \(x=1\) side | Valid global inference |
|---|---|---|
| UNSAT | UNSAT | \(F\) is UNSAT |
| UNSAT | SAT | \(x=1\) is forced in every global model |
| SAT | UNSAT | \(x=0\) is forced in every global model |
| SAT | SAT | No local forcing follows |

The forced-literal cases follow because a global model using a locally impossible value would restrict to a local model with that value, which is a contradiction.

This improvement applies only while the incident residual expressions are clauses of width at most three. If elimination creates wider clauses or arbitrary residual factors, fixing \(x\) need not leave 2SAT, and this polynomial local-check argument no longer applies.

---

## 5. Exact-3CNF counterexample to “no local contradiction means SAT”

Begin with three binary parity constraints:

\[
x\ne y,\qquad y\ne z,\qquad z\ne x.
\]

Their conjunction is unsatisfiable: the first and third force \(y=z\), while the second requires \(y\ne z\).

Each inequality \(u\ne v\) is represented by two binary clauses:

\[
(u\lor v)\land(\neg u\lor\neg v).
\]

Convert every binary clause \(C\) to an exact-3CNF pair with its own fresh auxiliary \(w_C\):

\[
(C\lor w_C)\land(C\lor\neg w_C).
\]

The pair is equivalent to \(C\), so the complete construction is an exact 3CNF equivalent to the unsatisfiable parity triangle.

For each original variable \(x,y,z\):

- exactly eight residual clauses contain it;
- its incident block contains seven variables;
- its block is satisfiable, because it encodes only the two inequalities touching that variable, not the third inequality closing the contradictory cycle.

The script exhaustively checked that the whole formula is UNSAT while all three over-7 original-variable blocks are SAT.

This does not invalidate the immediate-UNSAT rule. It invalidates any converse or completeness claim: an UNSAT instance can enter the over-7 regime without exhibiting the desired local contradiction.

---

## 6. Why the rule still does not bound width or total runtime

Even using two 2SAT checks, a universal polynomial-time claim would additionally need to prove that:

1. residual clauses/factors remain polynomially bounded in size;
2. transient conjunction and projection work remains polynomial;
3. the number of local checks and forced-literal rounds is polynomial in the original input;
4. the rule makes enough progress to prevent exponential residual growth;
5. a globally UNSAT instance is eventually rejected without requiring exponential elimination work;
6. a SAT instance can be completed without exponential backtracking.

A local check linear in an exponentially large residual is still exponential in the original input. Also, the parity counterexample shows that lack of a local contradiction does not imply global satisfiability or safe greedy assignment.

Accordingly, the rule is a sound and potentially useful pruning/propagation enhancement, not a width theorem.

---

## 7. Reproduction

Run from the workspace root:

```bash
python -B local_block_rule_20261228/local_block_analysis.py
```

Observed output:

```text
exact-3 threshold: all 8 patterns UNSAT; every 7-clause subset SAT
centered <=3CNF check: 200 random blocks, two 2SAT calls match enumeration
wide trigger: 8 exact-3 clauses can span 17 variables and be SAT
parity-triangle exact-3CNF: whole instance UNSAT
  variable 1: 8 incident clauses, 7 block variables, block SAT
  variable 2: 8 incident clauses, 7 block variables, block SAT
  variable 3: 8 incident clauses, 7 block variables, block SAT
qualification: with shorter residual clauses, 2 clauses already suffice for UNSAT
```

The random checks support the implementation. The soundness, 2SAT reduction, neighborhood growth, threshold qualification, and parity counterexample are established by the mathematical arguments above.

---

## 8. Exact status

| Claim | Status |
|---|---|
| An unsatisfiable subset of clauses implies global UNSAT | **Proved** |
| More than seven incident clauses implies local UNSAT | **False** |
| At most seven exact-3 clauses must be satisfiable | **Proved by counting** |
| At most seven residual clauses of width at most three must be satisfiable | **False when shorter clauses are allowed** |
| Eight incident exact-3 clauses have at most nine variables | **False; 17 is possible** |
| A centered width-at-most-three block can be checked in polynomial time | **Proved via two 2SAT calls** |
| One-sided local UNSAT can force the central literal globally | **Proved** |
| Local block SAT implies global SAT | **False, with exact-3CNF counterexample** |
| The rule proves polynomial elimination width | **No** |
| The rule proves P=NP | **No** |
