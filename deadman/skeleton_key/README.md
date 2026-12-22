# The Skeleton Key

The bundled SAT / 3SAT solver scripts ("the Skeleton Key", formerly the
`deadman/solver/` package):

- `jacsat.py` -- bit-parallel truth-table leaf solver and CNF driver.
- `unified_sat.py` -- hybrid GF(2) + truth-table solver over the same leaves.
- `anf_lift.py` -- algebraic-normal-form lifting for gate structures.
- `gate_lift.py` -- gate-structure lifting helpers.
- `unified_sat_test.py` -- correctness oracle: `validate` / `fuzz` /
  `bench` / `b8` (see its docstring).
- `UNIFIED_NOTES.md` -- what was fixed, what was measured, what remains.

Modules import each other by name, so the directory is the package: put it on
`sys.path` (as `deadman/lab/rfc6979lab/circuit.py` does via `_solver_dir()`)
and `import jacsat` / `import unified_sat`.  The `RFC6979_SOLVER_DIR`
environment variable overrides where the lab looks for this directory.
