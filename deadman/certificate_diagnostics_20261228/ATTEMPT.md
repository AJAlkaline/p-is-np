# Certificate diagnostics for the 59 no-relation aborts

## Purpose

Determine why the nonlocal budget-800 resolution method aborted with “no certified relation” on 59 satisfiable instances, and test whether broader exact certificates permit a bounded residual transformation.

This is a finite diagnostic experiment. It does not establish P=NP, a universal polynomial-time 3SAT solver, or polynomial growth over repeated eliminations.

## Clause accounting used here

Following the clarified rule, a transformation is within the intended allowance when:

- **new-clause bound:** at most 7 clauses not present in the preceding residual are emitted;
- **total-clause bound:** the resulting residual contains at most `7N` clauses, where `N` is the original variable count.

For a before/after CNF pair, the implementation counts new clauses as

```text
|clauses_after \ clauses_before|.
```

It also separately records the earlier, stricter condition that the **entire block incident to the current boundary** contain at most seven clauses after the transformation. That block condition is not conflated with the clarified 7-new/7N-total accounting.

“Recovery” below means one certified transformation followed by an exact decision of the resulting residual and verification of a lifted model against the original input. It is a **one-step coverage measurement**, not a new full solver run.

## Captured states

The script replayed the deterministic 200-instance corpus and captured exactly the 59 no-relation states from the nonlocal budget-800 runs. Every one belongs to a satisfiable original formula.

At each state it had available:

- the active residual and cumulative parity mapping;
- the current boundary and its incident block;
- the verified full-residual resolution closure;
- exhaustive local and residual models for semantic diagnosis only.

## Main findings

### 1. Resolution was not missing existing parity relations

Exhaustive semantic checks found:

- states with a relevant globally entailed parity relation: **0/59**;
- states with a relevant locally entailed parity relation: **0/59**;
- semantic parity relations missed by the resolution extractor: **0**.

Thus the previous search did not merely fail to prove available equalities or opposite-value relations. The relevant parity relations did not exist in these states. A larger budget for the same parity extractor cannot repair that limitation.

### 2. Forced literals provide some additional coverage

- States with globally forced active variables: **17/59**.
- States with unit clauses available in the verified resolution closure: **17/59**.
- States with variables forced by the local block alone: **3/59**.
- Verified one-step recoveries using closure units under 7-new/7N-total: **17/59**.
- Recoveries that also reduced the entire boundary block to seven clauses: **16/59**.

Unit extraction from the resolution closure is model-free. The exact final-residual decision is still exhaustive in this diagnostic.

### 3. Two-input functional definitions add a different certificate type

The diagnostic searched for exact definitions of a nonboundary block variable as a Boolean function of two active variables. Such a definition is witnessed by four clauses, each derivable or subsumed in the verified resolution closure.

- States with a semantically present, genuinely two-input definition: **14/59**.
- States where that definition also had resolution witnesses: **14/59**.
- Total such definitions found: **31**, all with resolution witnesses.
- Verified one-step recoveries under 7-new/7N-total: **14/59**.
- Recoveries also meeting the whole-boundary-block cap: **11/59**.

Units and functional definitions together recovered:

- **26/59** under 7-new/7N-total;
- **24/59** when additionally requiring the whole boundary block to meet seven clauses.

The semantic search used residual models to identify candidate tables. The resulting clauses were independently checked in the resolution closure, but this diagnostic’s candidate-discovery method is not a model-free polynomial algorithm. A production extractor would enumerate candidate tables and query the closure directly.

### 4. Bounded exact variable elimination covered all 59 states

The script next tested standard Davis–Putnam existential elimination of one variable:

1. Partition clauses containing the variable positively and negatively.
2. Resolve every positive/negative pair on that variable.
3. Remove the original clauses containing it.
4. Add the non-tautological resolvents, with deduplication and subsumption.
5. Exactly solve the resulting residual for diagnostic recovery and lift the eliminated variable.

This transformation is equisatisfiable and does not require a parity relation, a functional definition, or a preselected model.

Results:

- States with a qualifying elimination under 7-new/7N-total: **59/59**.
- States with a qualifying elimination of a **nonboundary** block variable: **59/59**.
- Maximum new clauses in the best tested choice for any state: **4**.
- Maximum total residual clauses in those best choices: **14**.
- States where exact elimination also reduced the whole boundary block to seven clauses: **55/59**.
- States meeting that extra block cap while eliminating a nonboundary variable: **52/59**.

Combining units, functional definitions, and exact elimination gave:

- **59/59 verified one-step recoveries under 7-new/7N-total**;
- **56/59** when also requiring the whole boundary block to contain at most seven clauses.

The three states not recovered under the additional block-cap requirement were corpus cases **63, 102, and 192**.

Every selected elimination within the clause allowance passed exhaustive equivalence checks in both directions:

- every prior residual model projects to a transformed-residual model;
- every transformed-residual model extends to at least one prior residual model;
- at least one lifted assignment verifies against the original CNF.

### 5. A model-guided merge always works here, but is circular

Using one full residual model to choose an aggressive parity merge met both the seven-new/7N-total accounting and the whole-boundary-block cap in **59/59** states.

This confirms that a model-preserving parity merge exists at each sampled state. It does not supply a useful construction method: obtaining the full residual model is already the SAT search problem. It is included only as a semantic possibility benchmark.

## Coverage summary

| Transformation | Under ≤7 new and ≤7N total | Also requiring whole boundary block ≤7 | Discovery qualification |
|---|---:|---:|---|
| Parity merging alone | 0/59 | 0/59 | No relevant semantic parity relation exists |
| Resolution-certified units | 17/59 | 16/59 | Model-free unit extraction |
| Two-input functional definitions | 14/59 | 11/59 | Witnesses verified; diagnostic candidate search used models |
| Units or functional definitions | 26/59 | 24/59 | Union of the preceding methods |
| Exact one-variable elimination | 59/59 | 55/59 | Syntactic elimination; exact final residual decision |
| Any tested non-model transformation | 59/59 | 56/59 | One-step recovery only |
| Full-model-guided parity merge | 59/59 | 59/59 | Circular as a solving ingredient |

## What this changes

The 59 aborts are not evidence that no safe residual reduction exists. Parity-only extraction was too restrictive, and bounded exact variable elimination was sufficient for every sampled state under the clarified per-step and cumulative clause accounting.

The immediate diagnosis is therefore:

> The previous incompleteness came from the certificate **type**, not from the tested resolution budget and not from the absence of any model-preserving transformation.

## What this does not change

This experiment does not prove that repeated elimination maintains the bounds. Standard exact variable elimination can grow exponentially even if one selected step emits few clauses.

In particular:

1. **One-step is not iterative completeness.** Every residual was allowed one elimination followed by exact final solving. Repeated elimination may encounter growth not seen here.
2. **Final exact solving remains exponential in general.** The recovered models were found by enumeration of the transformed residual. No polynomial final-decision bound was introduced.
3. **The corpus is tiny.** Original formulas have 4–7 variables and 8–16 clauses. Consequently `7N` is 28–49, already larger than every original clause count. This is a weak test of the cumulative linear bound.
4. **Best sampled steps do not bound worst-case steps.** The maximum of four new clauses applies only to the best found qualifying elimination in these 59 states.
5. **No schedule is proved.** A universal method would need to choose eliminations so that every step satisfies the allowance without exhaustively searching an exponential number of schedules.
6. **UNSAT scalability is untested here.** All 59 captured states came from SAT originals. Exact elimination is sound for UNSAT as well, but these runs provide no large UNSAT growth bound.
7. **The extra block-cap obstruction remains if that condition is required.** Three sampled states were still not recovered by the tested non-model transformations under the whole-boundary-block cap.

## Next decisive experiment

Iterate bounded exact elimination over the entire input sequence on larger random and structured formulas, without immediately invoking exhaustive final solving after the first successful step. Measure:

- new clauses emitted per step;
- total clauses against `7N`;
- maximum clause and residual width;
- candidate-selection cost;
- cumulative model-lifting cost;
- final residual decision cost;
- adversarial families known to force wide elimination intermediate results.

Only a universal proof that all these quantities remain polynomial would advance the construction toward a P=NP argument.

## Reproduction

From the workspace root:

```bash
python -B certificate_diagnostics_20261228/certificate_diagnostics.py
```

Generated files:

- `certificate_diagnostics_20261228/certificate_diagnostics.py`
- `certificate_diagnostics_20261228/diagnostics.json`
- `certificate_diagnostics_20261228/ATTEMPT.md`
