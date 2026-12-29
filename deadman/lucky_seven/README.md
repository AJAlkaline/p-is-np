# lucky_seven

A consolidated, self-contained 3SAT solver for arbitrary CNF, built from the
`*_20261227` / `*_20261228` attempts in this directory.

`lucky_seven` is **sound** (every returned verdict is certified and every SAT
model is verified against the input) and **complete** (it always returns SAT or
UNSAT; it never aborts and never invokes the DPLL fallback).  The selection
heuristic prefers the least-new exact-elimination candidate, then a candidate
within the total bound `B = max(7N, |F_0|)` (equal to `7N` whenever the input
has at most `7N` clauses), and takes the least-total candidate if no within-`B`
candidate exists.  On the total-bounded path there are at most `N` eliminations
with polynomial per-step work, so the run is polynomial; the within-`B`
existence claim is **false in general** (exact-3CNF counterexamples below).

## Files

- `lucky_seven.py` — the elimination-based solver (API, DIMACS parser, CLI).
- `lucky_seven_prefix.py` — recursive prefix-residual variation using the
  greedy centered-block 2SAT selector (poly_residual-style Shannon residuals).
- `test_lucky_seven.py` — deterministic validation suite.
- `test_results.json` — output of the latest validation run.
- `test_lucky_seven_prefix.py` / `test_lucky_seven_prefix_results.json` —
  validation for the prefix-residual variation.
- `seven_n_counterexample.py` — deliberate exact-3CNF counterexamples to the
  `total <= 7N` candidate invariant; writes
  `seven_n_counterexample_results.json`.
- `width_variants.py` — tests cleanup width caps `3`, `7`, `N`, and an
  iterative width `3..N` on the counterexamples; writes
  `width_variants_results.json`.
- `README.md` — this document.

## Usage

Python API:

```python
import lucky_seven

result = lucky_seven.solve(nvars, clauses)   # clauses: iterable of (signed int)
print(result.status)                          # "SAT" or "UNSAT"
print(result.model)                           # {var: bool} when SAT
```

DIMACS CLI:

```bash
python -B lucky_seven.py formula.cnf
```

`result` also carries `certified`, `method`, `steps`, `max_new`, `max_total`,
`max_width`, `total_limit`, `stats` (including `relaxed_steps`), `records`
(per-step, with a `relaxed` flag), and `fallback` (always `None`; the DPLL
helper remains available as an independent exact routine).

Cleanup width variants are available through `closure_width` (fixed cap, e.g.
`7` or `nvars`) and `width_schedule` (ascending list/range of caps; the solver
tries each until it finds a `new <= 7` candidate, tracking the best
`total <= total_limit` candidate as fallback).

The solver accepts arbitrary clause widths (not only exact-3CNF), tautologies,
duplicate literals/clauses, unit clauses, empty clauses, and the empty formula.

## What was consolidated

| Source attempt | Idea folded into `lucky_seven` |
|---|---|
| `local_block_rule_20261228` | exact centered-block test via two 2SAT calls; local UNSAT implies global UNSAT; one-sided local UNSAT forces the center variable |
| `clause_parity_20261228` | RUP redundancy removal via unit propagation under the negated clause |
| `certified_preprocessor_20261228` | RUP + width-3 resolution redundancy preprocessing; every derivation replayed and checked |
| `resolution_certificate_20261228` | bounded resolution closure, witness/subsumption check, independent closure replay |
| `iterated_elimination_20261228` | exact Davis–Putnam existential variable elimination; seven-new-clause growth bound; clause-count accounting; reverse model lifting |
| `certificate_diagnostics_20261228` | exact variable elimination is the decisive non-model transformation (units/functional definitions were too weak) |
| `post_cleanup_solver_20261228` | certified cleanup after each candidate elimination (new clauses counted after cleanup) |
| `post_cleanup_counterexample_20261228` | greedy seven-new schedule can abort; the abort is not UNSAT |
| `abort_exact_fallback_20261228` | exact decision of the abort residual, then reverse lifting to an original model |
| `abort_default_unsat_20261228` | paired SAT/UNSAT abort instances; `ABORTED` cannot default to UNSAT |
| `symbolic_consolidation_20261228`, `certified_merge_20261228` | safe forced-equivalence merging and one-model preservation (superseded in the final pipeline by exact elimination plus cleanup) |
| `seven_boundary_20261227` | origin of the `7 = 2^3 - 1` pattern-count bound and the seven-clause-per-step budget |

## Algorithm

Given input CNF `F` over variables `1..N`:

1. **Normalize** (canonical literal order, tautology deletion, deduplication,
   subsumption).  Empty clause -> UNSAT; empty formula -> SAT.
2. **Forced propagation** (loop until fixpoint):
   - unit-literal assignment;
   - pure-literal assignment;
   - centered-block test: for a variable whose incident clauses all have width
     at most three, decide the block with `x = 0` and `x = 1` by two 2SAT calls.
     Both sides UNSAT -> UNSAT; exactly one side SAT -> the center variable is
     forced to the SAT side.
3. **Certified redundancy cleanup**: RUP, then width-3 resolution closure.
   Every removal is certified (RUP conflict or replayed resolution derivation).
4. **Exact elimination candidates**: for every remaining variable, apply exact
   Davis–Putnam elimination, then clean the raw resolvent with RUP.  Every
   candidate has a cleaned total `|cleaned|`; the hard cap is
   `B = max(7N, |F_0|)` (so `B = 7N` for inputs with `|F_0| <= 7N`).
   - Prefer candidates with `new = |cleaned \ current| <= 7` and
     `total <= B`; choose the least `(new, total, width, target)`.
   - If none exists, apply full RUP + width-3 preprocessing to the current
     residual and retry.
   - If there is still no `<= 7`-new candidate, choose the least-new candidate
     that satisfies `total <= B` (a *relaxed* step; recorded in `stats` and
     per-step `records`).  **No abort occurs.**
   - Only if every RUP-cleaned candidate exceeds `B` does the heuristic scan
     combined-cleanup candidates; if every candidate still exceeds `B`, the
     least-total candidate is taken (emergency; never observed in validation).
   Record the elimination and continue.  All variables are eliminated,
   including variables left unconstrained.
5. **DPLL helper**: retained in the module as an exact standalone routine, but
   `solve` no longer invokes it; no abort path exists.
6. **Lifting and verification**: reverse the elimination history, choosing at
   each step a value for the eliminated variable that satisfies that step's
   `before` CNF; merge forced/pure assignments; fill unused variables with
   False.  Verify the final total model against the original clause list.

### Why every returned verdict is sound

- **Normalization** preserves the model set (tautologies are always true;
  deduplication does not change conjunction; subsumption removes clauses
  entailed by a retained shorter clause).
- **Unit, pure, and forced-block assignments**: a unit literal is required in
  every model; a pure literal's satisfying value satisfies every clause that
  contains it; a centered block's one-sided local UNSAT means no model of the
  block (hence of the residual) uses the locally impossible value.  A block
  that is locally UNSAT makes the residual UNSAT.
- **RUP**: a unit-propagation conflict from `(F \ {C}) ∧ ¬C` proves `F \ {C}`
  entails `C`, so removing `C` preserves every model.
- **Width-3 resolution**: every derived clause is replayed from its parents;
  if the closure contains `C` or a clause subsuming `C`, then `F \ {C}`
  entails `C`, so removal preserves every model.
- **Exact elimination**: `∃x F ≡ R ∧ Q` with `Q` the non-tautological
  resolvents.  Given a model of `R ∧ Q`, one of `x = 0`, `x = 1` extends it
  (if neither did, some resolvent `A ∨ B` from a false `A` and false `B` would
  be false).  Tautology/duplicate/subsumption reduction preserves this.
- **Lifting**: every operation either preserves the model set or preserves
  satisfiability with a constructive extension; reversing the history yields
  a model of the previous residual.  The final model is checked against the
  original input and the solver raises an assertion if verification fails.

## Proof status

| Claim | Status |
|---|---|
| Every SAT result satisfies the input CNF | Proved and checked at runtime |
| Every UNSAT result is sound | Proved (normalization, RUP, width-3 resolution, exact elimination, lifting) |
| The solver always terminates with SAT or UNSAT | Yes: at most `N` exact eliminations, no abort/fallback |
| No fallback is ever invoked by `solve` | Yes: DPLL branch removed from `solve`; tests assert `fallback is None` |
| Total clause bound | Enforced selection invariant `|residual| <= B = max(7N, |F_0|)` (equals `7N` for inputs with `<= 7N` clauses); no validated run exceeded it |
| Polynomial runtime | Proved on the total-bounded path: `<= N` steps; `<= B` clauses; each step tries `<= N` targets, exact elimination produces `<= B^2` resolvents, cleanup is RUP plus width-3 closure (bounded, and at most `O(N^3)` distinct width-<=3 clauses), selection and 2SAT propagation are polynomial.  A candidate satisfying `total <= B` existed at every step of all validated runs |
| Universal existence of a within-`B` candidate | **False for exact-3CNF:** linear-XOR instances at `N=28, |F|=196=7N` and `N=32, |F|=224=7N` have no first elimination whose RUP+width-3 cleaned residual is `<= 7N` (min totals 198 and 238; initial cleanup removes 0; see `seven_n_counterexample.py`). The solver's least-total emergency step therefore exceeds `7N` on these instances |
| P = NP | **Unproved**; the total-`7N` invariant is not universal, so the polynomial-time proof is conditional on staying on the bounded path |

The `7 = 2^3 - 1` pattern bound, the seven-new-clause preference, and the
seven-`N` total bound come from the 20261227/20261228 attempts; the
exact-elimination, post-cleanup, and relaxed-bound continuation are the
consolidated construction that solves the formerly obstructing 12-variable
instance in 10 certified steps and always returns a verified answer.

## Validation

Run:

```bash
python -B lucky_seven/test_lucky_seven.py
```

The deterministic suite checks:

- unique-model exact-3CNF (SAT, exact model), odd parity triangle (UNSAT);
- the 12-variable regular obstruction (SAT, certified path, max new 5,
  max total 32);
- 350 small random arbitrary CNFs (mixed widths up to 5, tautologies,
  duplicates, units, empty clauses) against exhaustive brute force;
- the 200-instance exact-3CNF corpus against exhaustive ground truth;
- exact-3CNF pigeonhole `PHP(3,2)`, `PHP(4,3)`, `PHP(5,4)` (all UNSAT) and the
  relaxed 88-clause SAT instance obtained by removing one pairwise constraint;
  `PHP(5,4)` completes in 62 certified steps with 10 relaxed steps, max new 18,
  max total 90 <= 455, and no fallback; the relaxed 88-clause instance
  completes in 64 certified steps with max new 16, max total 88, no fallback;
- the two saved abort-state JSONs (`PHP(5,4)` UNSAT and its relaxation SAT);
  both now complete without the fallback;
- wide-clause arbitrary CNF cases (width 8);
- DIMACS format/parse round trip.

Latest recorded results are in `test_results.json`.

Deliberate counterexample family to the `<= 7N` total rule:

```bash
python -B lucky_seven/seven_n_counterexample.py
```

- `N=28`: 196 clauses = `7N`; initial RUP+width-3 cleanup removes 0; minimum
  cleaned total over all 28 first variable eliminations is **198 > 196**.
- `N=32`: 224 clauses = `7N`; initial cleanup removes 0; minimum cleaned total
  over all 32 first variable eliminations is **238 > 224**.
- Both are exact-3CNF, linear (no two XOR gates share more than one variable),
  with no units, no pure literals, and centered-block 2SAT satisfiable on both
  sides.  Each gate `{a,b,c}` contributes four clauses; `4G = 7N` with
  `G = 7N/4`.  Results are in `seven_n_counterexample_results.json`.

## Prefix-residual greedy-2SAT variation

`lucky_seven_prefix.py` is the poly_residual-style recursive variation:

- **Prefix residual construction**: recursively restrict one variable at a time
  (Shannon split), normalize the residual CNF (tautology/dedup/canonical sort),
  memoize syntactically identical residuals, and fill missing variables at the
  leaves.  No clause is ever added; clause count is nonincreasing, so the
  `<= 7N` total bound is automatic for inputs with `<= 7N` clauses.
- **Greedy 2SAT selector**: at every residual, unit propagation and
  centered-block two-2SAT forcing (all incident clauses width `<= 3`) are
  applied first.  If nothing is forced, the selector scores every local-testable
  variable by its restricted child clause counts (with occurrence and variable
  tie-breaks), branches on the best one, tries the smaller child first, and
  backtracks to the other if needed.
- Memoization + the selector are heuristics for the state count; worst-case
  recursion is still exponential, but every returned model is verified and
  every residual is exact.

Results (`python -B lucky_seven/test_lucky_seven_prefix.py`):

- 250 small arbitrary CNFs match exhaustive brute force.
- unique-model formula SAT, parity triangle UNSAT, 12-variable obstruction SAT
  (6 states), `G_4/G_8/G_12` SAT in `2k+1` states (25 for `k=12`).
- `PHP(3,2)`, `PHP(4,3)`, `PHP(5,4)` UNSAT (3, 11, 69 states; max clauses never
  above the initial 18, 40, 90); relaxed SAT instance SAT in 61 states.
- The `7N` linear-XOR counterexamples (`N=28`, 196 clauses; `N=32`, 224
  clauses) are UNSAT in 63 states each, with max residual clauses exactly 196
  and 224 (never exceeding the initial residual size).

Wider cleanup does not rescue these instances
(`python -B lucky_seven/width_variants.py`, budget 500 for fixed widths, 100
per width for the iteration):

| case | width 3 | width 7 | width N | iterative 3..N |
|---|---:|---:|---:|---:|
| N=28, target 19 | 198 new 22 | 198 new 22 | 198 new 22 | min 198, no hit |
| N=32, target 13 | 238 new 34 | 238 new 34 | 238 new 34 | min 238, no hit |

`new` is retained new clauses after cleanup.  No tested width reaches
`new <= 7` or `total <= 7N`; the width-7/width-N closures spend much more time
(and still hit the derivation budget when saturated) without removing any
additional clauses.  Results are in `width_variants_results.json`.
