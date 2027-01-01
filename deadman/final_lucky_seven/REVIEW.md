# Review: the "sword" SAT solver vs. Gemini's carry-chain notes

**Scope note.** No file named `unlimited_sword` exists anywhere under
`F:\TheOnePiece` (searched by name and by content). The workspace folder
`deadman/final_lucky_seven` was empty, so this review covers the current
consolidated solver in that lineage — `deadman/sword_of_origin/`
(`sword_of_origin.py`, `lucky_seven.py`, `xor_consolidation.py`,
`clause_cleanup.py`, `streaming.py`) — which the 2026-12-30 handoff names as
the active solver. If `unlimited_sword` is a different/newer file, drop it in
the workspace and the same review framework applies. All changes below live
in a patched copy at `final_lucky_seven/sword_opt/` (originals untouched).

Gemini's notes reviewed: `gemini_notes_digital_adders.txt` (GF(2)/ANF carry
algebra, 2-adic/Witt lifting, Hensel bit-slicing, Coppersmith lattices,
pseudo-Boolean cutting planes, hybrid PB + F2 engine).

---

## 1. Where the exponential worst cases actually live

The user goal: "remove any necessity for it to fall back into O(n^x)
worst-cases." Three honest findings:

**1a. The DPLL fallback is already dead code.** `lucky_seven.dpll_solve` is
the textbook O(2^n) fallback, and the module docstring advertises it — but
`solve()` never calls it. The certified loop never aborts; when the
7-new-clause budget can't be met it records `relaxed_steps` and continues.
*Done:* docstring corrected; `dpll_solve` kept only as a standalone utility
(one scratch test uses it).

**1b. The real worst case is residual fill-in under relaxed elimination.**
When no ready variable eliminates within budget (`new > 7` or
`total > 7n`), the solver eliminates anyway (`relaxed_eliminations += 1`).
That is exact but the residual can grow exponentially — exponential time and
space without any branching. This is the true "O(n^x)" door in the batch
solver. You cannot remove it in general (that would prove P = NP); you can
shrink the class of instances that ever need it.

**1c. The streaming solver's guesses are the practical exponential loop.**
`StreamingSword._decide_variable` *guesses* a value (`guess_decisions`) with
no backtracking; a wrong guess poisons the run (`unsat`), and the outer
scripts (`random_restarts.py`, `nogood_search.py`) restart with nogoods —
an exponential-time restart loop over decision sequences. Today's logs
(`dual_endpoint_carry_20261231`, `affine_stream_reuse_20261231`) show the
symptom: 6.6M clauses streamed, propagation stalls, `targeted_probe_forced:
0`, abort at time limit.

**What "removing the necessity" can legitimately mean** (and what Gemini's
notes actually deliver): make the *carry-chain and XOR substructures*
polynomially closed, so instances whose difficulty is "carries + parities"
never need guesses or relaxed eliminations. That is now implemented (§4).

---

## 2. Gemini's notes mapped onto the code

| Notes concept | Status in solver |
|---|---|
| ANF degree explosion in carry chains (§1–2) | Recognized: `xor_consolidation.bounded_anf_lift` (256×256 cap) is the bounded ANF lift; the cap is exactly the degree wall the notes describe. |
| Tseitin/carry-explicit vs pure I/O tradeoff | Solver stays carry-explicit via Tseitin gate encodings (good). |
| Jacobian stalls at p_i = 0 (carry kill/generate) | This is precisely where propagation stalls and the streaming solver resorts to guesses (§1c). The notes' remedy (word-level constraints) was missing. |
| **2-adic / Witt lift: n carry equations → ONE linear congruence over Z/2^n, carry variables vanish** | **Missing in the pipeline.** `StreamingSword.pb_terms/pb_rhs` exists but is only populated *externally* (the ECDSA `d·r ≡ k·s − z (mod n)` relation in the affine workers) and only inside probes. The circuit's own adder chains were never lifted. **Now implemented as `carry_lift.PBRow` (§4).** |
| Hensel bit-slicing (linear F2 system per precision step) | Conceptually matched by the streaming last-use order; no explicit machinery needed. |
| Pseudo-Boolean slack forcing ("coefficient 2^i > slack forces bit") | Present only inside `_probe_value.pb_closure` for the single external relation. **Now generalized: interval-slack forcing over every detected adder chain (§4).** |
| McCormick envelopes for AND | Already exact: the 3-clause AND encoding *is* the convex hull. |
| **Hybrid PB + F2 engine with parity-conflict lifting** | **Missing.** GF(2) RREF exists only in the batch solver (`xor_consolidation`) which is unusable at streaming scale (dense nvars-bit masks, O(C²) recovery per step). **Now implemented as `carry_lift.Gf2Engine` with re-pivoting RREF (§4).** |
| Coppersmith shift-polynomial lattices | Not implemented. Recommendation: skip for now — the notes themselves scope it to small unknown counts; PB + GF(2) covers the practical cases at 1M-variable scale. |

---

## 3. Consolidation & optimization (done, measured)

### Consolidation
- **New `sat_prims.py`** — single home for `canon_clause`, `variables`,
  `verify`, `simplify`, `subsumption_reduce`, `normalize`. Replaces 3 copies
  of the canonicalizer and 4 different subsumption implementations
  (`lucky_seven`, `clause_cleanup`, `xor_consolidation`, plus a local
  `_verify`). Public import surfaces unchanged.
- Stale docstring fixed (the phantom DPLL fallback).

### Hot-loop optimizations (profiled: random 3CNF n=40, m=170)
| Change | Was | Now |
|---|---|---|
| `rup_reduce`: one shared occurrence index + single pass (non-RUP is monotone under clause-set shrinking, so the old fixpoint re-pass could never remove anything more) | 13.5 s | ~1 s |
| `eliminate`: local subsumption via rarest-literal occurrence lists (a subsuming clause must contain the resolvent's rarest literal — complete candidate set) instead of re-reducing the whole residual per candidate | 3.7 s | ~0.5 s |
| `subsumption_reduce`: occurrence-union scan replaces 2^w subset-mask enumeration (18.7M throwaway tuples in one profile) | 13.7 s cum. | 3.3 s cum. |
| `_propagate`: batched units + batched forced assignments with an occurrence-indexed block scan (was a double O(V·C) scan per assignment) | — | — |
| `_introduce_next`: clause-completion index over inactive clauses (was O(‖remaining‖ × ‖inactive‖) scan per introduction) | — | — |
| `_eliminate_finished`: full trial elimination only for the top-16 candidates by pos×neg estimate (min-fill style; sound for any choice) | — | — |
| `_reconsolidate`: cheap global checks (counting, syntactic XOR cosets, pure) on the merged view; expensive hidden-XOR recovery + ANF lift only on the small residual | 1.8 s | ~0.3 s |

**Measured: 20.1 s → 4.2 s (≈4.8×) on the profiled instance; full regression
suite green** (500 random CNFs vs brute force, PHP families, XOR
counterexamples 49/56, binary equivalences, obstruction instances). On a
harder UNSAT instance (n=50, m=213, same seed family) the patched solver
finishes in 273 s vs 300 s for the original (+9%) — that instance class is
elimination-bound rather than cleanup-bound, which is why §5 puts component
decomposition at the top.

### Soundness catch worth recording
While splitting `_reconsolidate`, a wrong-UNSAT regression appeared on
`regular_obstruction_12`: **pure-literal assignment is a
satisfiability-preserving *choice*, not an entailment**, so it is only valid
over the *full* current formula (residual ∪ live inactive). Run over the
residual alone it assigned a variable that appeared with the opposite
polarity in live inactive clauses. Fix: `consolidate_xors(..., use_pure=False)`
for consequence sets; linear/ANF forcings stay enabled (they are entailed by
implied clauses). Guard this distinction in any future consolidation — the
streaming solver's pure rule is only sound because its `last_use` guard
proves no future clause contains the variable.

---

## 4. `carry_lift.py` — the notes' program as code (new module)

Two **sound, polynomial, decision-free** engines; every derived assignment is
entailed (each PB row is a positive linear combination of per-bit gate
equalities; each parity is a gate definition).

- **`Gf2Engine`** — incremental GF(2) RREF over xor/xor3 gate parities with a
  compact local index space. `propagate()` substitutes assignments and
  **re-pivots the reduced system** (pinned gate outputs expose full-rank
  systems over the remaining variables that the stored basis doesn't show).
  This propagates parity *through unassigned intermediates*, which no
  clause-level rule does.
- **`PBRow`** — one lifted Z/2^n equality per maximal full-adder chain:
  `Σ 2^i (a_i + b_i − s_i) + c_in − 2^k·c_out = 0`, literal signs folded into
  a constant, internal carries cancel algebraically in the coefficient sum.
  Interval-slack propagation forces bits from the MSB end. xor3+maj pairs
  (and xor+and half-adders — without the LSB half-adder the orphan carry-in
  stalls the whole row) are paired into chains automatically by
  `from_gate_records`.
- Dirty-watch incremental propagation (`dirty` set → only touched PB rows),
  GF(2) admission budget (any subset stays sound; strength scales with
  budget).

**Streaming wiring (opt-in):** `StreamingSword(..., use_carry_lift=True,
carry_gf2_budget=100_000)` and `stream_solve_signed(..., use_carry_lift=True)`.
Hooks: propagation inside `_propagate_finished`, before each elimination pick
in `_flush_ready`, and mid-stream whenever ≥32 new assignments accumulate.
`stream_solve_signed` passes the flags through.

**Tests (`test_carry_lift.py`, `test_streaming_carry.py`, all green):**
- 4/8/16-bit RCA with A, S, cin known: the single lifted row forces **every**
  B bit and the carry-out, zero branching — the notes' headline claim,
  running in code. Chained adders likewise.
- Signed literals, half-adder pairing, PB contradiction, 60-case brute-force
  soundness (never contradicts a real model, never forces a wrong value).
- Streaming end-to-end on synthetic two-pass builds: model correct with the
  flag on and off; full-rank XOR3 hypergraph with the centered-block budget
  disabled: GF(2) forces all 4 variables, `decisions=0`.

**Honest limitation found while testing:** on *clean, small* RCA instances
the existing unit/table/centered-block machinery already forces everything —
the carry engines are redundant there (they fired 0 times until the native
budget was disabled). Their value is the large interleaved circuits where the
native scans exhaust budgets and eliminations relax — exactly the r64 stall
in today's logs. Next step is wiring them into those workers (§5).

---

## 5. Recommended next steps (priority order)

1. **Flip the flag in the real workers** (`dual_endpoint_carry`,
   `affine_stream_reuse`): `use_carry_lift=True` and compare
   `relaxed_steps`/abort rates against the logged baselines. The 348k
   recorded adder gates become PB rows; the 450k xor3s feed GF(2) under the
   admission budget.
2. **Component decomposition.** If the residual's variable-incidence graph
   splits into connected components, the components are independent —
   solve/lift each separately. None of the solvers do this, and it is the
   single biggest remaining structural win for the "relaxed elimination"
   border (components stay small ⇒ budgets hold ⇒ no exponential fill-in).
3. **Backtracking for streaming guesses.** Eliminations are sound
   regardless of assignments, so only `_assign_variable`'s clause removals/
   additions need an undo log; that converts the restart loop into a
   CDCL-style search with the existing nogoods as learned clauses. Still
   worst-case exponential, but removes the *blind* restart exponential in
   favor of a guided one.
4. **Incremental GF(2) substitution** (persist reduced rows instead of
   re-pivoting per call) if profiling shows it hot at 100k-row scale.
5. **`lucky_seven_ground_up.py` and the ~100 scratch scripts** in
   `sword_of_origin/` — keep the six core modules (`sword_of_origin`,
   `lucky_seven`, `xor_consolidation`, `clause_cleanup`, `sat_prims`,
   `carry_lift`, `streaming`), move experiments to a subdirectory; several
   near-duplicate files (`cascade.py`, `defer_solve.py`, `backward_*.py`)
   re-implement the same propagate/eliminate loop and will drift.
6. **Don't build the Coppersmith/LLL lane yet** — PB + GF(2) covers the
   practical stall profile; lattices are for <100-unknown algebraic
   fragments only.

---

## 6. Measured A/B on the real r64 instance (honest result)

Ran `dual_endpoint_worker.py 64 45 8` (patched solver, `use_carry_lift=True`,
348,271 recorded FA gates → 28,374 lifted PB rows) against this morning's
logged baseline on the same machine:

| metric (45 s budget) | baseline | carry_lift |
|---|---|---|
| status | ABORTED_TIME_LIMIT | ABORTED_TIME_LIMIT |
| clauses streamed | 1,983 | 1,836 |
| eliminations | 273 (135 over 7) | 231 (114 over 7) |
| max raw new | 816 | 690 |
| generated resolvents | 56,440 | 40,480 |
| lift-forced assignments | — | **0** |

**The lift forced nothing on the real instance.** The reason is structural,
not a bug: in key recovery, *both* operands of the adders are symbolic
(unknown `d`, unknown nonce; only `r, s, z` are constants), so every lifted
row's interval slack stays wide open — this is exactly the notes' "Jacobian
stalls at p_i = 0" situation, and the lifted row inherits it. The engine
fires only when one side of a chain is (nearly) determined, which is why the
synthetic RCA tests force everything and the r64 tail forces nothing. Cost
when it does not fire: ~30 s init + ~7% throughput. It stays opt-in.

**Where the lifted rows should still pay off** (follow-up, not yet done):
inside `_probe_value` — the targeted failed-literal probes that dominate the
baseline's runtime. A probe assignment that makes a lifted row infeasible
kills the branch immediately, turning the rows from passive propagators into
active branch filters (the notes' "conflict lifting" step). GF(2) was
unexercised here (the worker passes only FA records, no xor gates).

---

## 7. Files

Patched drop-in package: `final_lucky_seven/sword_opt/`
- `sat_prims.py` **(new)** — consolidated clause primitives.
- `carry_lift.py` **(new)** — lifted Z/2^n adder rows + GF(2) parity engine.
- `lucky_seven.py`, `clause_cleanup.py`, `xor_consolidation.py`,
  `sword_of_origin.py`, `streaming.py` — consolidated + optimized as above.
- `test_carry_lift.py`, `test_streaming_carry.py` **(new)** — engine and
  integration suites; `test_sword_of_origin.py` regression suite: green.

Run: `cd sword_opt && python -B test_sword_of_origin.py && python -B
test_carry_lift.py && python -B test_streaming_carry.py`

Enable in the pipeline: `stream_solve_signed(..., use_carry_lift=True)`.
