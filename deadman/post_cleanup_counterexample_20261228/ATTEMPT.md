# Post-cleanup solver: pigeonhole counterexample and complexity status

## Verdict

**A counterexample to universal completeness has been found.**

The exact-3CNF encoding of the five-pigeon/four-hole pigeonhole principle is UNSAT, but the implemented adaptive greedy post-cleanup solver returns **ABORTED** after 50 accepted eliminations. At that point, none of the 15 remaining variables can be eliminated while retaining at most seven new clauses, even after RUP and width-3 resolution cleanup.

This is **not a false UNSAT verdict** and does not contradict the solver's soundness argument. `ABORTED` means that the construction failed to continue. It proves that this deterministic algorithm is incomplete, so it cannot currently support a universal polynomial-time 3SAT algorithm or a proof of P=NP.

The same implementation is nevertheless a **polynomial-time sound partial solver**: its SAT and UNSAT verdicts are certified, its aborts are explicit, and its fixed-budget computation is polynomial in the input size even when it aborts.

## Exact procedure tested

The tested implementation is `counterexample_search.py`. For current residual `F` and original variable count `N`, it does the following:

1. Apply RUP over all current residual clauses.
2. For each remaining variable, perform exact Davis–Putnam existential elimination, including tautology removal, deduplication, and subsumption.
3. Apply RUP to each candidate residual and accept candidates satisfying:
   - `new = |cleaned_after \ current_before_elimination| <= 7`;
   - `total_after <= 7N`.
4. If no candidate qualifies, apply combined RUP/width-3 preprocessing to the current residual and repeat the candidate test.
5. If still none qualifies, apply combined RUP/width-3 cleanup **after each candidate elimination** and test the same two bounds again.
6. If several candidates qualify, choose the least tuple `(new, total, width, target)`.
7. If no candidate qualifies, return `ABORTED`.
8. If elimination completes, return UNSAT for an empty-clause residual; otherwise lift a model backward through the exact elimination history and verify it against the original formula.

Thus the result below refutes the completeness of this **adaptive greedy construction**. It does not show that every possible elimination schedule or every stronger transformation must fail.

## Counterexample family

For `PHP(h+1,h)`, introduce a primary Boolean variable `x(p,hole)` for each pigeon `p` and hole. The clauses say:

- every pigeon chooses at least one hole;
- for each hole, no two distinct pigeons both choose that hole.

A satisfying assignment would let each pigeon select one of its true holes, with pairwise clauses forcing all five selected holes to be distinct. Four holes cannot accommodate five pigeons, so `PHP(5,4)` is UNSAT by the pigeonhole principle.

The generator uses only exact-width-3 clauses:

- A binary clause `(a OR b)` is encoded equivalently as
  `(a OR b OR w) AND (a OR b OR NOT w)`.
- A long positive at-least-one clause is encoded by the standard satisfiability-preserving 3CNF chain with fresh auxiliary variables.

For five pigeons and four holes, this gives:

- 20 primary pigeon/hole variables;
- 5 auxiliary variables and 10 clauses for the five four-literal at-least-one constraints;
- 40 auxiliary variables and 80 clauses for the `4 * choose(5,2) = 40` binary pairwise constraints;
- **65 variables and 90 exact-3CNF clauses in total**.

## Measured results

| Pigeonhole instance | Variables | Exact-3CNF clauses | Ground truth | Solver result |
|---|---:|---:|---|---|
| 3 pigeons, 2 holes | 15 | 18 | UNSAT | UNSAT |
| 4 pigeons, 3 holes | 30 | 40 | UNSAT | UNSAT |
| 5 pigeons, 4 holes | 65 | 90 | UNSAT | **ABORTED** |

For the aborting run:

- accepted eliminations before abort: **50**;
- maximum retained new clauses on an accepted step: **4**;
- maximum retained total clauses on an accepted step: **90**;
- maximum retained residual width: **6**;
- remaining variables at abort: **15**;
- abort residual: **40 clauses over those 15 variables**, maximum width **6**.

All 50 accepted steps respected the seven-new bound. The failure occurs when no further step can do so.

## Exhaustive check at the abort state

`php_abort_analysis.py` independently reloads the saved abort residual and evaluates **every remaining variable** as the next elimination target. Its assertion that no target qualifies passed on rerun.

| Candidate measurement | Minimum over all 15 targets | Maximum | Qualifying targets |
|---|---:|---:|---:|
| Raw retained new clauses | 14 | 15 | 0 |
| New after RUP cleanup | 14 | 15 | 0 |
| New after combined RUP/width-3 cleanup | 14 | 15 | 0 |

Additional observations:

- RUP removed **zero** clauses from every raw candidate at this state.
- Combined cleanup removed **zero** additional clauses from every candidate.
- Candidate totals were only **46–47 clauses**, below `7N = 455`; the **seven-new** condition is the immediate obstruction, not the `7N` total condition.
- The minimum possible next-step growth is **14**, strictly greater than seven.

Therefore the abort is not caused by merely choosing the wrong variable at the final state: every one-step continuation from that residual fails. Earlier greedy choices could still have led to a different residual, which is why this is not a claim about all schedules.

## Soundness remains intact

The constituent transformations support the following soundness argument:

1. **RUP cleanup.** If unit propagation refutes `(F \ {C}) AND NOT C`, then the other clauses entail `C`. Removing `C` preserves the model set.
2. **Width-3 cleanup.** Every resolution derivation is checked. Deriving `C`, or a stronger clause that subsumes `C`, from the other clauses proves that `C` is redundant; removing it preserves the model set.
3. **Exact elimination.** Davis–Putnam resolution replaces `F` by an equisatisfiable residual representing existential quantification of the eliminated variable.
4. **Model lifting.** Reversing the elimination history extends a final residual model to a model of the original formula. The implementation explicitly verifies that original assignment.
5. **UNSAT.** An empty clause after a chain of model-preserving cleanups and satisfiability-preserving eliminations certifies that the original formula is UNSAT.

The pigeonhole run returned neither SAT nor UNSAT, so it supplies no counterexample to these implications. It instead demonstrates that certified local cleanup and exact elimination do not always find a permitted continuation.

## Polynomial runtime of the implemented partial procedure

Let `N` be the number of declared variables and let the input size include the initial `M` exact-3CNF clauses. For the fixed implementation tested here:

- At most **N eliminations can be accepted**, because every accepted step removes one variable from the remaining set. Aborting sooner only reduces this count.
- Each iteration tests **O(N)** candidates in each of constantly many candidate passes.
- Every accepted residual has at most **7N clauses**. Before the first acceptance, the current size is bounded by the input size.
- Eliminating one variable from a residual with `m` clauses considers at most `p*q <= m^2` positive/negative resolution pairs. A raw candidate therefore contains **O(m^2)** clauses, each of width at most `N`. Deduplication and subsumption are polynomial in that candidate size.
- A RUP check is polynomial. Repeated RUP cleanup terminates because every successful iteration removes a clause.
- Width-3 closure uses fixed width and an explicit **20,000-derivation budget**. Candidate generation, certificate checking, and the cleanup loop consequently add only polynomial factors in the current candidate size; each successful cleanup also removes a clause.
- Reverse lifting performs at most two value checks per eliminated variable and a final polynomial original-formula verification.

Hence every execution of this fixed-budget implementation—SAT, UNSAT, or ABORTED—runs in time polynomial in the input size. The **7N** clause bound applies to retained residuals after accepted steps, not to transient raw candidates or the stored elimination history; those can be larger but remain polynomially bounded.

This proves a **sound polynomial-time partial algorithm**, not a polynomial-time decision procedure for all of 3SAT. A complete solver would have to return SAT or UNSAT on `PHP(5,4)`, whereas this one aborts.

## Consequences and limits

### Established

- The implemented adaptive greedy seven-new/7N post-cleanup solver is incomplete.
- The seven-new invariant is not universally guaranteed by RUP plus width-3 resolution cleanup.
- Returned SAT/UNSAT verdicts retain their mathematical soundness justification.
- The fixed-budget implementation is polynomial-time even on its abort path.
- The earlier successful 12-variable SAT run remains a valid instance-specific success, not evidence of universal completeness.

### Not established

- No false SAT or false UNSAT verdict was observed in this counterexample.
- The abort does not prove that no alternative elimination order could solve this instance.
- It does not refute stronger cleanup, width-4 resolution, non-greedy scheduling, or all conceivable residual constructions.
- It does not prove P unequal to NP; it only defeats this attempted route to P=NP.

## Reproduction

From the `deadman` workspace root:

```bash
python -B post_cleanup_counterexample_20261228/php_search.py
python -B post_cleanup_counterexample_20261228/php_abort_analysis.py
```

The first command regenerates `counterexample.json` and stops at the aborting pigeonhole instance. The second exhaustively checks all 15 next-step candidates, asserts that none qualifies, and regenerates `abort_analysis.json`.

**Final status: sound and polynomial as implemented, but incomplete; the universal P=NP claim remains unproved.**
