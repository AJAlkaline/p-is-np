# Witness-Only 3SAT Search

## What NP-completeness, residual verifiers, and actual witnesses can—and cannot—provide

**Status: this is not a proof of P=NP.** It removes the unnecessary requirement to build a full ROBDD, proves the trivial cases where an actual witness makes prefix extension immediate, and implements a complete witness-only search. It also constructs an explicit satisfiable 3CNF family on which a natural verifier-only, fixed-order search takes exponential time before finding its first model. No universal polynomial witness finder has been obtained.

Everything in this directory is new. No prior source, proof, documentation, or artifact was edited.

---

## 1. The central distinction: existence versus possession

Let \(F\) be a 3CNF, fix a variable order \(y_1,\ldots,y_n\), and let \(p\) be a prefix of length \(k\). A **witness for prefix viability** is an actual complete assignment \(a\) such that

\[
a\text{ agrees with }p
\quad\text{and}\quad
F(a)=1.
\]

Equivalently, the unassigned suffix of \(a\) satisfies the residual \(F|_p\).

There are two very different assertions:

1. **Existence:** \(\exists a\;(a\text{ agrees with }p\wedge F(a)=1)\).
2. **Possession:** the algorithm has explicit bits for such an \(a\).

NP-completeness and the ordinary polynomial verifier concern the first assertion and the ability to check the second. They do not, by themselves, convert the first into the second in deterministic polynomial time.

---

## 2. When an actual witness does give an easy path

### 2.1 Extending a prefix with a known compatible witness

Suppose an explicit witness \(a\) for \(p\) is already available. Then the next viable bit is simply

\[
b=a_{k+1}.
\]

The prefix \(p'=(p_1,\ldots,p_k,b)\) is viable, and **the same assignment \(a\)** is a witness for \(p'\). No new SAT call is needed.

Iterating this operation reaches a complete satisfying assignment in \(n\) steps. At each step, a satisfying assignment for the current prefix is already available, so there is nothing left to search.

This is implemented by `extend_prefix_with_witness`. It validates compatibility and satisfaction, reads the next bit from the witness, and retains that witness. Random tests checked the complete path for satisfying small CNFs and shuffled variable orders.

### 2.2 Moving between full and prefix witnesses

Given an actual full model \(a\) of \(F\):

- every prefix agreeing with \(a\) is viable;
- its next bit is read directly from \(a\);
- restricting \(a\) to any subset of variables gives the corresponding partial assignment;
- combining a viable prefix with an explicit satisfying suffix gives a full model.

Similarly, if a child prefix \(p,b\) has an actual witness \(a\), the same \(a\) is a witness for its parent \(p\). Moving upward in this sense is immediate. Moving downward requires knowing a compatible witness or making a correct new branch choice.

### 2.3 A known full witness need not help an arbitrary prefix

A full model \(a\) of \(F\) only helps with prefixes that agree with \(a\). For example, take

\[
F=x\vee y,\qquad a=(x=1,y=0).
\]

The prefix \(x=0\) is viable, with witness \((x=0,y=1)\), but the known model \(a\) is incompatible with that prefix and does not locate its witness.

Even if we separately know that \(x=0\) is viable, finding its compatible completion is a new residual-search problem. A model of the unconstrained original formula need not provide information about that constrained problem.

---

## 3. What 3SAT's NP-completeness contributes

### 3.1 Every intermediary query has a positive-certificate verifier

For a prefix \(p\), form

\[
F_p=F\wedge\bigwedge_{j=1}^{k}\ell_j,
\]

where \(\ell_j\) is the unit clause imposing the \(j\)-th prefix bit. The intermediary viability query is exactly SAT(\(F_p\)). Substitution and simplification produce a CNF of width at most three directly; invoking NP-completeness is unnecessary.

A completing suffix is a polynomial-size certificate, and the ordinary CNF verifier checks it in polynomial time. Thus every intermediary **positive** query has the same verifier structure as the original problem.

If an actual certificate is supplied, the model is already available. If only a candidate is supplied and rejected, other completions remain untested. If no certificate is supplied, the verifier does not find one.

### 3.2 Self-reducibility gives a search rule only with decisions

The special structure of 3SAT gives the exact recurrence

\[
\operatorname{SAT}(F_p)
\Longleftrightarrow
\operatorname{SAT}(F_{p,0})
\vee
\operatorname{SAT}(F_{p,1}).
\]

With a polynomial-time **decision procedure** for these residual queries, a model follows by \(n\) adaptive calls. But this is the same prefix-decision requirement as before, now restricted to one live path.

With only a verifier, the recurrence says that a certificate exists in at least one child whenever the parent is viable. It does not identify that child deterministically.

### 3.3 NP reductions transport actual witnesses, not mere existence

Cook–Levin-style reductions and standard NP-completeness reductions can provide polynomial-time maps between instances and, when designed constructively, between actual certificates. If an explicit certificate for a reduced instance is available, its inverse witness map can recover a certificate for the original problem.

But applying a reduction to an instance known only to be satisfiable does not manufacture the reduced instance's certificate. The accepting nondeterministic choices or satisfying suffix remain to be found.

A generic polynomial procedure that turned “this NP instance has a witness” into an explicit witness, using only its verifier, would in particular find 3SAT models. This is precisely the missing search result, not a known consequence of NP-completeness.

---

## 4. Witness-only search is enough, but is not worst-case easier than decision

Define the total search function

\[
\operatorname{FindModel}(F)=
\begin{cases}
a\text{ with }F(a)=1,&F\text{ satisfiable},\\
\text{“UNSAT”},&F\text{ unsatisfiable}.
\end{cases}
\]

**Theorem 4.1.** There is a polynomial-time algorithm for `FindModel` if and only if 3SAT is decidable in polynomial time.

**Proof.**

- **Search implies decision.** Run `FindModel`; output SAT exactly when it returns a model. A returned model can additionally be checked with the polynomial verifier.
- **Decision implies search.** Given a polynomial SAT decider, test the empty prefix. If UNSAT, stop. Otherwise, at each level use the decider on the true-child residual; choose it if SAT, otherwise choose the false child. Viability is preserved inductively, and the final prefix is a model. Polynomially many polynomial-time calls give polynomial total time. ∎

Therefore, restricting attention to one witness is completely legitimate and avoids the ROBDD output-size lower bounds. It does not create a new complexity shortcut: a general total polynomial witness finder would still imply P=NP.

---

## 5. A complete witness-only constructor

The new `witness_search.py` implements depth-first search without building an ROBDD.

At each state it:

1. restricts the residual CNF by one chosen literal;
2. stops successfully if every clause is already satisfied, filling unassigned variables arbitrarily;
3. backtracks if the residual contains an empty clause, because every completion is then unsatisfiable;
4. otherwise explores the false child and then the true child;
5. uses the ordinary polynomial verifier on candidate complete models.

**Theorem 5.1 (search correctness).** Ignoring budget aborts, the procedure returns a satisfying model if and only if the input is satisfiable.

**Proof.** An empty residual CNF means that the assigned prefix satisfies every original clause, so every completion is a model; the returned candidate is explicitly verified. An empty clause certifies that no completion of the current prefix can satisfy the input. All other states are partitioned into false and true children. Induction on the remaining variables shows that a recursive call returns a model exactly when its residual has one. ∎

Hard limits on entered states and verifier calls make the implementation explicitly budgeted. With polynomial limits it is polynomial-time, but on exhaustion it raises `SearchBudgetExceeded` and returns no answer. As before, exactness on return does not imply universal polynomial-time completeness.

The self-test compared the search verdict and returned model with exhaustive enumeration on 50 random small CNFs and shuffled orders. It also checked witness-guided prefix extension on every satisfying random instance.

---

## 6. An explicit family where verifier-only path search is exponential

The following family shows that “there is a witness and every residual has a fast verifier” still does not guide a natural deterministic search to the correct path.

For \(k\geq1\), use variables \(x_1,\ldots,x_k,a,b\). For each \(i\), include

\[
\begin{aligned}
&(x_i\vee a\vee b),\\
&(x_i\vee a\vee\neg b),\\
&(x_i\vee\neg a\vee b),\\
&(x_i\vee\neg a\vee\neg b).
\end{aligned}
\]

Call the resulting formula \(H_k\). It has \(k+2\) variables and \(4k\) clauses.

### 6.1 Models

If every \(x_i=1\), all clauses are satisfied, regardless of \(a,b\).

If some \(x_i=0\), its four clauses become

\[
a\vee b,\qquad a\vee\neg b,\qquad \neg a\vee b,\qquad \neg a\vee\neg b.
\]

For each of the four assignments to \(a,b\), one of these clauses is false. Thus no model has any \(x_i=0\).

Therefore the models are exactly:

\[
x_1=\cdots=x_k=1,\qquad a,b\text{ arbitrary}.
\]

A witness is known to exist for every \(H_k\), and every complete assignment is verified in \(O(k)\) time.

### 6.2 Bad order: all \(x\)-variables first

Run the implemented false-first search in order

\[
x_1,\ldots,x_k,a,b.
\]

For any strict assignment to only the \(x\)-variables, no clause is yet empty: every remaining clause still contains \(a\) or \(b\). Consequently, search cannot reject a wrong \(x\)-prefix early.

For each of the \(2^k-1\) full \(x\)-assignments other than all-true, the search explores all four assignments to \(a,b\), and the verifier rejects each complete candidate. Only the all-true \(x\)-assignment succeeds immediately.

The exact counts for this implementation are:

\[
\text{verifier calls}=4(2^k-1)+1,
\]

and

\[
\text{states}=(2^{k+1}-1)+6(2^k-1)=8\cdot2^k-7.
\]

The six additional states per wrong \(x\)-assignment are two \(b\)-level states and four complete assignments; the \(x\)-level states themselves are included in the first term.

Thus the first witness is found only after exponentially many wrong candidates, even though the satisfying path exists and every candidate is checked in polynomial time.

### 6.3 A good order exposes the forced variables

Now use

\[
a,b,x_1,\ldots,x_k.
\]

The search first chooses \(a=b=0\). For each \(x_i\), the false branch makes \(x_i\vee a\vee b\) an empty residual clause and is pruned; the true branch survives. The search therefore follows a linear path.

For this implementation, the exact counts are

\[
\text{states}=2k+3,\qquad\text{verifier calls}=2.
\]

This good order does not make the bad-order lower bound disappear; it shows that structural choices matter. It also does not supply a universal order-selection theorem for arbitrary 3CNF.

### 6.4 Measured results

| \(k\) | Bad states | Bad verifier calls | Good states | Good verifier calls |
|---:|---:|---:|---:|---:|
| 1 | 9 | 5 | 5 | 2 |
| 4 | 121 | 61 | 11 | 2 |
| 8 | 2,041 | 1,021 | 19 | 2 |
| 10 | 8,185 | 4,093 | 23 | 2 |

All tested \(1\leq k\leq10\) matched the exact formulas above. A separate \(k=12\) run capped at 1,000 states stopped explicitly with `search-state budget exceeded`.

This is a lower bound for the specified verifier-only false-first algorithm, not for every possible 3SAT solver. The family is easy once its forcing structure or a good order is recognized.

---

## 7. Direct answers to the proposed witness extensions

| Available information | Does the next step become easy? | Reason |
|---|---|---|
| Actual full model of \(F\) | **Yes, for prefixes agreeing with it** | Read the next bit directly from the model. |
| Actual compatible witness for current prefix | **Yes** | The same witness certifies the child selected by its next bit. |
| Actual witness for a child prefix | **Yes, for the parent** | The same full assignment witnesses both. |
| Only a statement that the full problem has some witness | **No next bit follows** | Root satisfiability does not identify which child contains a model. |
| Only a statement that the current prefix has some witness | **No next bit follows** | At least one child is viable, but existence does not select it. |
| Full model plus an unrelated viable prefix | **Not in general** | The known model may be incompatible with the requested prefix. |
| Polynomial verifier for each residual | **Only after a candidate certificate is supplied** | Rejecting candidates does not locate the viable child or prove non-viability. |
| Polynomial-time residual decision procedure | **Yes** | Self-reduction chooses a viable child at each of \(n\) steps. |

The most concise summary is:

> If we actually possess a witness for a prefix, extending the prefix is trivial—but the witness already contains the complete satisfying assignment. If we merely know that a witness exists, finding its bits remains the search problem.

---

## 8. What a successful witness-only proof would need

A full ROBDD is unnecessary. It would suffice to construct one of the following:

1. **A polynomial live-child selector.** Given a satisfiable residual, identify a viable child in polynomial time.
2. **A polynomial witness finder on the SAT promise.** Given a formula guaranteed satisfiable, return an explicit model, with a proved polynomial running-time bound on all inputs if it is to yield a decision procedure.
3. **A polynomial reduction with an explicitly obtainable reduced witness.** Merely invoking NP-completeness or supplying a verifier is insufficient; the reduced certificate must actually be found.
4. **A structural property of 3SAT that makes one of the above possible.** Self-reducibility alone gives the recurrence but not a polynomial selection rule.

The new lower-bound family rules out the simplest fixed-order, false-first verifier search as a universal answer. It does not rule out propagation, learning, adaptive branching, algebraic methods, or an entirely different algorithm.

---

## 9. Reproduction

Run from the repository root:

```bash
python -B witness_only_20261227/witness_search.py
python -m py_compile witness_only_20261227/witness_search.py
```

Observed output includes:

```text
witness-only self-test: 50 random CNFs, search and actual-witness extension checked
Polynomially capped k=12 witness search: explicit abort (search-state budget exceeded).
```

The scaling run verified the exact bad- and good-order formulas for every \(1\leq k\leq10\). The script also passed syntax validation.

---

## 10. Bottom line

Dropping the complete ROBDD is the correct simplification if only one model is wanted. NP-completeness and 3SAT's structure provide residual instances, positive-certificate verifiers, and self-reduction. They do not provide a deterministic way to locate the witness from existence alone.

An actual witness makes every compatible prefix extension immediate, but then the satisfying assignment is already in hand. Without it, a general polynomial witness finder remains equivalent in power to a polynomial SAT decision procedure. The witness-only route avoids representation lower bounds, but the central search problem remains open—and the explicit family above shows that naive verifier-only path following can still be exponential.
