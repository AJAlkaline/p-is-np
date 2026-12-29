# Global-model-certified symbolic merging

## A valid seven-clause merge certificate—and why its current form is circular for SAT solving

**Status: this is not a proof of P=NP.** The experiment implements a constructive global-extendibility certificate for the exact over-7 rule. Every certified merge preserved a full current-residual model and met the clause cap. However, the certificate is itself an explicit satisfying assignment of the current residual. Supplying it already solves SAT, and it cannot exist for UNSAT instances. The construction therefore validates merge mechanics but does not supply a universal polynomial solver.

All files in this directory are new. No prior project file was edited.

---

## 1. Certificate definition

For a current residual \(R\), a global-extendibility certificate is an explicit assignment \(a\) over the current variables such that

\[
R(a)=1.
\]

The ordinary polynomial CNF verifier checks this certificate.

For an over-7 locally satisfiable block:

1. Restrict \(a\) to the block variables.
2. Merge variables according to equality or opposition in \(a\).
3. Rewrite the full residual through the parity map.
4. Transport \(a\) through the same map.
5. Verify that the transported assignment satisfies the merged residual.
6. Verify that the new incident block has at most seven clauses.

Because the transported full model survives, the merge cannot destroy the last global model.

No Boolean bits are guessed. Variables remain symbolic representatives.

---

## 2. Model transport and lifting

Suppose the merge map assigns each current variable \(v\) to representative \(r_v\) with parity \(p_v\):

\[
v=r_v\oplus p_v.
\]

Given a current model \(a\), define the transported model \(b\) by

\[
b(r_v)=a(v)\oplus p_v.
\]

The merge classes are constructed from \(a\), so variables mapped to the same representative agree on the required transported value. Consistency is explicitly checked.

The algorithm then verifies

\[
R'(b)=1,
\]

where \(R'\) is the rewritten residual.

Cumulative parity maps are retained. At the end, the final current model is expanded back through every representative and polarity and verified against the original CNF.

This is a constructive one-solution preservation proof; it does not require preserving all models.

---

## 3. Modified exact rule

The trigger remains unchanged:

- At most seven incident clauses: continue.
- More than seven: perform an exact local test.
- Local UNSAT: return UNSAT.
- Local SAT: require a full current-residual model certificate before merging.
- After merging: require at most seven incident clauses.

If local SAT is established but no global certificate is available, the algorithm returns **INCONCLUSIVE**, not UNSAT and not an unverified SAT verdict.

Every merge performed by this algorithm is therefore model-preserving. Consequently, local UNSAT cannot occur after a certified merge: a surviving full model would restrict to a local model.

---

## 4. Test-only model source

For SAT instances, the initial global model was supplied by exhaustive enumeration of small instances.

This is deliberately labeled a **test-only oracle**. It is not part of a proposed polynomial algorithm.

For UNSAT instances, no initial model exists. The algorithm can still return UNSAT when:

- an exact over-7 local block is UNSAT before any merge; or
- no merge is needed and exact final evaluation returns UNSAT.

Otherwise it returns INCONCLUSIVE.

---

## 5. Unique-model exact-3CNF

The original six-variable formula has one model.

With that model supplied as the initial certificate:

- one over-7 trigger occurred;
- one certified symbolic merge occurred;
- the transported model satisfied the merged residual;
- the post-merge block contained one clause;
- the final residual contained one clause;
- the lifted model satisfied the original formula;
- result: **SAT**, with zero bit guesses.

Previously, the unguided one-local-model merge produced a two-clause UNSAT residual and a false UNSAT verdict. Using the actual global model to choose the merge repaired that specific information loss.

This does not make the result algorithmically independent: the unique model was already supplied to the constructor.

---

## 6. Odd parity triangle

The original exact-3CNF is UNSAT.

At the first over-7 boundary variable:

- the exact local block was SAT;
- no global current-residual model certificate could exist;
- no merge was performed;
- result: **INCONCLUSIVE**.

This exposes the complementary UNSAT gap. A model certificate can preserve SAT witnesses but cannot certify that an UNSAT instance has no witness.

---

## 7. Random exact-3CNF results

The deterministic test used the same 200-instance distribution: 4–7 variables, with exhaustive original ground truth. There were 195 SAT instances and five UNSAT instances.

| Measurement | Count |
|---|---:|
| SAT returned with verified lifted model | 195 |
| UNSAT returned | 2 |
| INCONCLUSIVE | 3 |
| ABORTED | 0 |
| False SAT | 0 |
| False UNSAT | 0 |
| Certified symbolic merges | 133 |
| Certificate checks | 461 |
| Runs with every post-merge block within seven clauses | 200 |
| Boolean-bit guesses | 0 |

The 461 certificate checks comprise two checks per certified merge—one before and one after rewriting—plus one final check for each of the 195 SAT instances:

\[
2(133)+195=461.
\]

All certificate-transport and model-lifting assertions passed.

The three inconclusive instances were UNSAT originals whose locally SAT over-7 blocks would have required consolidation without a global model certificate. The other two UNSAT instances were certified through exact local/final contradiction.

---

## 8. Why this is circular as a universal SAT algorithm

For a SAT residual, the requested certificate is a satisfying assignment. A polynomial algorithm that could generate it on demand would already be a polynomial witness finder.

For an UNSAT residual, no such certificate exists. Model-guided merging therefore cannot be used to compress every locally SAT over-7 block of an UNSAT formula, even when the formula has no global model.

Thus the model certificate has the following status:

- **Verification:** polynomial and straightforward.
- **Use after a model is known:** valid residual compression with witness preservation.
- **Generation for arbitrary SAT residuals:** the original search problem.
- **Use on arbitrary UNSAT residuals:** unavailable.

A non-circular construction would need a different polynomially verifiable extendibility certificate that does not already supply a full satisfying assignment, together with a polynomial generator for that certificate.

Forced-equivalence proofs are one non-circular alternative, but earlier tests showed that they do not always achieve the seven-clause cap.

---

## 9. What the experiment does establish

| Claim | Status |
|---|---|
| A full current-residual model can guide a one-solution-preserving merge | **Proved and tested** |
| The transported model can be checked after every merge | **Implemented; all checks passed** |
| The tested certified merges met the seven-clause cap | **200/200 runs** |
| No Boolean-bit guesses are needed | **Verified** |
| Supplying global models is a polynomial general subroutine | **No; exhaustive test oracle only** |
| Model certificates can handle arbitrary UNSAT residuals | **No** |
| The certified construction proves P=NP | **No** |
| No other non-model certificate could work | **Not claimed** |

---

## 10. Reproduction

Run from the workspace root:

```bash
python -B certified_merge_20261228/certified_merge.py
```

The deterministic test checks:

- the unique-model exact-3CNF;
- the odd parity exact-3CNF;
- 200 random exact-3CNFs against exhaustive ground truth;
- current-residual certificate verification before and after each merge;
- model transport through parity mappings;
- seven-clause post-merge caps;
- final model lifting and original-formula verification;
- explicit inconclusive behavior when no certificate exists;
- zero Boolean-bit guesses.

Headline output:

```text
SAT returned and verified: 195
UNSAT returned: 2
INCONCLUSIVE: 3
false SAT: 0
false UNSAT: 0
certified merges: 133
certificate checks: 461
all post-merge blocks within 7: 200
bit guesses: 0
```

---

## 11. Bottom line

A global model certificate makes symbolic consolidation valid and repairs the observed loss of SAT witnesses. But it assumes the desired witness is already available and says nothing general about UNSAT instances.

The remaining research question is therefore sharper: find a non-circular, polynomial-time extendibility certificate that supports seven-clause consolidation without explicitly solving the current residual, or prove that no such certificate family exists under the required representation.
