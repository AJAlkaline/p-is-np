# Can a Polynomial Verifier Bound Residual ROBDD Compilation?

## An exact verifier-guided constructor, an explicit polynomial-budget version, and an exponential fixed-order lower bound

**Status: this is not a proof of P=NP.** It establishes a stronger negative fact about the previous fixed-order construction: its worst-case output can be exponential even for very simple polynomial-size 3CNFs with an \(O(k)\)-time assignment verifier. It also supplies an exact generic constructor and a genuinely polynomial-time **partial** compiler with hard budgets and adaptive order fallback. The partial compiler must be allowed to abort when its budgets are exhausted; no universal polynomial-time exact compiler has been obtained.

Everything in this directory is new. No prior source, proof, documentation, or artifact was edited.

---

## 1. What the verifier argument proves—and what it does not

Let \(F\) be a CNF and \(p\) a partial assignment. The residual viability question is

\[
V_F(p)\quad\Longleftrightarrow\quad
\exists a\;F(p,a)=1,
\]

where \(a\) assigns all still-unassigned variables.

The verifier observation is correct:

1. Substituting \(p\) into \(F\) and simplifying gives another CNF of width at most three; NP-completeness is not even needed for this residual construction.
2. A completing assignment \(a\) is a polynomial-size certificate.
3. The deterministic check \(F(p,a)\) takes polynomial time.

Thus **every viable residual has a polynomial-time certificate verifier**. This is exactly why prefix viability is in NP.

The missing distinction is between verification and decision:

- A certificate verifier can confirm a proposed satisfying completion.
- It does not establish that no completion exists after testing one or polynomially many candidates; exponentially many candidates may remain.
- A deterministic algorithm that always answers both “viable” and “not viable” in polynomial time would be a polynomial SAT solver.
- Polynomial-size, efficiently checkable certificates for **non-viability** as well would give short UNSAT certificates and imply NP=coNP, not a currently available general construction.

Two operations needed by an exact ROBDD constructor illustrate the difficulty:

- deciding that a residual is identically false is an UNSAT question;
- deciding that two arbitrary residual CNFs are semantically equivalent is a coNP question, because a differing assignment certifies inequivalence.

A canonical ROBDD manager can avoid explicitly solving these questions by structural recursion and hash-consing. But then it must actually construct the required states. The lower bound below shows that this state count can be exponential even though every individual residual has a fast positive-certificate verifier.

If “polynomial-time verifier” instead means a certificate-free algorithm that decides SAT and UNSAT, then assuming it for arbitrary 3SAT already assumes the desired polynomial solver. That stronger meaning cannot be used as an independent ingredient.

---

## 2. A generic verifier-guided ROBDD construction

The new `verifier_guided.py` implements the following fixed-order Shannon compiler.

### 2.1 Residual representation

A CNF is normalized by:

- deleting tautological clauses;
- deleting duplicate literals and clauses;
- sorting literals and clauses deterministically.

These operations preserve the exact Boolean function. Restriction by a literal deletes clauses satisfied by it and removes the falsified literal from every other clause.

No pure-literal assignment, unit propagation, or satisfiability-only simplification is used: such shortcuts can change the represented function unless their assigned variables and constraints are retained appropriately.

### 2.2 Recursive construction

For a residual \(R\) at level \(k\):

1. If the same `(level, residual-CNF)` key has already been compiled, reuse its node.
2. At a complete assignment, call the ordinary polynomial CNF verifier and return terminal 0 or 1.
3. Otherwise recursively compile the false and true restrictions of the next variable.
4. If both children are identical, return that child.
5. Otherwise return the unique-table node `(level, low, high)`.

### 2.3 Correctness theorem

**Theorem 2.1.** If the constructor returns, its root represents exactly the input CNF under the selected variable order.

**Proof.** At a leaf, the verifier returns the value of the original CNF on the complete assignment. Assume inductively that the two child results represent the false and true restrictions at level \(k\). The Shannon identity

\[
R=(\neg y_{k+1}\wedge R|_{y_{k+1}=0})
   \vee(y_{k+1}\wedge R|_{y_{k+1}=1})
\]

shows that the resulting node represents \(R\). Returning a child when both children coincide preserves the function, and unique-table merging reuses only nodes with identical level and children. Memoization uses exact syntactic residual equality, which implies semantic equality. Induction from level \(n\) back to the root proves the claim. ∎

The self-test compared the resulting diagram with direct CNF verification for every assignment of 50 random small CNFs, shuffled variable orders, empty CNFs, and empty clauses. It also checked malformed-literal rejection and bounded abort behavior.

### 2.4 Explicit polynomial budgets

The implementation has separate limits for:

- entered recursive states, including memo hits;
- allocated nonterminal nodes;
- verifier calls.

Every state performs only polynomial CNF restriction, normalization, hashing, and node work. Therefore, if all three limits are fixed polynomial functions of input size, the constructor is polynomial-time in the standard RAM model. Its contract is:

- **return:** the ROBDD is exact;
- **budget exceeded:** raise `CompilationBudgetExceeded` and return no purported answer.

This is an explicitly polynomial-time **partial** compiler. Removing the abort case while retaining a universal polynomial bound is precisely what has not been achieved.

### 2.5 Adaptive order fallback

`compile_with_order_fallback` tries a polynomially supplied collection of candidate orders under the same per-order budgets. The default candidates are numeric order and a deterministic first-seen, clause-grouped order.

With polynomially many candidates and polynomial per-order limits, total work is polynomial. A returned diagram is still exact. If every candidate exceeds its budget, the procedure aborts. This is a useful heuristic improvement, not a proof of universal completeness.

### 2.6 Verifier-call count does not measure construction cost

After all variables have been assigned, full CNF restriction leaves only two normalized residual keys: the empty CNF for true and the CNF containing an empty clause for false. Consequently, leaf memoization permits at most two verifier calls in this implementation.

On the measured lower-bound family, the compiler made exactly **two** verifier calls while still entering exponentially many internal states. This experimentally isolates the flaw in using verifier runtime or verifier-call count as a construction bound: residual restriction, memoization, and node allocation dominate the work.

---

## 3. An unconditional exponential fixed-order lower bound

For \(k\geq1\), define the 3CNF

\[
G_k=\bigwedge_{i=1}^{k}(x_i\vee y_i\vee z_i).
\]

It has \(3k\) variables and \(k\) clauses. A complete assignment is verified in \(O(k)\) time.

Use the numeric order

\[
x_1,\ldots,x_k,\;y_1,\ldots,y_k,\;z_1,\ldots,z_k.
\]

### 3.1 Residual functions after the \(x\)-block

For every assignment \(a\in\{0,1\}^k\) to the \(x\)-variables, define

\[
S_a=\{i:a_i=0\}.
\]

If \(x_i=1\), clause \(i\) disappears. If \(x_i=0\), it becomes \(y_i\vee z_i\). Hence the residual is

\[
R_{S_a}=\bigwedge_{i\in S_a}(y_i\vee z_i).
\]

There are \(2^k\) such residuals. The empty-set residual is true; every other residual is nonconstant.

### 3.2 All residuals are distinct

Suppose \(S\neq T\), and choose an index in their symmetric difference. Set that clause's \(y_i,z_i\) to false, thereby falsifying the residual whose index set contains it. Set every other \(y_j,z_j\) to true. This satisfies the other residual. Thus the two functions differ on an explicit suffix.

A reduced ordered BDD therefore needs a distinct reachable nonterminal node for each of the \(2^k-1\) nonempty residuals. Complement edges do not avoid the bound: none of these residuals is the complement of another, because every one of them is satisfied by the all-true suffix.

**Theorem 3.1.** Every explicit ROBDD for \(G_k\) in the numeric order above has at least

\[
2^k-1=2^{n/3}-1
\]

reachable nonterminal nodes. Any constructor returning that explicit diagram therefore needs exponential worst-case time and output space in \(n\).

This applies directly to the previous clause-by-clause constructor when used with its default numeric order. “May be exponential” can now be strengthened to “is exponential on this explicit infinite family.”

### 3.3 The same formulas have linear ROBDDs in another order

Now use

\[
x_1,y_1,z_1,\;x_2,y_2,z_2,\;\ldots,\;x_k,y_k,z_k.
\]

Proceeding from the last clause backward, each clause contributes one node for each of its three variables. The high branch of \(x_i\) or \(y_i\), and the true branch of \(z_i\), point to the already constructed tail. The false branch of \(z_i\) points to false. The resulting reachable diagram has exactly \(3k\) nonterminal nodes.

Thus the lower bound is a statement about the specified fixed order, not about every possible order. It does not rule out an adaptive-order polynomial compiler for all 3CNF.

---

## 4. Measurements

### 4.1 Exact fixed-order ROBDD sizes

The new `fixed_order_lower_bound.py` used the existing BDD implementation without editing it.

| \(k\) | Variables \(3k\) | Bad-order residual nodes | Proved lower bound \(2^k-1\) | Grouped-order nodes |
|---:|---:|---:|---:|---:|
| 4 | 12 | 62 | 15 | 12 |
| 8 | 24 | 1,534 | 255 | 24 |
| 12 | 36 | 32,766 | 4,095 | 36 |

For every tested \(1\leq k\leq12\), the bad order satisfied the proved lower bound and the grouped order had exactly \(3k\) nodes. At \(k=12\), the bad construction allocated 36,885 nodes in total.

### 4.2 Verifier-guided compiler scaling

The new `verifier_scaling.py` measured the Shannon constructor itself:

| \(k\) | Bad states | Bad nodes | Good states | Good nodes | Verifier calls, either order |
|---:|---:|---:|---:|---:|---:|
| 1 | 11 | 3 | 11 | 3 | 2 |
| 4 | 247 | 62 | 71 | 12 | 2 |
| 8 | 6,135 | 1,534 | 151 | 24 | 2 |

For every tested \(1\leq k\leq8\), the bad-order compiler entered at least \(2^k\) states, as required by the distinct \(x\)-prefix residuals.

A run at \(k=10\) with limits of 1,000 states, nodes, and verifier calls stopped explicitly with `state budget exceeded`. The adaptive fallback then rejected the exhausted bad order and compiled the same formula exactly in grouped order with 30 nodes.

These measurements demonstrate both sides of the implementation contract: exact return under a successful budget, and explicit failure rather than approximation when the budget is insufficient.

---

## 5. What a successful universal proof would still need

The verifier supplies easy local evaluation but is insufficient for a polynomial residual bound. A complete ROBDD-based proof would need a theorem of roughly the following form.

### 5.1 Adaptive polynomial residual-compilation theorem

> For every 3CNF \(F\) of input size \(N\), find in polynomial time a variable order and construct its exact ROBDD, with polynomially bounded total time, output size, and all intermediate allocations.

Theorem 3.1 shows that the order cannot be arbitrary or fixed numerically. The theorem must include a proved order-selection method and must bound intermediate conjunctions as well as the final reachable diagram.

Such a theorem would imply P=NP by residual-prefix descent. It has not been proved here.

### 5.2 A sufficient residual-state bound

For an order \(\pi\), let

\[
\mathcal R_\pi(F)=\{F|_p:p\text{ is a prefix in the order }\pi\}/\text{semantic equivalence}.
\]

A polynomial bound on \(|\mathcal R_\pi(F)|\) is necessary for a polynomial-size explicit fixed-order ROBDD. To obtain a polynomial constructor, one must additionally show how to find the order and construct or merge the states in polynomial time, including transient work.

The family \(G_k\) has exponentially many residual equivalence classes under the bad order. Moreover, each of the \(2^k\) residuals immediately after the \(x\)-block is satisfiable and has a short satisfying certificate checked in \(O(k)\) time. Therefore the verifier hypothesis alone cannot supply this bound.

### 5.3 Possible routes not excluded by the lower bound

The following remain logically available:

1. an adaptive-order theorem guaranteeing polynomial ROBDDs for every 3CNF;
2. a different exact residual representation with polynomial prefix transfer and witness recovery;
3. recompilation after each prefix using a new polynomial SAT decision method;
4. a polynomial 3SAT algorithm unrelated to ROBDDs.

None is supplied by the current construction. The lower bound also does not prove that these routes are impossible.

---

## 6. Reproduction

Run from the repository root:

```bash
python -B poly_residual_20261227/verifier_guided.py
python -B poly_residual_20261227/fixed_order_lower_bound.py
python -B poly_residual_20261227/verifier_scaling.py
python -m py_compile poly_residual_20261227/verifier_guided.py poly_residual_20261227/fixed_order_lower_bound.py poly_residual_20261227/verifier_scaling.py
```

Observed validation results:

```text
verifier-guided self-test: 50 random CNFs, all assignments checked; bounded abort verified
All rows: bad_residual >= 2^k-1; good_residual = 3k.
Polynomially capped k=10 run: explicit abort (state budget exceeded).
Adaptive fallback: bad order exhausted its budget; grouped order compiled exactly with 30 nodes.
```

All three scripts passed syntax validation. No runtime measurement is used as an asymptotic proof; Theorem 3.1 supplies the exponential lower bound independently of the measurements.

---

## 7. Exact status

| Claim | Status after this attempt |
|---|---|
| Every residual has a polynomial-time positive-certificate verifier | **Yes** |
| That verifier decides non-viability in polynomial time | **No; not without a new argument** |
| A generic verifier-guided exact ROBDD constructor exists | **Yes, implemented** |
| Hard polynomial budgets give a polynomial-time exact-or-abort compiler | **Yes, implemented** |
| Adaptive order fallback can recover linear constructions on \(G_k\) | **Yes, implemented and measured** |
| The previous default-order constructor is worst-case polynomial | **No; disproved by \(G_k\)** |
| A polynomial verifier bounds the number of residual states | **No; disproved for the fixed bad order** |
| Every 3CNF is known to require exponential ROBDDs under every order | **Not claimed; \(G_k\) itself has a good order** |
| A universal adaptive-order polynomial ROBDD compiler exists | **Unproved** |
| P=NP has been proved | **No** |

### Bottom line

The best valid outcome of this attempt is twofold. First, it supplies a generic exact constructor and a polynomial-budget, adaptive-order partial compiler. Second, it proves that the previous fixed-order method cannot be universally polynomial and that a fast verifier for every residual does not repair this problem.

To continue toward P=NP, the essential new theorem must control residual-state count and construction work under an efficiently discoverable order—or replace explicit ROBDD compilation altogether. The polynomial verifier remains useful at complete assignments, but it does not provide that missing global bound.
