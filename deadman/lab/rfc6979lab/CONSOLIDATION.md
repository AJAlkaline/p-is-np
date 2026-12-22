# Constraint factoring / consolidation

## Semantic core

For a component relation `R(b, w)` with visible boundary `b` and internal state
`w`, the exact residual is:

```text
Residual R b  :=  exists w, R b w
```

`proof/Consolidation.lean` proves:

- context replacement equivalence (`residual_context_equiv`);
- independent-interior factoring (`factor_residual`);
- shared-interface consolidation (`two_component_consolidation`);
- elimination-order invariance (`elimination_order_swap`);
- bucket step and bucket combine/eliminate soundness;
- truth-table cost `2^w` and the width-bounded schedule cost
  `scheduleCost_le`.

The open complexity statement E1 -- whether the target verifier admits an
elimination order of polynomial width -- is not proved here.

## Python backends

- `consolidation.py`: canonical minimal-support truth tables, hash-consed
  residuals, connected-component factoring, exact bucket elimination, model
  reconstruction, and replayable `ProofTrace`.
- `bdd.py`: ROBDD manager with hash-consed nodes and complement edges, direct
  clause/circuit construction, exact BDD bucket elimination, and replayable
  `BDDProofTrace` (`solve_bdd`, `solve_bdd_cnf`, `solve_bdd_circuit`).

Test from this directory:

```sh
python -m unittest rfc6979lab.test_consolidation rfc6979lab.test_bdd -v
```

## Structured benchmark results

From `python -m rfc6979lab.bench_consolidation`:

```text
adder4   nvars=29 factors=25 sat=True table_width=3 table_cost=206 table_time=0.0080s bdd_width=3 bdd_nodes=2486    bdd_cost=206 bdd_time=0.0213s
adder8   nvars=57 factors=49 sat=True table_width=3 table_cost=420 table_time=0.0117s bdd_width=3 bdd_nodes=49981   bdd_cost=420 bdd_time=0.3685s
parity8  nvars=15 factors=8  sat=True table_width=3 table_cost=16  table_time=0.0015s bdd_width=0 bdd_nodes=233     bdd_cost=16  bdd_time=0.0043s
parity16 nvars=31 factors=16 sat=True table_width=3 table_cost=32  table_time=0.0014s bdd_width=0 bdd_nodes=865     bdd_cost=32  bdd_time=0.0060s
arx8     nvars=65 factors=57 sat=True table_width=6 table_cost=1600 table_time=0.0190s bdd_width=6 bdd_nodes=1500731 bdd_cost=1600 bdd_time=23.1103s
```
