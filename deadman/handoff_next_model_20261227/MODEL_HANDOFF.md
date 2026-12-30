# Next-model hand-off: residual/prefix approach to P=NP

Date: 2026-12-27

## 0. Executive status

**P=NP remains unproved, and no universal polynomial-time 3SAT solver has been constructed.**

The project has produced useful exact machinery and several rigorous negative results:

- An exact residual-ROBDD prefix oracle is implemented and proved correct **after compilation**.
- Given any exact polynomial-time prefix oracle, witness extraction takes \(n\) child decisions after the initial SAT query.
- A uniform polynomial residual compiler would imply P=NP, but no such compiler has been found.
- The ordinary polynomial-time assignment verifier does not bound residual-compilation time or locate a witness.
- Universal narrow **original-primal-graph** elimination width is false.
- The previous numeric-order ROBDD constructor is unconditionally exponential on an explicit easy 3CNF family.
- A naive verifier-only, fixed-order witness search is exponential on another explicit satisfiable family.
- Exact residual counting would solve the search problem, but exact #SAT is #P-complete; existing count implementations either enumerate exponentially many assignments or operate on an already-built BDD.
- Valiant–Vazirani gives randomized isolation, not deterministic exact counting or a missing SAT/parity oracle.
- Boolean negation does not turn the ordinary verifier into a parity, uniqueness, SAT, or UNSAT decision oracle.
- Polynomial boundary enumeration applies only under a small-boundary assumption **and** polynomial exact candidate checking. It does not solve arbitrary 3SAT.

Treat these as the settled starting point. Do not restart from the claim that the existing repository already proves P=NP.

---

## 1. Working constraints and owner preferences

Workspace root:

```text
F:\TheOnePiece\workspace_backup\p-is-np-enhanced\deadman
```

For continued proof-attempt work:

1. **Create new folders and files only.** Do not edit prior source, proofs, reports, logs, or attempt folders, including every folder dated `20261227`.
2. Keep all work inside the workspace. Copy external attachments into a new workspace folder before reading them.
3. Do not use subagents unless the owner explicitly requests them.
4. The owner wants genuine constructive attempts, not only criticism. However, never convert a heuristic, conditional theorem, finite experiment, or verifier into a claim of universal polynomial time.
5. State explicitly whether each result is proved, disproved, measured, conditional, heuristic, or open.
6. Use `python -B` for scripts and set `sys.dont_write_bytecode = True` before repository imports. Avoid `py_compile` inside old directories under a strict no-new-files rule because it writes bytecode caches.
7. Lean was not on PATH. The previously working executable was:

   ```text
   C:\Users\AJAlk\.elan\bin\lean.exe
   ```

   In Git Bash it was invoked as `"/c/Users/AJAlk/.elan/bin/lean.exe"`.
8. No Valiant–Vazirani experiment has been run. Do not start one merely because it is mentioned here; the owner has not requested it.
9. Older hand-offs contain historical and sometimes overstated interpretations. Prefer the precise attempt reports listed below and the mathematical status in this document.

---

## 2. Central definitions

Let \(F\) be a 3CNF over \(x_1,\ldots,x_n\), and fix an order \(y_1,\ldots,y_n\). For a prefix \(p=(p_1,\ldots,p_k)\), define residual viability by

\[
V_F(p)\iff \exists a_{k+1},\ldots,a_n\;
F(p_1,\ldots,p_k,a_{k+1},\ldots,a_n)=1.
\]

The residual instance can be formed directly by adding unit clauses for the prefix or by substitution and simplification. It remains a CNF of width at most three; NP-completeness is not needed for this observation.

A completing suffix is a polynomial-size, polynomial-time-checkable certificate. Therefore every viable residual has the usual positive NP certificate verifier. This does **not** supply:

- a polynomial decision between viable and non-viable residuals;
- a way to find a completing suffix;
- a short general certificate of non-viability;
- a polynomial bound on the number of distinct residuals;
- a polynomial bound on constructing an exact residual diagram.

If “polynomial verifier” is instead being used to mean a certificate-free algorithm that always decides SAT and UNSAT, then it already means the desired polynomial SAT solver and cannot be used as an independent ingredient.

### Prefix descent theorem

Given exact answers to \(V_F(p)\), start at the empty prefix. At each level, choose the true child if viable and otherwise choose the false child. Induction preserves viability, and the final prefix is a model. This uses \(n\) child decisions after the initial root query.

The entire open problem is obtaining the exact decisions or an actual compatible witness in polynomial time.

---

## 3. Original repository proof: what is and is not established

Relevant original files:

- `proof/Quotient.lean`
- `proof/E1.lean`
- `proof/Consolidation.lean`
- `proof/Sweep.lean`
- `WHATS-PROVEN.md`
- `STATUS.md`
- `VERIFY.md`
- `analysis/MEASUREMENTS.md`

Earlier audit results:

- All four Lean files compiled under Lean 4.37.1.
- Consolidation/BDD tests passed 39/39.
- The Lean development establishes useful conditional lemmas: given sufficiently width-bounded schedule families and the required polynomial construction assumptions, polynomial SAT decision and related conclusions follow.
- These theorems do **not** prove that arbitrary 3CNF instances admit the required schedules, that a universal constructor finds them, or that all transient work is polynomial.

The universal width hypotheses commonly called E1/E8/E9 remain the missing mathematical content. A conditional theorem of the form “polynomial schedules imply polynomial SAT” is valid but does not establish the existence of those schedules.

### The flat-direction formulation is not a rescue

`proof/E1.lean` defines `liveCount` by filtering `allAssignments n`, a list of size \(2^n\). Its existence and descent lemmas do not provide a polynomial-time counter.

The file itself records a decisive problem for a universal fixed-polylog flatness statement: a verifier with one satisfying assignment can have `liveCount = 1` at a live prefix, forcing the width parameter \(q\) to grow at least like \(n\). Thus the fixed-\(k\) universal flat-direction reading is false. Do not revive it without a genuinely different formulation and proof.

### Width and runtime are not interchangeable

The exact elimination procedure is standard:

1. Choose a variable order.
2. Conjoin every factor containing the current variable.
3. Existentially project that variable.
4. Store the residual and continue.

Correctness of this procedure does not bound its runtime. Tables or BDDs can grow exponentially, and the conjunction **before projection** can be much larger than the stored residual.

The existing reported width/schedule metrics did not charge every transient conjunction. Any future runtime proof must include:

- maximum transient conjunction scope;
- all table rows or BDD `apply` pairs;
- unique-table and memoization allocations;
- canonicalization/reduction;
- projection;
- order selection and schedule construction;
- total time and memory, not merely final residual size.

### Implementation caveats kept separate from the mathematics

Separate earlier probes found that:

- forged orphan-false UNSAT traces could be accepted by existing table/residual trace verifiers;
- `solve_cnf` mishandled generator inputs.

These were deliberately not patched because the owner prohibited editing prior files. They are implementation issues, not the main P=NP obstruction. If the next task concerns software correctness, create a clean-room or new-folder implementation and tests rather than silently changing the old code.

The repository also contains secp256k1/RFC6979 work. No practical break of secp256k1, SHA-256, Bitcoin, or a real private key has been established, and that practical lane should not be confused with the P=NP proof status.

---

## 4. New attempt: exact prefix oracle and width counterexamples

Folder:

```text
proof_attempt_20261227
```

Files:

- `ATTEMPT.md` — full proofs and analysis.
- `prefix_oracle.py` — exact residual-ROBDD prefix oracle and witness descent.
- `width_counterexample.py` — structural width and transient-cost experiments.

### Established

The ROBDD implementation handles skipped levels, complement edges, shuffled orders, empty CNFs/clauses, UNSAT instances, and full prefixes. Correctness is mathematical; testing is supporting evidence.

Previously observed test result:

```text
prefix-oracle self-test: 100 random CNFs, all prefixes checked
```

Post-compilation queries and descent are polynomial in the input and diagram size. Compilation itself may be exponential.

### Universal raw primal width is false

For \(n\ge3\), define

\[
F_n=\bigwedge_{i<j<k}(x_i\lor x_j\lor x_k).
\]

It has \(\binom n3\) clauses and primal graph \(K_n\). Every original-variable elimination order has induced width exactly \(n-1\). Thus no universal polylogarithmic original-primal-width theorem is possible.

The formula is nevertheless easy: its models are exactly assignments with at most two false variables. Under numeric order its reachable ROBDD has exactly \(3n-6\) nonterminal nodes for tested \(4\le n\le16\), with a proof of the linear state structure in `ATTEMPT.md`.

Therefore:

\[
\text{large primal width}\not\Rightarrow\text{large semantic residuals}.
\]

Conversely, a small final residual does not prove polynomial intermediate construction cost.

### Transient-cost measurement

For the existing table solver on this family, instrumentation showed reported width 3 and zero post-projection widths while transient conjunction arity reached \(n\). At \(n=12\):

- 220 clauses;
- schedule cost 20;
- transient arity 12;
- 638,592 conjunction-loop iterations.

The old schedule metric therefore does not bound actual work.

---

## 5. New attempt: verifier-guided residual compilation

Folder:

```text
poly_residual_20261227
```

Files:

- `ATTEMPT.md`
- `verifier_guided.py`
- `fixed_order_lower_bound.py`
- `verifier_scaling.py`

### Exact partial compiler

`verifier_guided.py` implements a generic exact Shannon compiler using syntactic residual-CNF memoization and unique nodes. It has hard limits on states, allocated nodes, and verifier calls.

Contract:

- If it returns a diagram, the diagram is exact.
- If a limit is exhausted, it raises `CompilationBudgetExceeded` and returns no purported solution.

With polynomially bounded budgets it is an explicitly polynomial-time **partial** compiler. Adaptive fallback tries polynomially many supplied variable orders, including numeric and clause-grouped orders. A returned result remains exact, but all candidates may abort. This is not a universal solver.

### Verifier-call count is not a useful global bound

Because complete-assignment residual keys collapse to true or false, this implementation uses at most two leaf verifier calls even while entering exponentially many recursive states. Fast verification at leaves therefore says almost nothing about total compilation cost.

### Fixed-order exponential lower bound

Define

\[
G_k=\bigwedge_{i=1}^k(x_i\lor y_i\lor z_i).
\]

Under numeric order

\[
x_1,\ldots,x_k,y_1,\ldots,y_k,z_1,\ldots,z_k,
\]

each assignment to the \(x\)-block leaves

\[
R_S=\bigwedge_{i\in S}(y_i\lor z_i).
\]

These \(2^k\) residual functions are pairwise distinct. Hence every explicit ROBDD in that order needs at least

\[
2^k-1=2^{n/3}-1
\]

reachable nonterminal nodes. Complement edges do not evade the bound because no two of these residuals are complementary.

This unconditionally disproves worst-case polynomiality of the previous default/numeric-order explicit ROBDD construction.

However, the grouped order

\[
x_1,y_1,z_1,\ldots,x_k,y_k,z_k
\]

has exactly \(3k\) nonterminal nodes. **No all-variable-order lower bound is claimed.** Adaptive orders and other representations remain logically open.

Previously observed validation:

- 50 random CNFs checked at every assignment;
- explicit bounded abort verified;
- at \(k=12\), bad order had 32,766 reachable nodes versus 36 grouped nodes;
- at \(k=8\), the Shannon compiler entered 6,135 bad-order states versus 151 good-order states, with two verifier calls in either case;
- a capped \(k=10\) bad-order run aborted, after which grouped fallback returned the exact 30-node diagram.

---

## 6. New attempt: witness-only search

Folder:

```text
witness_only_20261227
```

Files:

- `ATTEMPT.md`
- `witness_search.py`

### Existence is not possession

An actual compatible witness makes prefix extension immediate: read its next bit and retain the same witness. But then the full satisfying assignment is already in hand.

Merely knowing that a witness exists does not identify either child. A known model of the original formula also need not help with an unrelated viable prefix, because it may be incompatible with that prefix.

Example:

\[
F=x\lor y,\qquad a=(x=1,y=0).
\]

The prefix \(x=0\) is viable via \((0,1)\), but the known model \(a\) does not locate that completion.

A total polynomial `FindModel` algorithm is equivalent to polynomial 3SAT decision:

- search gives decision directly;
- decision gives search by self-reduction over \(n\) residual queries.

Thus restricting attention to one live path is legitimate and avoids explicit-ROBDD output lower bounds, but is not automatically easier in worst-case complexity.

### Implemented search and its limitation

`witness_search.py` implements exact residual-restriction DFS, explicit candidate verification, and hard budgets. It returns exact results on success and aborts explicitly on budget exhaustion.

Previously observed checks:

- 50 random CNFs checked against exhaustive enumeration;
- actual-witness prefix extension checked;
- a capped \(k=12\) run aborted explicitly.

### Naive fixed-order search lower bound

For each \(x_i\), include four clauses:

\[
(x_i\lor a\lor b),\quad(x_i\lor a\lor\neg b),\quad
(x_i\lor\neg a\lor b),\quad(x_i\lor\neg a\lor\neg b).
\]

Call the result \(H_k\). Its models are exactly

\[
x_1=\cdots=x_k=1,\qquad a,b\text{ arbitrary}.
\]

Under false-first DFS in order \(x_1,\ldots,x_k,a,b\), no wrong strict \(x\)-prefix creates an empty clause, so pruning occurs only after assigning \(a,b\). Exact counts are

\[
\text{states}=8\cdot2^k-7,
\qquad
\text{verifier calls}=4(2^k-1)+1.
\]

Under \(a,b,x_1,\ldots,x_k\), the same algorithm uses only \(2k+3\) states and two verifier calls.

This bounds only that specified naive algorithm. It does not rule out propagation, learning, adaptive branching, algebraic methods, or unrelated SAT algorithms.

---

## 7. Negation, counting, and boundary variables

Folder:

```text
negation_counting_review_20261227
```

Files:

- `That doesn't follow.txt` — copied owner-supplied discussion.
- `counting_probe.py` — exact residual counts on already-built ROBDDs.

### Negation does not interchange SAT and UNSAT

For a formula \(G\),

\[
SAT(\neg G)\iff \exists x\,\neg G(x)\iff \neg TAUT(G),
\]

whereas

\[
UNSAT(G)\iff \forall x\,\neg G(x).
\]

The supplied Gemini discussion is correct on this central point. Contingent formulas can make both \(SAT(G)\) and \(SAT(\neg G)\) true.

Useful qualifications:

- Negation determines a unique Boolean function, not a unique 3CNF encoding.
- Exact Tseitin count duality requires care with auxiliary variables: use the same variable set, witness-unique auxiliaries, or projected counting.
- The complexity of NON-TAUTOLOGY depends on input representation.

Counting obeys

\[
\#SAT(\neg G)=2^n-\#SAT(G)
\]

on the same \(n\)-variable assignment space. Consequently, \(\neg G\) has one solution exactly when \(G\) has \(2^n-1\), not when \(G\) has one. For \(n\ge1\), the two counts have the same parity modulo two, but negation still does not compute that parity.

Complementing the yes/no answer of an already available UNSAT decider is valid, but that decider already supplies SAT decision. Replacing a constrained formula by its Boolean negation does not.

### Exact counts would guide descent

For residual count \(C_F(p)\),

\[
V_F(p)\iff C_F(p)>0,
\qquad
C_F(p)=C_F(p0)+C_F(p1).
\]

An exact polynomial residual counter would therefore give both SAT decision and a model in \(n\) adaptive choices. But exact #SAT is #P-complete, so this is a stronger missing mechanism, not a shortcut supplied by the verifier.

`counting_probe.py` previously checked 100 random CNFs exhaustively: every residual count, child partition, negation-count identity, and count-guided witness matched enumeration; 29 satisfiable instances returned verified models. These are small-instance checks of code that operates **after BDD construction**, not evidence of polynomial general counting.

Existing Boolean `exists_relation` eliminates a variable with OR. That preserves viability but deliberately discards multiplicities. Weighted counts are required for original #SAT, not for viability alone.

### Boundary count relationships

Let:

- \(b\) = number of boundary bits;
- \(r\) = number of internal bits;
- \(U\) = number of projected boundary solutions;
- \(M\) = number of full solutions.

Then

\[
U\le 2^b,
\qquad
U\le M\le 2^rU.
\]

\(M=1\) implies \(U=1\), but not conversely. For example, \(F(x,w)=x\) has one projected \(x\)-solution and \(2^r\) full solutions when \(w\) has \(r\) bits.

### When boundary enumeration is polynomial

If

\[
b\le c\log_2N,
\]

then \(2^b\le N^c\). Full enumeration is polynomial **provided** each candidate can be evaluated exactly in polynomial time.

This has two distinct cases:

1. **Already compiled residual over only the boundary variables:** yes, enumeration gives exact residual SAT, counting, and witness extraction.
2. **Boundary assignment with existential internal variables still unresolved:** no, not from enumeration alone. Deciding whether an internal completion exists remains residual SAT.

Arbitrary 3SAT has no established universal logarithmic-boundary construction; \(b\) can be \(\Theta(n)\). A universal constructive logarithmic-boundary scheme with polynomial candidate checking and polynomial total compilation would indeed imply P=NP, but that is the missing theorem.

Literal \(O(\log N)\) **assignment enumeration** is much stronger than polynomial enumeration: with \(2^b\) assignments it requires roughly \(b\le\log_2\log_2N+O(1)\), not merely \(b=O(\log N)\).

---

## 8. Valiant–Vazirani status

Folder:

```text
vv_counting_review_20261227
```

File:

- `The Valiant–Vazirani.txt` — copied owner-supplied text.

No new VV implementation or experiment has been created.

For solution set \(S\) and \(k\) random affine GF(2) constraints,

\[
\mathbb E|S_k|=|S|/2^k.
\]

At an appropriate scale, pairwise independence gives inverse-polynomial isolation probability per random scale/trial; repetition amplifies it. This supports randomized isolation reductions.

It does not supply deterministic exact counting:

- hashed counts are themselves counting problems;
- a parity or unique-solution answer requires the corresponding oracle or solver;
- approximate hashing estimates do not reliably distinguish zero from one;
- the ordinary polynomial assignment verifier is not a parity-SAT oracle;
- negating \(F\land H\), or changing hash bits, does not obtain the missing count or uniqueness answer.

If a general polynomial solver for the constrained formulas existed, it could already solve the original SAT instance directly. VV therefore does not remove the central bottleneck for this project.

The external discussion has not been independently source-audited. Rely on self-contained proofs and standard definitions, and verify any precise probability constants before using them in a formal argument.

---

## 9. Compact claims ledger

| Proposed shortcut | Current status |
|---|---|
| Correct prefix oracle gives witness descent | **Proved**, after exact oracle access |
| Existing ROBDD gives exact prefix answers | **Proved and tested**, after potentially exponential compilation |
| Polynomial assignment verifier bounds ROBDD construction | **False for the fixed bad order**, by \(G_k\) |
| Every residual has a positive NP certificate verifier | **Yes** |
| That verifier decides non-viability or finds a certificate | **No known consequence** |
| Universal narrow original-primal elimination order exists | **Disproved by \(F_n\)** |
| High primal width implies semantic hardness or large ROBDD | **Disproved by \(F_n\)** |
| Small final residual proves polynomial construction | **False without transient-cost bounds** |
| Previous numeric-order explicit ROBDD constructor is universal polynomial time | **Disproved by \(G_k\)** |
| \(G_k\) proves every variable order is exponential | **Not claimed; grouped order is linear** |
| One-witness search avoids all complexity obstacles | **No; total polynomial search is equivalent to decision** |
| Actual compatible witness makes the next prefix bit easy | **Yes, but the full model is then already known** |
| Full model helps every viable prefix | **False** |
| Naive false-first verifier-only search is universally polynomial | **Disproved by \(H_k\)** |
| Exact residual counts would solve residual search | **Yes, but exact #SAT is the harder missing mechanism** |
| Boolean inversion supplies parity/uniqueness/SAT decision | **No** |
| VV supplies deterministic exact counts in \(O(\log N)\) enumeration | **No** |
| Small-boundary enumeration solves arbitrary 3SAT | **Only conditionally; not established generally** |
| Universal polynomial residual compilation implies P=NP | **Proved conditionally** |
| Universal polynomial residual compilation has been achieved | **No** |
| P=NP has been proved | **No** |

---

## 10. Best directions for the next model

### Priority A: make the logarithmic-boundary claim fully precise

This was the latest live line of inquiry. Start with a theorem schema rather than another broad implementation:

> For every 3CNF and every residual needed by the algorithm, construct in polynomial time an exact residual over \(O(\log N)\) interface variables, with polynomial-time evaluation of each complete interface assignment and polynomial witness recovery.

Then separately attack or refute:

1. existence of the small interface;
2. efficient discovery of the interface/order;
3. exact residual compilation cost;
4. treatment of existential internal variables;
5. transfer of prefixes and witnesses back to the original instance.

Do not hide condition (4). If candidate checking still invokes general SAT, the argument is circular.

A counterexample to any universal version is valuable. A proof limited to structured families is also useful if labeled accordingly.

### Priority B: witness-only live-child selection

A full ROBDD is unnecessary. It would suffice to find one of:

- a polynomial selector for a viable child of a satisfiable residual;
- a total polynomial witness finder on arbitrary 3CNF;
- a constructive reduction whose reduced witness is actually found, not merely known to exist.

Any general solution is equivalent in power to polynomial SAT decision. The fixed-order \(H_k\) result rules out only the simplest false-first route, so adaptive propagation or algebraic structure remains available for investigation.

### Priority C: adaptive residual representations

The \(G_k\) lower bound is order-specific. An adaptive-order theorem or a non-ROBDD representation is not excluded. Any proposed representation must support exact viability and polynomial witness recovery, and its constructor must account for all intermediate work.

Before investing heavily in a universal explicit-ROBDD theorem, check the research literature for known representation lower bounds. Do not claim an all-order lower bound from the current experiments.

### Deprioritize unless a new ingredient appears

- deriving polynomial compilation solely from the ordinary verifier;
- deriving witness bits solely from the existence of a witness;
- obtaining exact counts from Boolean negation;
- using VV without a new SAT/parity/counting mechanism;
- inferring worst-case polynomial time from random-3CNF measurements;
- inferring hardness from large primal width alone.

---

## 11. Reproduction map

These checks were previously run successfully. They do not need to be repeated merely to resume analysis. Run from the workspace root if a fresh verification is needed.

### Prefix oracle and width counterexamples

```bash
python -B proof_attempt_20261227/prefix_oracle.py
python -B proof_attempt_20261227/width_counterexample.py
```

### Verifier-guided compiler and fixed-order bound

```bash
python -B poly_residual_20261227/verifier_guided.py
python -B poly_residual_20261227/fixed_order_lower_bound.py
python -B poly_residual_20261227/verifier_scaling.py
```

### Witness-only search

```bash
python -B witness_only_20261227/witness_search.py
```

### Residual counting

```bash
python -B negation_counting_review_20261227/counting_probe.py
```

### Original Lean development

Previously compiled with Lean 4.37.1 using the executable path in Section 1. Compile only if the formal files themselves are being rechecked; no new proof of the universal width hypothesis resulted from those compilations.

### Primary reading order

1. This hand-off.
2. `proof_attempt_20261227/ATTEMPT.md`.
3. `poly_residual_20261227/ATTEMPT.md`.
4. `witness_only_20261227/ATTEMPT.md`.
5. `WHATS-PROVEN.md` for the original claim ledger, while applying the corrections above.
6. The source scripts only when an implementation detail matters.

---

## 12. Bottom line for the next model

The productive simplification has been to separate three questions:

1. **Exactness:** residual ROBDDs and prefix descent are correct.
2. **Search:** one witness is enough, but finding it remains equivalent to SAT decision in polynomial-time power.
3. **Cost:** no universal polynomial compiler, order selector, live-child selector, counter, or small-boundary construction has been supplied.

The next contribution should add a genuinely new theorem or counterexample about one of those missing mechanisms. Do not repackage the polynomial verifier, NP-completeness, self-reducibility, negation, VV, or finite measurements as though any already closes the gap.
