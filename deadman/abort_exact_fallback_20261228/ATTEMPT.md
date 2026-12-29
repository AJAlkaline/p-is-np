# Exact UNSAT check after a seven-new abort

## Conclusion

Using a seven-new abort as a trigger for an **exact UNSAT check** is sound. Treating the abort itself as evidence of UNSAT is not.

The relaxed pigeonhole formula is intentionally no longer an encoding of `PHP(5,4)`; it is nevertheless a valid exact-3CNF input. A universal 3SAT solver must handle it. Its explicit satisfying assignment means that a sound UNSAT check cannot find a refutation for it.

For a valid UNSAT pigeonhole encoding, an exact check should—and in the tested case does—establish UNSAT. That does not generalize to every input that reaches the same resource-bounded abort state.

## Implemented fallback

The new experiment performs the following operations:

1. Replay the saved accepted eliminations and certified cleanup operations.
2. Confirm that the reconstructed residual exactly matches the saved abort residual.
3. Exhaustively test assignments to the variables remaining in that residual.
4. If no assignment satisfies the residual, return UNSAT. The preceding certified transformations then imply that the original formula is UNSAT.
5. If a satisfying residual assignment is found, extend it in reverse elimination order and verify the resulting assignment against every original clause.

This is an exact fallback, not a heuristic verdict based on the abort reason.

## Measured outcomes

| Case | Ground truth | Abort residual | Exact fallback | Assignments tested |
|---|---|---|---|---:|
| Original five-pigeon/four-hole formula | UNSAT | 15 variables, 40 clauses | **UNSAT** | 32,768 |
| Relaxed formula with a known witness | SAT | 15 variables, 39 clauses | **SAT** | 1 |

For the original pigeonhole instance, all `2^15 = 32,768` residual assignments were refuted. Thus the proposed immediate UNSAT check succeeds on that example.

For the relaxed instance, the first residual assignment was satisfying. Reverse lifting then produced a full 65-variable assignment that satisfied all 88 original exact-3CNF clauses. This verifies that no sound UNSAT check could return UNSAT for this input, even though the bounded post-cleanup construction aborted.

The complete replay-and-fallback run took 13.441 seconds in the recorded execution. This measurement is not an asymptotic runtime claim.

## Complexity

If the abort residual contains `k` Boolean variables, exhaustive fallback has a worst case of `2^k` assignments. A SAT assignment may be found earlier, but proving UNSAT by this method generally requires ruling out every assignment unless another complete refutation method succeeds first.

The retained seven-new and 7N-total clause bounds do not impose a constant bound on `k`. An abort can therefore leave exponentially many residual assignments to check. Consequently:

> Exact fallback makes the overall procedure a complete decision algorithm when it finishes, but its worst-case runtime is exponential. It does not rescue a polynomial-time universality claim.

Replacing exhaustive enumeration with DPLL, resolution, or another exact SAT method can improve practical performance, but no worst-case polynomial bound follows without proving the missing general theorem.

## Sound interface

The sound rule is therefore:

```text
if seven-new/7N construction aborts:
    exactly decide the residual
    if residual is UNSAT:
        return UNSAT
    else:
        lift the residual model
        verify it against the original input
        return SAT
```

The abort may be a useful heuristic for prioritizing an UNSAT refutation attempt. It is not itself a refutation certificate.

## Reproduction

From the `deadman` workspace root:

```bash
python -B abort_exact_fallback_20261228/exact_fallback.py
```

The script checks both saved abort states and writes `fallback_results.json`. All replay, ground-truth, lifted-model, and exhaustive-UNSAT assertions passed.
