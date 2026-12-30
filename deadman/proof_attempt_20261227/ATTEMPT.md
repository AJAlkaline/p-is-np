# Residual Prefix Oracles and Elimination Width

## A constructive attempt, its precise conditional result, and the remaining obstruction

**Status: this is not a proof of P=NP.** It supplies an exact, implemented prefix oracle; disproves a universal low-primal-width route; exposes missing transient-conjunction costs; and isolates a sufficient polynomial-compilation condition. The decisive universal construction remains unproved.

All artifacts in this directory are new. No existing proof, laboratory, or documentation file was modified.

---

## 1. Setup and the two gaps

Let \(F\) be a CNF with variables \(x_1,\ldots,x_n\), and fix a permutation \(\pi\) of the variables. Write \(y_j=x_{\pi(j)}\). For a Boolean prefix \(p=(p_1,\ldots,p_k)\), define

\[
V_F(p)\quad\Longleftrightarrow\quad
\exists y_{k+1},\ldots,y_n\;
F(p_1,\ldots,p_k,y_{k+1},\ldots,y_n)=1.
\]

A **prefix oracle** answers exactly \(V_F(p)\). Given such an oracle, witness descent is easy. The two original objections are therefore distinct:

1. **Oracle gap:** exhibit the oracle and prove its answers correct, then account for the cost of constructing it.
2. **Width/cost gap:** prove that the proposed elimination process constructs all required residuals in polynomial time, including transient conjunctions—not merely that its final or post-projection scopes look small.

The attempt below closes the correctness part of the first gap. It does not close either polynomial-time gap for arbitrary 3CNF.

---

## 2. An exact residual-ROBDD prefix oracle

### 2.1 Construction

For the chosen order \(y_1,\ldots,y_n\), construct a reduced ordered binary decision diagram (ROBDD) for \(F\). Complement edges are permitted. Each nonterminal node has a zero-based level \(j\in\{0,\ldots,n-1\}\), corresponding to variable \(y_{j+1}\), and two outgoing cofactors; reduction merges isomorphic nodes and removes nodes whose two cofactors coincide.

One direct construction is:

1. Build the ROBDD of each clause.
2. Conjoin the clause diagrams with a canonical `apply` operation.
3. Use the resulting root edge as the residual at the empty prefix.

This is implemented in `prefix_oracle.py` by `ResidualPrefixOracle`. It is an exact construction, not a heuristic viability predictor.

### 2.2 Residual query

For a prefix \(p\) of length \(k\), start at the root and inspect levels in order:

- At a node at level \(j<k\), follow the low child if \(p_{j+1}=0\), and the high child otherwise.
- If the next represented level is greater than the next prefix level, skip the missing levels: the current residual does not depend on those variables.
- At a terminal, stop.

Let \(D_p\) denote the resulting residual edge. By induction on the prefix length,

\[
D_p\text{ represents }F(p_1,\ldots,p_k,y_{k+1},\ldots,y_n).
\]

Complement edges do not change this statement: their cofactors are complemented consistently before following a branch.

### 2.3 Correctness theorem

**Theorem 2.1 (exact prefix answers).** For every prefix \(p\),

\[
V_F(p)\quad\Longleftrightarrow\quad D_p\neq 0.
\]

**Proof.** The residual identity above reduces the claim to the standard nonzero-residual lemma for a reduced diagram. The zero edge represents the constantly false function. The true edge and every nonzero nonterminal residual have a path to the true terminal. Following that path, and assigning skipped variables arbitrarily, gives a satisfying completion. Conversely, a satisfying completion gives a path to the true terminal, so the residual cannot be zero. ∎

The reduction assumption matters: in an unreduced diagram, a nonzero node could have two zero children and still represent false.

### 2.4 Witness descent

Start with the empty prefix. If its answer is false, \(F\) is unsatisfiable. Otherwise, for \(k=0,\ldots,n-1\):

1. Ask whether the current prefix extended by \(1\) is viable.
2. If yes, append \(1\); otherwise append \(0\).

**Theorem 2.2 (witness correctness).** This procedure returns a satisfying assignment after \(n\) child decisions, plus the initial satisfiability query.

**Proof.** The empty prefix is viable. If a prefix is viable, at least one of its two one-bit extensions is viable. Thus, if the true extension is not viable, the false extension must be viable. Induction preserves viability through all \(n\) levels. A full-length viable prefix is itself a satisfying assignment. Mapping the ordered bits through \(\pi^{-1}\) gives a model in the original variable numbering. ∎

Skipped ROBDD levels cause no difficulty: the oracle answers viability in the full variable order, not merely along nodes physically present in the diagram.

### 2.5 Implementation checks

The new implementation explicitly handles:

- empty CNFs and empty clauses;
- shuffled variable orders;
- skipped ROBDD levels;
- complement edges;
- UNSAT instances and full-length prefixes.

A deterministic randomized self-test compared **every prefix** of 100 random small CNFs against exhaustive enumeration and checked every returned model. The observed result was:

```text
prefix-oracle self-test: 100 random CNFs, all prefixes checked
```

These tests support the implementation; Theorems 2.1 and 2.2 are the actual correctness argument.

### 2.6 The unresolved cost

Once an ROBDD has been built, a prefix query walks at most \(n\) represented nodes, and witness extraction uses \(n\) such queries followed by a model check. Thus post-construction descent is polynomial in the input and diagram size.

This does **not** make the complete oracle polynomial-time. Building clause diagrams and conjoining them can take exponential time or space. A small final diagram is also insufficient by itself: an intermediate conjunction may be exponentially larger. The original objection therefore survives in a sharper form:

> Exact residual construction supplies the oracle mathematically, but no universal polynomial-time constructor has been supplied.

---

## 3. The universal raw-width hypothesis is false

A natural attempt to bound the oracle construction is to claim that every 3CNF has an elimination order of polylogarithmic or otherwise small induced width. This claim cannot be repaired as a statement about the original primal graph.

For \(n\geq 3\), define

\[
F_n=\bigwedge_{1\leq i<j<k\leq n}(x_i\vee x_j\vee x_k).
\]

### 3.1 Polynomial input size

There are \(\binom n3=\Theta(n^3)\) clauses, each of width three. Consequently, \(F_n\) has polynomially large 3CNF input.

### 3.2 Every original-factor order has clique width

Every pair of variables occurs together in some clause. Hence the primal graph of \(F_n\) is \(K_n\).

Under ordinary induced-width elimination, the first eliminated vertex has \(n-1\) neighbors. Fill-in among a clique changes nothing, and the remaining graph is still a clique. Therefore **every** original-variable elimination order has induced width exactly \(n-1\), not merely the min-fill order or another poor heuristic.

**Consequence.** No theorem asserting polylogarithmic raw primal induced width for every 3CNF is true. The reported linear growth of random 3CNF under min-fill did not by itself disprove the existence of better orders; this family proves the stronger statement that no narrow original-factor order exists.

### 3.3 The formula is nevertheless easy

\(F_n\) is satisfied exactly by assignments with **at most two false variables**:

- If three variables are false, the clause on precisely those three variables is false.
- If at most two are false, every triple contains a true variable.

In particular, the all-true assignment satisfies \(F_n\). High primal width therefore does not imply semantic hardness or a large residual representation.

---

## 4. The reported width omits transient conjunction work

The existing exact elimination algorithm conjoins every factor in a bucket and only then existentially projects the eliminated variable. Let its binary conjunction inputs at one call be \(A\) and \(B\). Truth-table conjunction enumerates

\[
2^{|\operatorname{scope}(A)\cup\operatorname{scope}(B)|}
\]

rows, with additional per-row and allocation work. This transient union scope must be included in any runtime bound.

The existing `SolveResult.width` records input factors and stored derived residuals. Its `schedule_cost` is computed from post-projection derived widths. Neither quantity charges every transient conjunction scope.

### 4.1 The clique family exposes the mismatch

For \(F_n\), use ascending variable order in the table solver. Every bucket consists of positive clauses. Setting the currently eliminated variable to true satisfies its entire bucket, so existential projection of that bucket is constantly true. Thus the recorded post-projection widths are zero.

Before that projection, however, conjunction can materialize a much wider relation. Instrumenting the existing conjunction routine, without modifying its source, gave the following for every tested \(4\leq n\leq12\):

- primal graph: \(K_n\);
- satisfiable: yes;
- reported width: \(3\);
- every reported post-projection width: \(0\);
- maximum transient conjunction arity: \(n\).

At \(n=12\), the measured row was:

| Quantity | Observed value |
|---|---:|
| Variables | 12 |
| Clauses | 220 |
| Reported width | 3 |
| Schedule cost | 20 |
| Maximum transient conjunction arity | 12 |
| Conjunction-loop iterations | 638,592 |

The observed schedule cost follows \(2(n-2)\) on this range while transient arity is \(n\). Thus the reported schedule does not bound actual intermediate conjunction work.

**Required correction to any proof using this solver.** Define and bound the maximum transient arity over all conjunction calls, as well as the total number of table rows, BDD apply pairs, unique-table allocations, canonicalization work, and projection work. A bound on stored post-projection residuals alone is not a runtime theorem.

---

## 5. Small residuals can survive exponential structural width

The family \(F_n\) also shows why abandoning raw width need not mean abandoning residual compilation.

Build its ROBDD in numeric order. A reachable nonterminal state is determined by the next variable level and the number \(c\in\{0,1,2\}\) of false variables already seen. More than two false variables leads immediately to the false terminal. Near the end, states merge or collapse to true:

- level \(1\): one state;
- level \(2\): two states;
- levels \(3,\ldots,n-2\): three states per level;
- level \(n-1\): two states (\(c=0\) has collapsed to true);
- level \(n\): one state (\(c=0,1\) have collapsed to true, leaving only \(c=2\)).

States with different retained values of \(c\) at the listed levels are non-equivalent because their suffixes allow different numbers of additional false variables. For \(n\geq4\), the reachable nonterminal count is therefore

\[
1+2+3(n-4)+2+1=3n-6.
\]

The implementation measured exactly \(3n-6\) residual nodes for every \(4\leq n\leq16\), including 6 nodes at \(n=4\), 30 at \(n=12\), and 42 at \(n=16\).

This proves that the **final** residual representation of this clique family is linear. After recognizing the family, one could also emit this threshold diagram directly in polynomial time. It does not prove that an arbitrary clause-by-clause construction has polynomial intermediate cost, and it says nothing universal about other 3CNFs.

The useful distinction is:

\[
\text{large primal induced width}
\;\not\Rightarrow\;
\text{large semantic residuals}.
\]

Accordingly, a successful approach could bypass original-graph width entirely, but it would need a general compression theorem rather than this family-specific threshold argument.

---

## 6. A replacement condition that would actually imply P=NP

The strongest sound formulation produced by this attempt is the following.

### 6.1 Uniform polynomial residual compilation

**Condition UPRC.** There is a deterministic polynomial-time algorithm that, given an arbitrary 3CNF \(F\), outputs a variable order and an exact residual representation \(D_F\) such that:

1. for every prefix \(p\) in that order, the residual reached by \(p\) is nonzero exactly when \(V_F(p)\) holds;
2. the representation has polynomial total encoding size and supports each residual walk in polynomial time;
3. the constructor's time and space bounds include all intermediate conjunction, projection, reduction, hashing, and allocation work.

An ROBDD is one possible representation, but the implication below does not depend on choosing ROBDDs specifically.

**Theorem 6.1.** UPRC implies P=NP.

**Proof.** Given a 3CNF \(F\), run the polynomial-time compiler and query the empty prefix. The answer is exactly the satisfiability answer by Theorem 2.1. Thus 3SAT is decidable in polynomial time. Since 3SAT is NP-complete under polynomial-time many-one reductions, every language in NP is decidable in polynomial time. Together with P⊆NP, this gives P=NP. Moreover, Theorem 2.2 extracts a satisfying assignment in polynomial additional time. ∎

A generalized version may preprocess or transform \(F\), but then its compiled prefixes must transfer exactly to prefixes of the original relation, and a polynomial-time witness-recovery map must be supplied. Satisfiability preservation alone is not enough for the prefix theorem.

### 6.2 Decision-only compilation is just the original problem

If the compilation requirement is weakened to producing only a constant true/false residual for \(F\), then it is equivalent to asking for a polynomial-time 3SAT decision procedure. Conversely, any such procedure would produce exactly that constant residual. Reapplying it after each chosen literal would also implement prefix descent by recomputation.

Thus a decision-only formulation is equivalent to the goal, not independent evidence for it. The full residual-representation formulation above is sufficient, but no converse is claimed for a prescribed representation such as ROBDDs.

### 6.3 What has not been achieved

No algorithm in this attempt is known to satisfy UPRC on arbitrary 3CNF. In particular:

- the implemented ROBDD constructor may be exponential;
- no proved variable-order heuristic guarantees polynomial residuals;
- no proved bound covers every transient BDD or truth-table operation;
- the linear diagram for \(F_n\) is a family-specific semantic compression, not a universal compiler;
- random-3CNF measurements, whether linear or sublinear, do not establish a worst-case bound.

UPRC is therefore a precise remaining target, not a disguised claim that the target has already been proved.

---

## 7. Why simple preprocessing does not finish the proof

Pure-literal elimination immediately solves the all-positive family \(F_n\), but it cannot be used unchanged to construct the complete original prefix relation.

For example,

\[
(x\vee y\vee z)\wedge(x\vee y\vee\neg z)
\]

is equivalent to \(x\vee y\). The pure positive literal \(x\) can be set to true while preserving satisfiability. Nevertheless, the original prefix \(x=0\) is viable: take \(y=1\). Setting \(x=1\) discards that viable prefix.

Therefore:

- pure-literal simplification is valid for a SAT/UNSAT verdict and for constructing **some** model when its assignments are retained;
- it is not, by itself, valid for an oracle that must preserve every viable original prefix;
- a general proof needs a relation-preserving transformation, a mechanism to recompile under each prefix, or an explicit witness section with a proved recovery map.

This distinction prevents an easy SAT preprocessing observation from being overstated as a solution to prefix-oracle construction.

---

## 8. Reproduction

Run from the repository root:

```bash
python proof_attempt_20261227/prefix_oracle.py
python proof_attempt_20261227/width_counterexample.py
python -m py_compile proof_attempt_20261227/prefix_oracle.py proof_attempt_20261227/width_counterexample.py
```

The first command exhaustively checks all prefixes of 100 random small CNFs. The second constructs the clique family, measures the existing solver's transient conjunctions, and compares ROBDD residual sizes. The third checks both new scripts for syntax errors and completed successfully.

No timing number is used as an asymptotic proof. The significant measurements are the structural graph, scopes, operation counts, and residual node counts.

---

## 9. Exact status after this attempt

| Claim | Status |
|---|---|
| A correct residual-based prefix oracle exists and is implemented | **Proved and tested** |
| Given the compiled residual, witness descent is polynomial | **Proved** |
| ROBDD construction is polynomial for every 3CNF | **Unproved; false as a claimed consequence of current results** |
| Every 3CNF has a narrow original-primal elimination order | **Disproved by \(F_n\)** |
| The existing reported width bounds all solver work | **Disproved by transient-arity measurements** |
| High primal width forces large residuals | **Disproved by the linear \(F_n\) ROBDD** |
| UPRC would imply P=NP | **Proved conditionally** |
| UPRC has been constructed for arbitrary 3CNF | **No** |
| P=NP has been proved | **No** |

### Bottom line

This attempt makes the oracle explicit and replaces two vague objections with exact mathematical requirements. It also identifies a real counterexample to the universal width hypothesis and to the adequacy of the current cost metric. The remaining difficulty is still the central one: either construct and bound a uniform polynomial residual compiler for arbitrary 3CNF, or provide a different polynomial-time 3SAT algorithm. Until one of those is done, the repository does not contain a solid P=NP proof or a universal polynomial-time 3SAT solver.
