# sword_of_origin

Consolidated optimized descendant of `lucky_seven_ground_up`:
ground-up boundary-residual construction with greedy centered-block 2SAT
selection, exact Davis–Putnam elimination, and all sound polynomial cleanup
layers.

## Files

- `sword_of_origin.py` — main solver (`SwordOfOrigin`, `solve_sword_of_origin`).
- `lucky_seven.py` — core CNF primitives (exact elimination, RUP, width-3
  closure, lifting, verification, DIMACS parser/formatter).
- `xor_consolidation.py` — XOR-coset recovery/RREF, counting contradiction,
  pure-literal recovery, local low-degree extension recovery, bounded ANF/gate
  lift, linear forcing.
- `clause_cleanup.py` — full subsumption, self-subsuming resolution, unit
  propagation, binary-equivalence SCC substitution with model lifting, blocked
  clause elimination with reconstruction, and `cleanup_clauses_full`.
- `test_sword_of_origin.py` / `test_results.json` — validation suite/results.

## Cleanup / consolidation layers

1. Full subsumption and duplicate/tautology removal.
2. Self-subsuming resolution to fixpoint.
3. Unit propagation (forced assignments retained for model lifting).
4. Binary-implication SCC analysis:
   - detects a 2SAT contradiction in a binary subset;
   - substitutes equivalent/opposite literals (`x = rep XOR parity`) with
     parity-map model expansion.
5. RUP redundancy removal.
6. Blocked-clause elimination with reverse reconstruction stack.
7. XOR/counting/pure-literal consolidation and linear forcing on the evolving
   residual.
8. Bounded local low-degree resolution recovery and bounded ANF/gate lift
   (`max_cols=max_rows=256`).
9. Ground-up solver loop: adaptive variable introduction, centered-block 2SAT
   forcing/selector, exact DP elimination of finished boundary variables,
   RUP/width-3 cleanup, and reconsolidation after each elimination/activation.

All cleanup steps are polynomial; model lifting/reconstruction is verified
against the raw input. `>7N` is not treated as UNSAT; only exact/entailed
contradictions or empty clauses return UNSAT.

## API

```python
import sword_of_origin
result = sword_of_origin.solve_sword_of_origin(nvars, clauses)
print(result.status, result.model)
```

`parse_dimacs`, `read_dimacs`, `format_dimacs` are re-exported.

## Validation

`python -B test_sword_of_origin.py` checks 500 random small CNFs against brute
force, unique-model/parity/12-variable formulas, `G_k`, `F_n`, PHP(3–5),
binary-equivalence families, and the 7N XOR counterexamples (49/56 recovered
XOR groups → root UNSAT).
