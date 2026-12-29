# Why `ABORTED` cannot default to UNSAT

## Direct answer

**Yes: there is an explicit verified-SAT exact-3CNF on which the post-cleanup solver returns `ABORTED`.** Defaulting that status to UNSAT would therefore produce a false UNSAT verdict.

There are now paired aborting instances with opposite ground truth:

| Instance | Ground truth | Solver status |
|---|---|---|
| Five pigeons, four holes; 65 variables, 90 exact-3CNF clauses | UNSAT by pigeonhole principle | ABORTED |
| Same encoding with one pairwise exclusion removed; 65 declared variables, 88 exact-3CNF clauses | **SAT, with an independently verified witness** | **ABORTED** |

Thus `ABORTED` does not encode satisfiability or unsatisfiability. It means only that the bounded construction could not continue.

## SAT construction

Start with the five-pigeon/four-hole encoding and remove only the two exact-3CNF clauses

```text
(-1 OR -5 OR 29)
(-1 OR -5 OR -29)
```

These encode the binary exclusion `NOT x(1,1) OR NOT x(5,1)`. Removing them permits pigeons 1 and 5 to share hole 1.

A satisfying primary-variable assignment is:

| Pigeon | Chosen hole |
|---:|---:|
| 1 | 1 |
| 2 | 2 |
| 3 | 3 |
| 4 | 4 |
| 5 | 1 |

All other primary pigeon/hole variables are false. The auxiliary values listed in `sat_abort.json` complete this to an assignment satisfying all 88 retained exact-3CNF clauses.

The witness was checked once when generated and then rechecked by a separate standalone evaluator in `verify_sat_abort.py`. Both checks passed. Consequently, no sound derivation can certify this relaxed formula UNSAT.

## Abort-state verification

For this verified-SAT input:

- solver status: **ABORTED**;
- accepted eliminations before abort: **50**;
- remaining variables: **15**;
- minimum next-step new clauses before cleanup: **11**;
- minimum after RUP: **11**;
- minimum after combined RUP/width-3 cleanup: **11**;
- targets satisfying seven-new and 7N-total: **none**.

All remaining one-step targets were tested. The run therefore aborts for the same structural reason as the UNSAT pigeonhole instance, despite this input possessing an explicit satisfying assignment.

## Logical consequence

Replacing `ABORTED` with UNSAT would make this particular SAT input receive the wrong answer. Replacing it with SAT would instead make the earlier UNSAT pigeonhole input receive the wrong answer. Neither two-way collapse is sound.

A sound implementation must retain a third status such as `UNKNOWN`/`ABORTED`, or invoke a complete fallback decision procedure when the bounded method aborts. Without a new polynomial-time complete fallback, that does not yield a polynomial-time universal SAT solver or a proof of P=NP.

The earlier conclusions remain:

- SAT and UNSAT verdicts produced by completed certified runs are sound.
- The fixed-budget implementation is polynomial-time as a partial procedure.
- The post-cleanup construction is incomplete.
- Defaulting its failure state to UNSAT makes the procedure **unsound**, not complete.

## Reproduction

From the `deadman` workspace root:

```bash
python -B abort_default_unsat_20261228/sat_abort_search.py
python -B abort_default_unsat_20261228/verify_sat_abort.py
```

The first command constructs the SAT relaxation, verifies an explicit witness, and runs the solver. The second independently rechecks that witness and exhaustively tests every candidate at the abort state.
