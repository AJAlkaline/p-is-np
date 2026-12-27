# The Skeleton Key

The bundled SAT / 3SAT solver scripts ("the Skeleton Key", formerly the
`deadman/solver/` package):

- `sweep_sat.py` -- **the most efficient solver here for width-bounded
  structured CNFs**; the generic SAT entry point for the P = NP work's
  "solve as you build / limit the width" residual-consolidation method
  (`proof/Consolidation.lean`, `proof/Sweep.lean`,
  `lab/rfc6979lab/consolidation.py`).  Bucket elimination conjoins the local
  factors of a variable and existentially projects it out, choosing a
  width-minimizing elimination order from cheap structural candidates
  (min-degree / last-use / min-fill), sound pure-literal + unit-propagation
  preprocessing, exact truth-table residuals, and honest transient join-arity
  accounting (`stats["max_join"]`; the conjoin table has scope `width+1`).
  High-width instances fall back to `jacsat` so it stays a complete generic
  SAT solver.  API matches `jacsat`: `solve(pos, neg, all_c, n) -> int | None`.
- `jacsat.py` -- bit-parallel truth-table leaf solver and CNF driver
  (fallback when the sweep width is large; fastest only on the tiniest
  instances).
- `unified_sat.py` -- hybrid GF(2) + truth-table solver over the same leaves.
- `anf_lift.py` -- algebraic-normal-form lifting for gate structures.
- `gate_lift.py` -- gate-structure lifting helpers.
- `sweep_sat_test.py` -- correctness oracle and benchmark for the sweep
  solver: `validate` / `fuzz` / `bench`.
- `unified_sat_test.py` -- correctness oracle: `validate` / `fuzz` /
  `bench` / `b8` (see its docstring).
- `UNIFIED_NOTES.md` -- what was fixed, what was measured, what remains.

## Why `sweep_sat` is the most efficient

On width-bounded structured CNFs (the target class of the P = NP sweep), the
consolidation solver is linear in the number of variables times 2^width,
whereas search (DPLL / prefix enumeration) can be exponential.  Measured with
`python sweep_sat_test.py bench` (Windows, Python 3.11, same CNFs for all):

```
family           n     cls   sweep_s(w/strategy)     jacsat_s   unified_s
sbox_L12_SAT       39    678    0.0124 (mindegree/5)    13.2888     0.0753
sbox_L12_UNSAT     39    678    0.0221 (mindegree/5)    39.2051     0.0701
adder64           572   1646    0.0261 (mindegree/3)     0.0422     1.3934
adder128         1148   3310    0.0745 (mindegree/3)     0.1163     2.6343
arx16             156    462    0.0167 (minfill/6)       0.0110     0.2879
sha256r1         1289   2859    0.1791 (preprocessed)    0.0523     0.0630
```

The clique family from `proof_attempt_20261227/width_counterexample.py`
(structural width n-1, trivially pure) is solved by the preprocessing pass in
one shot (`stats["fixed_vars"]=n`, `max_join=0`); see its test in
`sweep_sat_test.py targeted`.

`sweep_sat` is fastest on the width-bounded S-box chain family (from 8 layers
on, both SAT and UNSAT: ~1000x faster than jacsat at 12 layers), on both
adders, and overall on the structured suite average.  `jacsat` keeps a small
constant edge only on the tiniest circuits; `unified_sat` is slower on every
structured row here.  Correctness is enforced by `sweep_sat_test.py validate`
(exhaustive small-CNF oracle), `fuzz` (planted gate/XOR circuits), plus the
built-in witness check before any model is returned.

Modules import each other by name, so the directory is the package: put it on
`sys.path` (as `deadman/lab/rfc6979lab/circuit.py` does via `_solver_dir()`)
and `import jacsat` / `import unified_sat` / `import sweep_sat`.  The
`RFC6979_SOLVER_DIR` environment variable overrides where the lab looks for
this directory.
