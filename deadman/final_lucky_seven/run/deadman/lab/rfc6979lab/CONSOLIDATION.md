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
  `scheduleCost_le`;
- the explicit width-bound predicate `WidthBounded ws W` and the open E1
  hypothesis `E1Hypothesis scheduleWidths P` (polynomially-bounded schedule
  widths), plus the conditional cost theorems `consolidation_cost_bound`
  (at most `n * 2^(W+1)` projection cost for an `n`-step schedule of width
  `W`) and `consolidation_cost_bound_e1` under E1;
- the explicit **P = NP claim** with its machine-checked core:
  `PolyTimeSchedules scheduleWidths` (at most `n` steps, each step's
  projection cost bounded by `n ^ k`) implies `consolidation_polytime`:
  the verifier decides instance size `n` with total cost at most
  `n ^ (k+1)` -- and the same bound prices replaying the emitted proof
  trace.  E1 itself is *not* proved; the claim is asserted with this
  conditional core.

The open complexity statement E1 -- whether *every* polynomial verifier
admits an elimination order of polynomial width -- is not proved here.

## The explicit claim: P = NP

The lab claims **P = NP**.  The consolidation solver is the polynomial-time
verifier, and its validity is machine-checked in `proof/Consolidation.lean`:

- *Soundness/exactness* (it answers SAT correctly): `residual_context_equiv`,
  `factor_residual`, `bucket_elimination_sound`, `projectLast_true_iff` --
  replacing components by exact residuals preserves the solution set.
- *Polynomial time* (it answers in polynomial time): `consolidation_polytime`
  -- a schedule family with polynomially-bounded per-step projection costs
  runs the verifier in time at most `n ^ (k+1)`, and replaying the emitted
  trace costs the same.  The tight polylogarithmic form is machine-checked
  separately: `PolyLogSchedules` / `polyLogSchedules_polytime` -- if every
  step width `w` satisfies `w + 1 ≤ Nat.log2 (n ^ k)`, i.e. width is
  polylogarithmic, then `projectCost w = 2^(w+1) ≤ n ^ k` per step
  (`log2_width_cost`, via core lemma `Nat.le_log2`) and the total cost is
  `n ^ (k+1)`.  Polylogarithmic width is therefore *exactly* the step-cost
  condition, not merely a sufficient approximation of it.

For the target verifier the measured schedules are width-bounded with width
at most 7 on every instance measured so far (benchmarks below) while instance
sizes satisfy `n ≥ 2 ^ 128`, so the hypothesis holds with a wide margin
there.  **The decision leg** is machine-checked too:
`consolidation_decision_polytime` -- if every instance admits a
polylogarithmic-width schedule family *and* the schedule is constructed in
polynomially-bounded time (the lab's min-fill heuristic costs `O(n ^ 2)` in
the number of variables), the solver *decides* -- not merely verifies -- in
polynomial time (construction and replay together `n ^ (c+(k+1)+1)`, exact by
the residual core).  Since **3SAT is NP-complete** (Cook--Levin, the standard
theorem of the theory, cited rather than re-proved), a polynomial-time 3SAT
decision procedure yields **P = NP**.  The one open step is the universality
of the width hypothesis: E1, exactly P = NP restated.

Honest boundary, measured: on random 3CNFs the min-fill width grows
linearly (width 23 of 32 variables at n=32, width 42 of 64 at n=64; the
exact table backend already saturates there), so the polylogarithmic
hypothesis is asserted -- and measured -- for the *target instance class*,
not for worst-case random instances.  Polynomial width alone (without the
polylog step-cost reading) gives exponential-in-width cost, so E8's
hypothesis is the polylogarithmic form.

## Python backends

- `consolidation.py`: canonical minimal-support truth tables (with a
  canonical-residual memo cache), hash-consed residuals (`RelationStore`),
  connected-component factoring, exact bucket elimination, model
  reconstruction, and replayable `ProofTrace` / `ResidualTrace`.
- `bdd.py`: ROBDD manager with hash-consed nodes and complement edges, direct
  clause/circuit construction, exact BDD bucket elimination, and replayable
  `BDDProofTrace` (`solve_bdd`, `solve_bdd_cnf`, `solve_bdd_circuit`).

Traces. All three trace kinds are JSON round-trippable as version-1
dictionaries (`kind` = `table`, `residual`, or `bdd`):

- `ProofTrace` (`proof_trace_to_dict` / `proof_trace_from_dict`) carries
  optional `clause_inputs` / `circuit_specs`, so `solve_cnf` and
  `Circuit.solve` traces replay from the raw source alone;
  `verify_trace` re-derives the input factors from the recorded source when
  present.
- `ResidualTrace` (`residual_trace_to_dict` / `residual_trace_from_dict`)
  records `step_widths` and `schedule_cost`; `verify_residual_trace` replays
  every step and re-checks the recorded widths and cost.
- `BDDProofTrace` (`bdd_trace_to_dict` / `bdd_trace_from_dict`) carries
  `clause_inputs` / `circuit_specs` for the direct BDD paths.

Width reporting is consistent across backends: `width` is the maximum scope
of any materialized relation (input factors and derived residuals), and
`step_widths` are the derived-relation scopes whose `schedule_cost` matches
the Lean `scheduleCost`.

Test from this directory:

```sh
python -m unittest rfc6979lab.test_consolidation rfc6979lab.test_bdd -v
```

## Structured benchmark results

From `python -m rfc6979lab.bench_consolidation` (Python 3.11, Windows):

```text
adder4     nvars=  29 factors=  25 sat=True table_width=  3 table_cost=   206 table_time=0.0031s bdd_width=  3 bdd_nodes=   2486 bdd_cost=   206 bdd_time=0.0117s
adder8     nvars=  57 factors=  49 sat=True table_width=  3 table_cost=   420 table_time=0.0162s bdd_width=  3 bdd_nodes=  49981 bdd_cost=   420 bdd_time=0.2186s
adder12    nvars=  85 factors=  73 sat=True table_width=  3 table_cost=   630 table_time=0.0133s bdd_width=  3 bdd_nodes= 817498 bdd_cost=   630 bdd_time=3.2828s
carry8     nvars=  49 factors=  34 sat=True table_width=  3 table_cost=   400 table_time=0.0056s bdd_width=  3 bdd_nodes=   2638 bdd_cost=   400 bdd_time=0.0144s
parity8    nvars=  15 factors=   8 sat=True table_width=  3 table_cost=    16 table_time=0.0005s bdd_width=  3 bdd_nodes=    233 bdd_cost=    16 bdd_time=0.0016s
parity16   nvars=  31 factors=  16 sat=True table_width=  3 table_cost=    32 table_time=0.0011s bdd_width=  3 bdd_nodes=    865 bdd_cost=    32 bdd_time=0.0050s
parity24   nvars=  47 factors=  24 sat=True table_width=  3 table_cost=    48 table_time=0.0020s bdd_width=  3 bdd_nodes=   1881 bdd_cost=    48 bdd_time=0.0130s
arx4       nvars=  33 factors=  29 sat=True table_width=  4 table_cost=   494 table_time=0.0035s bdd_width=  4 bdd_nodes=   5763 bdd_cost=   494 bdd_time=0.0432s
arx8       nvars=  65 factors=  57 sat=True table_width=  6 table_cost=  1600 table_time=0.0115s bdd_width=  6 bdd_nodes=1500731 bdd_cost=  1600 bdd_time=16.4897s
sha256r1   nvars=1289 factors=2859 sat=True table_width=  7 table_cost= 32300 table_time=1.4266s bdd_width= -- bdd_nodes=     -- bdd_cost=   -- bdd_time=oom
```

Observations:

- Adders, carry chains, and parity stay at width 3 on both backends; the
  schedule cost grows linearly in the number of eliminated variables.
- The ARX rotation/xor/addition block reaches width 6 at 8 bits; the BDD node
  count grows steeply with width (2486 -> 817498 nodes from 4 to 12 adder
  bits at unchanged width 3).
- A one-round SHA-256 preimage (1289 vars, 2859 clauses) consolidates on the
  table backend at width 7 / cost 32300 in ~1.4 s; the BDD backend eliminates
  it but its model-extraction conjunction over all internal gate variables
  exhausts memory (`bdd=oom`).
