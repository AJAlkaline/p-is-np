# Symbolic consolidation with an exact final residual

## No Boolean-bit guesses, aggressive intermediate merging, and global UNSAT at the end

**Status: this is not a proof of P=NP.** The experiment implements the proposed variant with no guessed Boolean values. Variables remain symbolic parity representatives until the final residual. Forced-equivalence merging remains exact and decides every tested instance. Aggressive intermediate merging often destroys all models before the final residual; an exact final UNSAT then cannot distinguish genuine original UNSAT from earlier information loss and must return inconclusive.

All files in this directory are new. No prior project file was edited.

---

## 1. The proposed variant

The tested construction is:

1. Process residual boundary variables in input order.
2. Do not assign guessed Boolean values to underdetermined variables.
3. At every intermediate residual, consolidate variables using parity-aware merging.
4. Do not consolidate the final residual again.
5. Decide the final residual exactly.
6. Lift a final model through the accumulated parity mappings and verify it against the original CNF.

Two merging modes are compared:

- **safe:** merge only equivalences holding in every local model, hence forced by the local block and the full residual;
- **aggressive:** merge according to one local model, retaining representatives symbolically but recording each merge as an unforced assumption.

No operation in either mode guesses a Boolean bit.

---

## 2. Why an aggressive symbolic merge is still an assumption

An aggressive merge can impose

\[
u\leftrightarrow v
\quad\text{or}\quad
u\leftrightarrow\neg v
\]

because the relation holds in one local model. No Boolean constant is assigned, but the relation restricts the model set just as a guess can.

If the relation is not entailed, later residuals describe only the remaining restricted models. The original last model may have been removed.

Consequently, “no guessed bits” does not imply “no guessed constraints.”

---

## 3. Exact final-residual decision table

After the final unconsolidated residual is decided exactly:

| Final residual and history | Sound verdict for the original CNF |
|---|---|
| SAT, with a model that lifts and verifies | **SAT** |
| SAT, but no final model lifts | **INCONCLUSIVE** |
| UNSAT, with only forced-equivalence merges | **UNSAT** |
| UNSAT, with one or more unforced aggressive merges | **INCONCLUSIVE** |

The final exact step detects global UNSAT **of the transformed residual**. After lossy intermediate merges, that is not necessarily global UNSAT of the original formula.

If final UNSAT were always reported as original UNSAT, satisfiable instances could be falsely rejected. Undoing or reconsidering earlier merges would reintroduce backtracking; retaining all alternatives would reintroduce a symbolic frontier.

---

## 4. Unique-model exact-3CNF

The six-variable formula has exactly one original model.

### Forced-equivalence-only pipeline

- No forced merges were found.
- The final residual retained 19 clauses over six variables.
- Exact final evaluation found one model.
- The model lifted and verified.
- Result: **SAT**, with zero bit guesses.

### Aggressive pipeline

- Five unforced merges occurred.
- The final residual had two clauses over one representative.
- Exact final evaluation found it UNSAT.
- Result: **INCONCLUSIVE**, with zero bit guesses.

Thus the final global check successfully exposed that no model survived. It could not tell whether the original formula was UNSAT or whether an intermediate merge caused the loss. Here the original was SAT.

Returning UNSAT would have been false.

---

## 5. Odd parity triangle

The original exact-3CNF is UNSAT.

### Forced-equivalence-only pipeline

- Two forced merges occurred.
- The final residual was UNSAT.
- Result: **UNSAT**, with zero unforced merges and zero bit guesses.

### Aggressive pipeline

- Six unforced merges occurred.
- The final residual was UNSAT.
- Result: **INCONCLUSIVE**, despite the original actually being UNSAT.

This is the unavoidable limitation of the conservative contract: after unforced merging, final UNSAT does not certify which side caused the contradiction.

---

## 6. Random exact-3CNF results

The deterministic test ran 200 exact-3CNFs with 4–7 variables. Exhaustive original ground truth found 195 SAT instances and five UNSAT instances.

| Outcome | Count |
|---|---:|
| Safe pipeline: SAT instances solved with lifted models | 195 |
| Safe pipeline: UNSAT instances certified | 5 |
| Aggressive pipeline: SAT instances solved with lifted models | 119 |
| Aggressive pipeline: inconclusive | 79 |
| Aggressive pipeline: UNSAT certified without unforced merges | 2 |
| Original SAT instances whose aggressive final residual was UNSAT | 76 |
| Original UNSAT instances whose aggressive final residual was SAT | 0 |
| Final SAT residuals with no liftable model | 0 |
| False UNSAT certificates emitted by the implementation | 0 |
| Boolean-bit guesses in any run | 0 |

The 79 aggressive inconclusive results comprise:

- 76 SAT originals for which aggressive merging produced a final UNSAT residual;
- three genuinely UNSAT originals whose histories contained unforced merges.

The remaining two UNSAT originals had no unforced merges and could be certified.

If final UNSAT had been treated as decisive after aggressive merging, the algorithm would have falsely rejected 76 satisfiable instances in this sample.

All 119 aggressive SAT results had explicit models that lifted through the cumulative parity map and satisfied the original CNF.

---

## 7. What the safe pipeline does—and does not—establish

The safe pipeline was complete on every tested instance:

- every SAT original produced a verified model;
- every UNSAT original produced an UNSAT certificate;
- no Boolean bits were guessed;
- only forced equivalences were used.

This supports the correctness of forced parity-equivalence substitution.

It does not establish the required size or runtime theorem:

- exhaustive local-model and final-residual enumeration were used as test-only oracles;
- the unique-model safe residual retained 19 clauses;
- no universal seven-clause or seven-boundary-variable bound follows;
- no polynomial worst-case constructor has been supplied.

A practical algorithm would need polynomial forced-equivalence detection and a proved residual-size bound.

---

## 8. Conditions under which the proposed variant would work

The aggressive-intermediate/final-global construction would be sound and complete if one of the following held:

1. Every aggressive merge preserves at least one global model whenever the current residual is SAT.
2. Every loss of global satisfiability is repaired without exponential search before the final verdict.
3. All aggressive assumptions are retained symbolically as alternatives, with a polynomial bound on the resulting frontier.
4. A separate polynomial certificate proves that final UNSAT was not caused by an earlier merge.

The tested one-local-model merge does not satisfy condition 1. Conditions 2 and 3 reintroduce the search/frontier costs that the construction seeks to avoid. Condition 4 would be a new proof obligation.

---

## 9. Reproduction

Run from the workspace root:

```bash
python -B symbolic_consolidation_20261228/symbolic_pipeline.py
```

The deterministic test checks:

- no Boolean-bit guesses;
- safe and aggressive pipelines on the unique-model counterexample;
- safe and aggressive pipelines on the odd parity triangle;
- 200 random exact-3CNFs against exhaustive original ground truth;
- exact final-residual evaluation without another consolidation;
- cumulative parity-map model lifting and original-model verification;
- the prohibition on UNSAT certificates after unforced merges.

Headline output:

```text
safe SAT solved: 195
safe UNSAT certified: 5
aggressive SAT solved: 119
aggressive inconclusive: 79
SAT originals with final UNSAT: 76
false UNSAT certificates: 0
bit guesses: 0
```

---

## 10. Bottom line

Leaving the final residual unconsolidated is useful: it provides an exact final check and exposes losses caused by earlier merging. But it does not repair those losses or identify their source.

With forced equivalences only, the pipeline is sound and complete on the tests, but lacks a size bound. With aggressive intermediate merging, final SAT plus successful lifting is a valid SAT certificate, while final UNSAT after unforced merges is only inconclusive.

Therefore the proposed variant does not yet yield a universal polynomial SAT/UNSAT solver without backtracking or symbolic alternatives.
