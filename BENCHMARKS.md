# BENCHMARKS.md — the jacsat benchmark & synthetic-lab suite

The solver is `jacsat.py` (pure Python 3, stdlib only; if numpy is
installed the rref elimination switches to a bit-packed vectorized
path — verified row/pivot-identical to the pure fallback, which ships
intact for the zero-dependency case). Everything else here is
measurement: every design decision in the shipped solver was kept or
killed by an A/B cell in this suite, and every script records its own
verdict in its header. When two sources disagree, **the script headers
win over this file, and a fresh measurement wins over both**.

Quick start:

```
python demo.py                      # the one-minute tour (6 stations)
python jacsat.py                    # zero-search Tseitin demo
python jacsat.py some_instance.cnf  # solve a DIMACS file
python bench_one.py mini 1          # single benchmark cell (see its -h)
```


## Repo map

**Solver**
- `jacsat.py` — the solver. GF(2) XOR recovery + one-shot basis
  consolidation, bit-parallel BCP with cached counter planes, counting
  (cutting-planes fragment), cost-gated Newton probe, DPLL + phase
  saving, truth-table leaves. Read its module docstring first.
  `solve()` takes an optional `stats` dict: nodes, max_depth,
  newton_calls, leaf_calls (used by `synthetictest/blowup.py`).
  Column storage is hybrid: `pack_cols` packs dense bigint columns
  under a byte budget and a CSR-backed lazy store above it
  (`_ColStore`/`LazyCols` — occurrence rows served from CSR, hot
  fixpoint masks materialized on demand; node-exact vs dense, see
  `synthetictest/hybrid_ab.py`).
  `BRANCH_HOOK` (default None) lets an external voter restrict the
  branch candidate set — guidance only, never affects the verdict;
  the one voter built on it so far was killed by measurement
  (see ab_circnewton.py).
- `jacsat_cdcl.py` — abandoned CDCL fork; research artifact only.
- `jacsat_cuda.py` — CUDA port of the propagation core (CuPy
  RawKernel; sat + counter planes + known/vals as uint64 word arrays on
  device, BCP fixpoint as word-parallel kernels, one sync per round).
  Host keeps the GF(2) basis scan, linear_step, Newton, leaf and all
  branching via jacsat itself. Drop-in `solve()` with EXACT node
  parity (BCP fixpoints are confluent; LEARN off makes the conflict id
  irrelevant to tree shape). Instances under 4096 clauses auto-delegate
  to the CPU path (launch-latency bound there); `force_gpu=True`
  overrides. Requires the cupy-enabled Python
  (`C:\Users\AJAlk\miniconda3\python.exe`, cupy-cuda11x); tested on a
  GTX 980 (CC 5.2). See "CUDA propagation core" in Measured results.
- `run_solver*.py`, `run_jacobian_solver*.py`, `solve_gf2_with_nullspace.py`
  — the predecessor solver lineage (bench_one.py `old`/`v1`/`new`).

**Instance libraries**
- `calibrate.py` — rand3 (unplanted, alpha=4.26), tseitin, php;
  `gen/pack/dimacs_cls` plus the jacsat/cadical/cms runner shims.
- `sat_benchmarks.py` / `clausegenerator.py` — the mini-1..4
  generators (tseitin, phase-transition 3-SAT, pigeonhole, factoring).
- `ab_eqfold.py :: build()` — canonical builders for rand150,
  factor15 f=0/f=1, ecdsa8, factor9b; reused by the demo and inline cells.

**Harnesses (each header carries its measured verdict)**
- `bench_one.py` — one (solver, benchmark) cell; the mini-1..4 gate.
- `synthetictest/profile_nodes.py` — per-node cost decomposition:
  cProfile self-time rolled into solver-phase buckets (planes / gf2 /
  newton / leaf / setup) plus a bigint-op microbench at the instance's
  clause-mask width. Drove the per-node optimization round below.
- `synthetictest/rref_dims.py` — wraps rref/xor_basis to log caller,
  dimensions and seconds per elimination call.
- `synthetictest/dupcheck.py` — clause-set consolidation probe:
  tautologies (pos[v] & neg[v]) and exact duplicates. VERDICT: both
  ZERO on ecdsa b8/b12 and rand3 n100 — the encoders emit tight
  clause sets; m-width is irreducible by dedup.
- `synthetictest/ab_lindepth.py` — LIN_DEPTH sweep: full GF(2) linear
  step at depth < D vs root-only. VERDICT: KILLED — node-identical
  (155) at every D at b8; the fixpoint's forcing is already complete
  at every depth; ships LIN_DEPTH=1.
- `ab_purejw.py` — branch-heuristic A/B. VERDICT: lost everywhere,
  46x on rand150; heuristic removed.
- `ab_extvar.py` — BVA extension-variable driver A/B. VERDICT:
  negative, ext=0 everywhere; controls reproduced the blowup.py
  baselines exactly (155/1249 nodes).
- `synthetictest/quadcollapse.py` + `ab_quad.py` — encoder-driven
  degree-2 closure (GF(2) RREF + quadratic gate-collapse fixed point).
  VERDICT: halves the instance but the tree grows back — mixed, net
  loss at b=12; kept as the nonlinear-core diagnostic. Requires
  ecdsa_ladder's gate records (lin_rows/quads on the CNF object).
- `synthetictest/circprobe.py` + `ab_circnewton.py` — circuit-level
  branch voter on jacsat's BRANCH_HOOK: exact Boolean chain-rule
  Jacobian of the encoder's gate DAG at the phase-extended point,
  violated gates vote their sensitivity sets into the branch candidate
  set. VERDICT: KILLED — sound and cheap (~14 ms/node) but
  anti-informative: 155 -> 574 nodes (depth-gated) / 3603 (all depths)
  at b8. Boolean-difference sensitivity != unit-propagation pressure.
  Variant matrix: `synthetictest/circprobe_sweep.py`.
- `ab_add.py` — redundant-ADDITION mode of the quad closure
  (quadcollapse.augment): keep all original clauses, add the closure's
  narrow derived facts (units / equivalences / weight-3 XOR cosets,
  exact-deduped) as extra clauses. VERDICT: KILLED — node counts
  IDENTICAL to control (155/155, 1249/1249), wall-clock 1.6-2.3x worse
  from the larger clause set. Measurement behind it: jacsat's root
  fixpoint already forces 2617/2628 (b8) and 4135/4145 (b12) of the
  closure's constants, so the additions carry almost no new forcing;
  the basis-invisible equivalences (75-83%) were dynamically
  irrelevant to the tree.
- `synthetictest/pb_factor.py` — pseudo-Boolean column lifting on
  factoring circuits (Gemini's adder-lifting direction, tested on its
  best family: exact equality, no modular wrap). Plugin does residual
  bounds + lowest-unresolved-column parity via the jacsat pb hook.
  VERDICT: WASH — 0-3% node reduction across 7 cells (the one 6.7x
  cell was exposed as seed luck by a 5-semiprime distribution check);
  forced=0 everywhere (the unit-forcing story never fires: the lowest
  unresolved column always has >= 2 free products). The pb hook itself
  is KEPT as opt-in infrastructure. Side observation: baseline nodes at
  fixed width span 146x across N — per-instance carry structure
  dominates, so single-cell wins mean nothing on this family.
- `synthetictest/pubkey_union.py` — the full-verifier circuit experiment
  (Q=dG in Jacobian coordinates + the signature equations over shared
  d-bits). Original dense-column VERDICT: KILLED by the representation
  wall before any solve cell ran (b=7 pubkey circuit alone is 251k vars
  / 793k clauses; column-bigint pos+neg would need 24.91 GB, measured
  from the clause list). SUPERSEDED at pack level by the hybrid store
  (hybrid_ab.py): the b8 union (366,912 vars / 1,158,705 clauses) packs
  in 9.8 s at 132 MB peak vs a 106.29 GB dense estimate (806x), and the
  union encoding is validated end-to-end — differential plant-verify
  assigns all 366,912 vars with 0 unsatisfied clauses under the true
  key. Field ops validated exhaustively (p=13); circuit builder kept as
  an artifact; selftest mode runs. The union SOLVE cell is reopened.
- `synthetictest/hybrid_ab.py` — lazy-column store A/B + the union
  wall cell. Node-exact equivalence with the dense path (155/155 at
  b8, 1249/1249 at b12) at ~1.7x wall on the lazy side; the b8 union
  pack numbers above; the plant-verify just quoted is its standalone
  counter-BCP checker (clause-boundary aware, seeded with initially
  unit clauses — validated on the sig-only b8 plant: 6572/6572).
- `synthetictest/coremap.py` — passive search localization
  (BRANCH_HOOK/DECIDE_HOOK probes; inertness asserted against the
  155/1249 baselines). FINDINGS: the tree branches almost exclusively
  on the primary unknowns at the nonlinear core's boundary — the
  adder/carry fabric is resolved entirely by propagation (carry-wire
  decisions: 6% at b8, 0% at b12). No key or nonce bit is root-forced;
  search decides only the low half of the key (b8: bits 1-4; b12: bits
  0-4) and mid-search propagation derives the rest. The churn center
  at b12 is the nonce layer: 518/627 decisions (83%) are k-bits, ~11
  re-decisions per nonce bit — even though at f=1.0 every nonce bit is
  linearly determined by the key through the disclosed XS layer.
  Deep-tree linear forcing is unit-scan only, so determined bits get
  guessed instead of derived.
- `synthetictest/classhook_sweep.py` — branch-candidate class
  restriction (d/k/t primaries) via BRANCH_HOOK. VERDICT: KILLED —
  the volume heuristic's interleaving is already optimal on this
  family (see the verdict registry for the full matrix).
- `synthetictest/carryfirst.py` — positional branch-restriction probe
  (carry wires / wrap-quotient bits / d-high / d-low first, via
  BRANCH_HOOK; per-cell subprocess budgets; masks built from
  cnf.tv quads and the dv layout). VERDICT: KILLED — see "Value !=
  guessability": carry/wrap-first explode, d-high-first is 2.2x worse
  at b8 growing to 5.5x at b12, d-low-first degrades 1.1x -> 2.2x.
  Native volume ordering is unbeatable on this family.
- `synthetictest/selfsim.py` — cross-width self-similarity: is b16 just
  the b8 circuit plus a cancellable remainder? Static gate library (6
  shapes at every width), canonical depth-2 local contexts (only 23%
  of b8's recur in b16), full WL refinement (99.1-99.7% discrete in
  19-24 rounds: no exact symmetry), the wrap-coupling profile (median
  key coefficient injects at bit 0; clean shifts decay with width), and
  the cancellation residual (a true half-plant leaves ONE connected
  component larger than the whole smaller rung). VERDICT: no
  cross-width substructure to exploit — see "Scale invariance".
- `synthetictest/prefix_refute.py` — wrong high-prefix refutation cost:
  plant a COMPLETE wrong top half of d (true bits flipped) and count
  the subtree. RESULT: 33 nodes (0.21x the b8 tree), 127 (0.10x at
  b12), and the literal b8 key planted into b16's top 8 bits refutes
  in 511 (0.03x of 19,985). "Cheap" is relative — see prefix_cliff.
- `synthetictest/prefix_cliff.py` — the refutation ladder: cost of
  discovering the k-th high guess was wrong (true top k-1 planted,
  bit b-k flipped, rest free). RESULT: EXACTLY 2^(b-k+1)-1 nodes — the
  complete residual tree, zero pruning (b8: 255/127/63/33; b12:
  4095/2047/1023/511/255/127, k=6 matching prefix_refute exactly).
  Sequential pruning sums to ~2^(b+1) = ~6.5x native at any width;
  kills the "guess high bits one at a time" strategy. See "The
  refutation ladder".
- `synthetictest/dwindow.py` — the residual window: plant all but w
  bits of d as true constants, solve only the window, both directions
  (low w free / high w free). RESULT at w=4: b8 = 12 nodes (low) /
  15 (high), b16 = 8 nodes (low) / 9 (high), key verified, wall
  dominated by setup; leaf on/off irrelevant (thousands of gate vars
  stay free, so the <=16-var leaf never engages at the window). The
  last-4-bits problem is nearly FREE once the other 12 are known —
  and direction-symmetric: the LSB->MSB cascade asymmetry vanishes
  under a plant, because the cascade is an artifact of joint
  uncertainty, not of position. Complements the refutation ladder:
  a CORRECT plant collapses the tree to O(1); a WRONG one costs the
  complete 2^(k+1)-1 subtree. The full ledger: finding the prefix is
  the whole problem; everything after is verification.
- `synthetictest/lowcliff.py` — the mirror: d-LOW ladder + nonce-prefix
  probes. RESULT: position-invariant — b12 low ladder is
  4095/2047/1023/511/255/127 = the high ladder rung-for-rung; no cheap
  end of the key. k_0 bottom-4 wrong = 511 = 2^9-1 exact; top-4 wrong =
  783 (the nonce's top bits set its magnitude vs n — they couple to the
  wrap quotient and resist refutation more as width grows).
- `synthetictest/sigcount.py` — tree law vs signature count. RESULT:
  sigs=2 is the minimal uniquely-determining disclosure (sigs=1
  underdetermined); b8/b12 sig-invariant (154/159/155, 1249/1249) but
  b16 BREAKS: 71,507/91,027 nodes (seeds 0/100) at sigs=2 vs 19,985 at
  sigs=4 — the nonce-layer ballast becomes load-bearing at width.
  Seed-aliasing hazard documented in its header (adjacent seeds
  silently re-run the same instance).
- `synthetictest/sigmech.py` — mechanism probe for the sigcount
  anomaly: basis rank, d-touching basis rows, and root-fixpoint forcing
  (split d/k/other) per (width, sigs), plus full solves at b12.
  RESULT: every static is FLAT — d_rows = b and zero d/k root forcing
  at all 14 cells (b12/b16 x sigs 1..8); b12's tree is EXACTLY 1249 at
  every sig count while wall scales 7.8s->190.7s. The b16 sigs=2
  surplus is pure search dynamics (wrong d-branches survive deeper with
  fewer chains). See "Signature-count mechanism".
- `synthetictest/newton_budget.py` — NEWTON_ACT_BUDGET sweep
  (512/1024/1536/uncapped x b8/b12/b16). RESULT: node-identical in
  8/8 completed cells (155/1249/19985); uncapped at b8 pays +1.1s for
  the root probe that then fails. The cap is wall-clock insurance only.
- `synthetictest/walksat.py` — incomplete-search A/B: classic WalkSAT
  and the GF(2)-flat variant (search only the affine flat of the
  consolidated XOR basis; flips drag dependent pivots). RESULT: KILLED
  — engine validated on rand3 alpha=3.0 (47 flips), then ZERO solutions
  in 16 restarts x 200k flips at b8/b12 (raw floors ~65/~190 unsat,
  flat ~3x worse — the skeleton removes the slack local search feeds
  on), vs 155 nodes/4.2s and 1249/56s for the complete solver. Every
  restart dies in the same basin; the carry-chain satisfaction
  landscape is a local-minima trap.
- `synthetictest/branch_cells.py` — branch-heuristic A/B cells: CHB
  (learning-free conflict-activity ordering, jacsat.CHB) and
  march-style failed-literal lookahead probing (jacsat.LOOKAHEAD_DEPTH,
  warm-clone probes; dead polarity forces the opposite value).
  RESULT: KILLED for the ECDSA family — CHB halves every random-UNSAT
  tree (~2x, 3 seeds) but is seed-noise trending worse on ECDSA
  (155->88 luck; 20->43, 81->500, 1249->1497); lookahead forces 3 root
  vars at b8 (155->78) and 1 at b12 (tree identical). Ordering shuffles
  the constant — sign included — without touching the exponent. Both
  flags ship OFF. See "Branch heuristics: CHB and lookahead".
- `synthetictest/dupscan.py` — repeated-literal clause scan. RESULT:
  the pubkey circuit emits 608 same-sign duplicate literals (all other
  families clean); they desynced the lazy cold build from planes_apply
  (the wall-cell stall). Fixed by pack_cols normalization.
- `synthetictest/derivprof.py` — decided-vs-derived attribution per key
  bit (hook probes; inertness asserted 155/1249). FINDING: a clean
  LSB->MSB cascade — at b12 exactly d0-d4 are DECIDED (first-known
  fractions 0.003->0.016, staircase at depths 2/4/6/8/10), d5-d10 are
  DERIVED immediately after the cascade passes their position, and the
  MSB is never held by any branch node — it falls only at the leaf.
  See "The LSB->MSB cascade".
- `synthetictest/skeleton_check.py` — GF(2)-lift completeness audit:
  rank of the encoder-emitted linear rows vs rank of the basis
  recover_xors rebuilds from the clause bitmasks alone. RESULT: exact
  equality at b8 (3320 = 3320) and b12 (6157 = 6157), union adds
  nothing — the bitmask lift recovers 100% of the linear skeleton.
  See "GF(2) lift completeness".
- `synthetictest/b16_probe.py` — the b=16 cell standalone (past the
  900 s sweep wall) with DECIDE_HOOK heartbeat. RESULT: 19,985 nodes,
  1953 s, key recovered; growth base grows 1.68 -> 2.0/bit.
- `synthetictest/cuda_parity.py` — the jacsat_cuda parity gate + speed
  table: CPU vs GPU nodes/verdict/witness on rand3 n100 s0 (7247),
  ecdsa b8 (155), b12 (1249), and GPU-only b16 (19,985) via argv.
  Forces the GPU path at small widths (force_gpu) precisely so the
  parity contract is exercised below the auto-delegation threshold.
- `synthetictest/cdcl_decompose.py` — WHY does CaDiCaL win at b16?
  Simplification stages disabled selectively (options verified against
  the bundled pysolvers binary; accum_stats conflict/decision counts
  as the trajectory fingerprint). RESULT at b16/f=1.0: default = 48.0 s
  / 65,148 conflicts; preprocess=0, inprocess=0, both off, and
  gauss=0+xor=0 all produce the IDENTICAL 65,148-conflict trajectory
  (pre/inprocessing and CaDiCaL's own GF(2) layer contribute NOTHING
  here); elim=0 = 19.3 s / 24,638 conflicts (BVE actively HURTS on
  this family — 2.6x fewer conflicts without it). CONCLUSION: the
  differentiator is search-time machinery alone — 65k conflicts at
  ~0.5 ms with learning + backjumping vs jacsat's 19,985 nodes at
  ~98 ms. jacsat's tree is SMALLER than CaDiCaL-no-elim's conflict
  count; it buys a 1.2-3.3x smaller tree at ~100-200x per-node cost.
  The addressable gap is per-node cost, not anything importable.
- `ab_linmode.py` — XOR-row representation A/B. VERDICT: consolidated
  RREF basis shipped; union mode rejected.
- `ab_memo.py` — nogood-cache A/B (jacsat MEMO / MEMO_FORCE flags;
  veto-only and almost-match-forcing forms, both monotone: no clause
  appending, no plane invalidation, no backjumping). VERDICT: mixed.
  Veto-only NEVER fires (0 hits on rand3/b8/b12 — dead patterns don't
  recur as completed assignments). Forcing halves the rand3-UNSAT tree
  (7247 -> 3545 nodes, 877 forced, verdict sound) but costs 2.8x
  wall-clock per node there; on ECDSA it is INERT (b8: 1 force, 153
  nodes; b12: 0 forces, 1249 nodes — the cuts never almost-recur:
  recurrence on this family lives at the gadget level and the fixpoint
  already internalizes it). Ships OFF (MEMO=False, MEMO_FORCE=False).
- `ab_learn.py`, `ab_backjump.py` — clause-learning investigations.
  VERDICT: net loss on every family + the only wrong verdicts ever
  produced; ships disabled (`LEARN=False`), untrusted.
- `ab_eqfold.py` — equivalence folding. VERDICT: killed before
  implementation by profiling (scan is ~2-5% of runtime).
- `width2_diag.py` — width-2 share of the XOR basis per family.
  ecdsa8: 23.8%; factor15: ~6%; factor9b: ~10%.
- `scaling.py`, `scaling_sweep.py`, `plot_scaling.py` — the README
  scaling-plot pipeline.
- `cross_bench.py` — head-to-head vs the zizorobotics/pvsnp degree-4
  GF(3) closure engine, each on the other's instances. VERDICT: see
  the external-comparison block in Measured results (jacsat wins every
  decidable cell by 3-5 orders of magnitude; their engine UNDECIDED on
  php_5).
- `pvsnp-github/` — local clone of github.com/zizorobotics/pvsnp
  (Apache 2.0, Ziad Ramadan) for the cross-bench. Reference only;
  gitignored, not part of this repo's tracked tree.
- `gemini-test/` — collaboration scratch from the Gemini side.

## Measured results (shipped solver, this machine, single seed)

**Scoreboard** (pre-campaign -> shipped):

| instance | before | now | note |
|---|---|---|---|
| ecdsa8 f=1.0 | 96.0 s | 8.6 s | 11x; two profiling-driven campaigns |
| factor15 f=1.0 | ~1.8 s | 0.137 s | 13x |
| factor15 f=0 | 4.96 s | 5.36 s | within this family's drift band |
| factor9b | 0.346 s | 0.105-0.12 s | ~3x |
| rand150 (UNSAT) | 12.7 s | 11.4-14.6 s | noise band; unchanged |

What changed: `solve_null` row-build by column transpose (O(#ones) not
O(|act|*n)), exact delta-residual candidate scoring, flat-Jacobian
guard, and `NEWTON_ACT_BUDGET = 512` — profiling showed ONE oversized
root Newton probe eating ~80% of the ecdsa8 solve and failing; probes
cheaper than the budget still earn (12.4 s with probes vs 15.4 s with
probes disabled entirely). A fabricated-witness bug in the first delta
scoring edit was caught by the 40/40 gate and fixed before shipping.

**Per-node cost attack (2026-12-07)** — profile-driven, all four fixes
exact-behavior (node parity 7247/155/1249 preserved to the node):

Profile decomposition at b12 (`synthetictest/profile_nodes.py`, plus a
timer-instrumented copy for the _propagate interior): counter planes
49% (BCP unit walk 1485 clause-visits/node = 12.9 ms, planes_apply
15.7 ms), one-time rref 35% (xor_basis consolidation + root
linear_step), branch scoring 12% (2363 free vars scored/node),
everything else <4%. Fixes shipped:

1. Branch scoring restricted to vars occurring in the <=64-clause
   unsat sample (via the rows adjacency) — a var outside the sample
   scores 0 by construction; same winner, same tie-break. 2363 -> ~200
   scored vars/node; search self-time 14.0 s -> 1.6 s at b12.
2. Incremental lazy basis scan: st[6] = known-mask at last scan; visit
   only rows holding a var assigned since then (transposed col index).
   Sound: a row's free support shrinks only when one of its vars is
   assigned. PARTIAL WIN only: the consolidated basis is dense, so the
   touched-set is ~half of all rows — saved ~2.7 s of the ~6 s lazy
   scan budget at b12, not the hoped-for 90%.
3. planes_apply takes precomputed occ = pos|neg and skips vars with
   lit == 0 (exact: they contribute nothing to any count).
4. rref fused single pass: pivot search, holder collection and the
   next liveness mask in one sweep (was three passes); identical
   pivots, identical XORs, identical output basis. rref 1.7x
   (9.8 -> 5.8 s at b8).

Result: b8 12.4 -> 8.6 s wall (55.1 ms/node), b12 103.7 -> 79.6 s
(63.8 ms/node), rand3 n100 1.45x, demo 23.9 -> 17.2 s. Remaining b12
wall (pure-Python fallback): one-time rref ~30% (pure-Python
elimination is near its floor; the bit-packed numpy rref below is the
answer, merged 2026-12-07), BCP unit walk ~16%, planes_apply ~24%.
(The timer-instrumented copy used for the interior split was deleted
after use — a stale solver copy is a divergence hazard; recreate by
copying jacsat.py and wrapping sections in perf_counter accumulators.)

**numpy rref (2026-12-07, merged to main)** — `_rref_np` keeps the
fused rref's exact pivot order and row XORs but packs rows into
(R x W) uint64 blocks; pivot scans and eliminations become vectorized
column ops (live is a superset mask; each dead bit fails its column
test once). Dispatched when numpy is importable and the system is
wide enough (`_NP_MIN_ROWS = 256`); the pure path ships intact as the
fallback. Verified rows+pivots identical to the pure path on 30 random
systems; node parity 7247/155/1249 exact. Measured: rref 9.8 s ->
0.37 s at b8 (26x); b8 wall 8.6 -> ~4 s; b12 wall 79.6 -> 58.3 s
(46.7 ms/node). numpy planes_apply (batched carry-save reduction of
lit masks) was costed and deferred: ~60-100 numpy calls per batch
amortize poorly at W=598 words, est. 1.3-1.5x on 27% of the wall —
not worth the complexity yet.

LIN_DEPTH experiment (`synthetictest/ab_lindepth.py`): with rref
cheap, run the FULL linear step (substitute + re-eliminate) at every
node of depth < D instead of root-only. VERDICT: KILLED — nodes are
EXACTLY 155 at every D in {1,2,3,4,6} at b8: the fixpoint's forcing
is already complete at every depth on this family (fifth independent
measurement of that fact); pure per-node overhead (23.9 -> 45.3
ms/node at D=6). Confirmed node-identical at b12 too (1249 at D in
{1,2,3}). Ships LIN_DEPTH=1.

**ECDSA ladder** (d_match = exact planted key recovered):

jacsat (two columns: pure-Python fallback / with numpy rref — same
tree in both, node counts identical):

| b | f=0.0 | f=0.5 | f=1.0 |
|---|---|---|---|
| 8 | 11.3 s, -- | 26.8 s, YES | 8.6 s / ~4 s, YES |
| 12 | 210.4 s, -- | TIMEOUT(900s) | 79.6 s / 58.3 s, YES |
| 16 | -- | -- | 1953 s / 1474 s, YES (19,985 nodes — see below; the numpy cell was measured under CPU contention, true wall somewhat lower) |

CaDiCaL (reference):

| b | f=0.0 | f=0.5 | f=1.0 |
|---|---|---|---|
| 8 | 0.23 s, -- | 0.51 s, YES | 0.18 s, YES |
| 12 | 0.75 s, -- | 1.55 s, YES | 1.38 s, YES |
| 16 | 8.9 s, -- | 868.2 s, YES | 28.4 s, YES |
| 20 | 120.7 s, -- | TIMEOUT | 542.3 s, YES |
| 24 | TIMEOUT | -- | -- |

(`--` = cell not run; d_match=False at f=0 is EXPECTED: the control is
underdetermined, any nullspace member satisfies it.)

b=16 detail (`synthetictest/b16_probe.py`, past the 900 s sweep wall):
18,871 vars / 58,492 clauses, 19,985 nodes / 9,997 branch points,
max_depth=16, 98 ms/node, key recovered. Node-growth ratios per 4
bits: x8.06 (b8->b12), x16.0 (b12->b16) — the effective exponential
base GROWS (1.68 -> 2.0 per bit), so no constant-base exponential
fits: the family is super-exponential in this regime. Per-node cost
stays ~flat (86/85/98 ms), confirming the wall is node count alone.
Extrapolation puts b=20 at ~300k+ nodes (8h+): jacsat's practical
ladder ends at b=16 absent a node-killing breakthrough.

Walls: jacsat b=16 (beyond the 900 s sweep budget; 1953 s standalone),
CaDiCaL ~b=20-24. CaDiCaL's per-cell times are chaotic (8.9 / 868 /
28.4 s at b=16 across f) — single-seed CDCL on SAT instances; treat
cells as indicative, not monotone. The b=256 endpoint is ~2.7M vars /
~9.9M clauses — buildable, exponentially out of reach for every solver
on a full-mixing bug.

**The tree law** (`synthetictest/plant_probe.py`, planting true bit
values as unit clauses): on this family jacsat's tree is a
fixed-fraction sweep of the FREE KEY ENTROPY, independent of instance
width — nodes ~= 0.305 x 2^(free d-bits): b12 = 1249 (0.305x2^12
exactly), b16 = 19,985 (0.305x2^16 = 19,988), b12 d-high4 planted = 82
(0.305x2^8 = 78), b16 d-high5 planted = 632 (0.305x2^11 = 625). The
carry-chain width only sets per-node cost, not tree size. Position
asymmetry: known HIGH key bits remove a full factor of 2 each; known
LOW bits only ~1.7x each (b12 d-low4 = 240, i.e. 0.94x2^8 nearly
exhaustive) — the difficulty lives in the mod-n wrap coupling of the
high coefficients (only 1-5 of 12 coefficients s*2^j mod n are clean
shifts before wrapping; the "triangular" region is tiny). b8's 155
nodes VIOLATE the law upward (0.305x2^8 = 78): the width-8 xorshift is
nearly degenerate (shift-7 on 8 bits), so the small rung mixes worse —
the anomaly in the ladder is b8, not b16. At b7 the small-end
degeneracy turns fatal: pick_curve(7) = (p=79, n=67), but the 7-bit
xorshift (shifts 3/5/7 on 7 bits) fails nonce validity on 300/300
draws (289 geq_n, 11 dup) — no b7 instances exist, so b8 is the
ladder's smallest measurable rung. Nonce bits at f=1.0 are pure
linear ballast: planting 4 bits of each nonce (16 GF(2) equations on
12 d-bits) collapses the tree to 1 node — the basis pins d and the
fixpoint does the rest. CRT/Pohlig-Hellman surface: none — the toy
group orders are prime by construction (139, 3853, 21319 verified), so
the synthetic lab honestly models secp256k1's prime-order group.
Demo-grade consequence: partial key exposure amplifies exactly 2x per
known HIGH bit at both rungs measured.

**Value != guessability (carryfirst.py, 2026-12-07).** The plant data
and the branch-order probe are two halves of one law. Information
value: a known-TRUE high key bit halves the tree (2x/bit; low bits
1.7x). Search order (nodes vs native volume ordering; all cells
d_match=True):

| branch-first class | b8 | b12 |
|---|---|---|
| ctrl (native volume) | 155 | 1249 |
| d high bits | 334 (2.2x) | 6897 (5.5x) |
| d low bits | 166 (1.1x) | 2708 (2.2x) |
| carry wires | TIMEOUT(150s) | not run |
| wrap-quotient bits | TIMEOUT(150s) | not run |

Branching on high key bits FIRST is 2.2x worse at b8 and 5.5x worse at
b12 — the penalty GROWS with width; branching on the wrap-quotient or
carry wires first explodes the tree outright (a wrong quotient guess
stays unrefuted deep in the subtree); even low-first degrades from
noise at b8 (1.1x) to 2.2x at b12. Mechanism: propagation flows
LSB->MSB through the carry chains, so wrong LOW guesses are refuted
quickly and wrong HIGH guesses survive — the bits that would constrain
the most are exactly the bits that must not be guessed. Consequences:
(1) no positional branch restriction beats the volume heuristic, and
the margin WIDENS with width — the tree IS a d-entropy sweep,
order-insensitive in its exponential part; (2) external true-bit
information is worth exactly its position premium, and only external
information can collect it.

**Branch heuristics: CHB and lookahead (branch_cells.py, 2026-12-07) —
KILLED for this family.** The two strongest learning-free ordering
ideas from the CDCL/SLS literature, shipped as opt-in flags and
measured against the native volume heuristic (regression gate held:
7247/155/1249 byte-identical with flags off):

  family        base    CHB     lookahead (root / depth<2)
  rand3-100 s0  7247    3385    7247 (0 forced) / -
  rand3-100 s1  6017    2605    - / -
  rand3-100 s2  8009    4237    - / -
  ecdsa b8 s0    155      88      78 (3 forced) / 78
  ecdsa b8 s100   20      43      - / -
  ecdsa b8 s200   81     500      - / -
  ecdsa b12 s0  1249    1497    1249 (1 forced) / 1249
  ecdsa b16 s0 19985   19985    19985 (0 forced) / -

CHB (conflict-activity ordering without the clause database) halves
the refutation tree on EVERY random-UNSAT seed — on UNSAT instances
there is no satisfying leaf, so conflict-focused ordering shrinks the
refutation. On the ECDSA family it is seed-dependent noise trending
worse below the wall (the b8-seed-0 "win" 155->88 does not replicate:
20->43, 81->500 = 6x WORSE, 1249->1497 at b12) and EXACTLY nothing at
the wall: b16 is node-identical at 19,985. That parity is structural,
verified by a DECIDE_HOOK trace: the CHB and volume decision sequences
diverge on only 2 of the first 200 decisions and reconverge
immediately — the two orderings explore isomorphic trees. Mechanism:
the refutation ladder showed residual trees are EXACTLY 2^(f+1)-1
complete trees, and a complete tree's size is order-invariant by
construction; at b16 that structure dominates absolutely. Failed-
literal lookahead (warm-clone probes of the top-32 volume candidates,
both polarities; a dead polarity forces the opposite value) finds 3
forcings at the b8 root, 1 at b12, 0 at b16 — one deduction level
deeper than the fixpoint buys nothing where the wall lives. Synthesis:
on this family the tree is a d-entropy sweep and EVERY ordering lever
— positional, JW, conflict-activity, lookahead reduction — shuffles
the constant at small width and changes NOTHING at the wall; the
tree's size is order-invariant exactly where it is largest. CHB=False
and LOOKAHEAD_DEPTH=0 ship; the code stays as instrumentation for
future families (crafted/industrial UNSAT may behave like random
UNSAT).

**Signature-count mechanism (sigmech.py, 2026-12-07).** The sigcount
anomaly inverted: the tree law 0.305x2^b holds at sigs=4 at every
width (b16: 19,985 ~ 19,989 predicted), so the anomaly is sigs=2 at
b16 sitting 3.6-4.6x ABOVE the law, not sigs=4 below it. The mechanism
probe measured the candidate statics per (width, sigs) cell — basis
rank, root-fixpoint forcing split d/k/other, basis rows touching d
(d_rows), all WITHOUT full b16 solves. Result: every static is flat.
d_rows = b exactly at every (b, sigs); the root fixpoint forces ZERO
d-bits and ZERO k-bits at every cell (b12 x sigs 1..8, b16 x sigs
1..8); rank scales linearly with the nonce layer (~1540 rows/sig);
and at b12 the tree is EXACTLY 1249 nodes at every sig count 1..8
while wall scales 7.8s -> 190.7s — same tree, linear per-node cost.
No static property of the formula distinguishes the cells, so the b16
sigs=2 surplus lives purely in search dynamics: with only two k-chains,
wrong d-branches survive deeper before refutation (fewer independent
adder chains constrain the same d). The attribution cell
(decided/derived split at b16 sigs=2 vs 4) is the direct test.
Lab note: gen_instance's salt cap went 1000 -> 100000 (b16/sigs>=6
valid nonce chains are ~(n/2^b)^M_SIGS rare); the scan returns the
first valid salt, so all previously-succeeding instances are
unchanged — verified: b16/sigs=2 still d=11290 at seeds 0 and 1.

**Wrong prefixes die fast (prefix_refute.py, 2026-12-07).** The
complement of carryfirst: plant a COMPLETE wrong top half of d (true
bits flipped) and count the refutation subtree. b8: 33 nodes (0.21x
the full 155-node tree); b12: 127 (0.10x of 1249); cross-width — the
literal b8 key planted into b16's top 8 bits: 511 nodes (0.03x of
19,985). But "cheap" is relative: the refutation simply exhausts the
residual tree over the free low half (127 = 2^7-1 at b12 — see the
refutation ladder), and there are 2^(b/2) candidate prefixes, so
prefix enumeration sums to ~6.5x native. Synthesis: fixing high bits —
right OR wrong — always collapses the tree; the family's entire
hardness is not knowing WHICH fixed half is true. This answers the
"plant the b8 key into b16's top bits" question directly: a wrong
cross-width plant is cheap to falsify (511 nodes), but
cheap-per-hypothesis x exponential hypothesis count is the native
sweep in disguise.

**The refutation ladder (prefix_cliff.py, 2026-12-07).** Why not guess
the top bits ONE AT A TIME and prune each wrong guess as it lands,
reducing 2^b to 2^(b/2)? Measured: planting the true top k-1 bits plus
the k-th bit WRONG (the k-th guess of a high-first strategy, all lower
bits free) refutes in EXACTLY 2^(b-k+1)-1 nodes — the complete
residual binary tree over the free bits below, zero pruning. b8:
255/127/63/33 at k=1..4; b12: 4095/2047/1023/511/255/127 at k=1..6
(the k=6 cell matches prefix_refute's independent complete-prefix
measurement exactly; b8's k=4 deviates by 2 from formula at the
bottom rung). The solve, by contrast, costs 0.305x2^b because the
right path exits at the SAT leaf — a wrong guess never exits early.
Wrong guesses pay full fare; the right guess pays ~30%. The sequential
total is a geometric series ~2^(b+1), i.e. ~6.5x the native solve at
any width (b12 measured: 8081 vs 1249 = 6.47x; b8: 490 vs 155 = 3.2x,
or 6.3x against b8's tree-law value 78 — the known upward anomaly
again), matching carryfirst's 5.5x d-high-first penalty — the two
experiments are the same mechanism. There is no cliff where refutation
suddenly gets cheap: the "cheap" complete-prefix refutation is just
the ladder's last rung, and the ladder's first rung (2^b-1 nodes at
k=1) already exceeds the whole native tree. The mirror ladder
(lowcliff.py) closes the position question: the d-LOW ladder at b12 is
4095/2047/1023/511/255/127 — EXACTLY the high ladder rung-for-rung —
and nonce-prefix probes are position-nearly-free (k_0 bottom-4 wrong =
511 = 2^9-1 exact; top-4 wrong = 783: the nonce's top bits set its
magnitude vs n, coupling to the wrap quotient, so they resist
refutation more as width grows). There is no cheap end of the key, no
cheap side of the constraints, no cheap granularity. Corollary
answering "can a partial run harvest a few bits": NO — nothing is
root-forced (coremap), branch-local values are guesses, and CERTIFYING
even one bit costs the full refutation of its complement (b8 bit 0:
257 nodes > the 155-node full solve). A non-terminating run yields
zero certified bits; the wall is airtight.

**Signature count and the tree law (sigcount.py, 2026-12-07).** All
ladder cells to date use 4 signatures. Measured: sigs=1 is
underdetermined (d_match=False — the honest minimum-disclosure bound
is 2 sigs); b8 and b12 are sig-invariant (154/159/155 and 1249/1249 —
the nonce-layer churn coremap measured is wall-clock ballast, not tree
structure); but b16 BREAKS the invariance — 71,507 (seed 0) and
91,027 (seed 100) nodes at sigs=2 vs 19,985 at sigs=4, with only ~27%
cross-seed variance: the 3.6-4.6x effect is structural. More
signatures = more linear rows = deeper root forcing, and at width that
forcing starts paying in tree size. The tree law's 0.305x2^b constant
is therefore a sigs=4 measurement; the exponential sweep in free
d-entropy stands regardless. Per-node cost scales with clause-mask
width as expected (b8: 1.2s at 9,979 clauses vs 4.6s at 20,039 — same
155 nodes). Lab hygiene: gen_instance's salt scan aliases adjacent
seeds to the same instance (seed 0 == seed 1 at b16/sigs=2); use
strides >= 100.

**Incomplete search: WalkSAT on the clause set and on the GF(2) flat
(walksat.py, 2026-12-07) — KILLED.** The fair test of "an incomplete
method finds what the complete solver pays full fare for": classic
WalkSAT (coin-flip noise / greedy min-break), plus a jacsat-flavored
flat arm that searches only the affine flat of the consolidated XOR
basis (RREF pivots follow each free-coordinate flip, so the linear
skeleton stays satisfied on every step; free dims 3252/6572 at b8,
6224/12381 at b12). Engine validated on the rand3 alpha=3.0 control
(47 flips, instant). On the ECDSA family at 16 restarts x 200k flips:
ZERO solutions — b8 raw 3.20M flips/88.7s (closest 54 unsat, restarts
spread 54..83 around ~65), b8 flat 2.84M/120s (closest 152, ~190),
b12 raw 3.20M/95.6s (closest 162, ~190), b12 flat 2.54M/120s (closest
439, ~490) — while the complete solver needs 155 nodes (4.2s) and
1249 (56s). Every restart dies in the SAME basin (spread is a fraction
of the mean: one deep wrong minimum, not a scatter). The flat arm is
~3x WORSE than raw at both widths — pivot dragging halves flip rate
and the linear skeleton removes the clause slack local search feeds
on: jacsat's deduction machinery is actively hostile to descent.
Partial search buys nothing here either.

**Newton budget sweep (newton_budget.py, 2026-12-07).**
NEWTON_ACT_BUDGET x {512, 1024, 1536, uncapped} at b8/b12/b16: the
tree is IDENTICAL at every budget in all 8 completed cells (155 /
1249 / 19,985; the b16 1536 and uncapped cells are unrun). Uncapped at
b8 pays +1.1s for the root probe, which then fails to find an
improving step — the pre-cap profile reproduced. The budget is pure
wall-clock insurance; 512 stays.

**The LSB->MSB cascade (derivprof.py, 2026-12-07).** Decided-vs-derived
attribution per key bit (inertness asserted: 155/1249 exact). At b12
the decided set is exactly d0-d4 — first-known fractions 0.003 -> 0.016
in a clean staircase at depths 2/4/6/8/10 — and d5-d10 are DERIVED by
propagation immediately after the cascade passes their position; the
MSB (d11) is known at 0.00 of branch nodes and falls only at the leaf.
b8 is noisier but the same skeleton (d1-d4 decided, d5-d7 derived, d7
never held). The tree pays guesses for the low half of the key only;
the high half is propagation's dividend. This is the mechanistic
picture behind both the tree law (high-bit plants collapse the tree:
they hand the cascade its free half directly) and carryfirst (branching
high-first is suicide: you spend guesses where propagation would have
paid, and wrong high guesses are invisible until deep).

**Scale invariance: none above the gate library (selfsim.py,
2026-12-07).** Is the width-2b formula just the width-b circuit plus a
cancellable remainder? Three probes, three levels, one answer.
(a) Tiling: every width is built from the SAME six clause shapes, and
the canonical depth-2 local-context library stays small (235 -> 506
entries from b8 to b20) — but only 23% of b8's local contexts recur in
b16, and WL refinement goes 99.1-99.7% discrete in 19-24 rounds at
every width: the per-position constants fingerprint every site, so
there is no exact symmetry to quotient by. (b) Wrap coupling (pure
constant arithmetic): carries only flow up, so lsb(cD[j]) is the
shallowest output position key bit j touches — and the median
coefficient injects at bit 0, half of all key/nonce coefficients
inject below b/2, and clean unwrapped shifts decay with width (25% of
coefficients at b8 -> 12% at b20). No low cone decoupled from the high
key bits exists at any width. (c) Cancellation: planting the true LOW
half of d (what solving a smaller rung would hand you) derives
3.5-9.2k wires through the carry cascade and kills ~45-51% of clauses,
but the residual is ALWAYS exactly one connected component spanning
every surviving clause, is LARGER than the entire b8 formula (28.4k vs
20.0k clauses for b16-low8), and still contains the full unplanted
d-half (zero key bits derived). The HIGH-plant control derives fewer
wires (carry flow runs LSB->MSB, so high plants trigger less cascade)
and leaves a LARGER residual (33.1k clauses at b16) that is
nonetheless EASIER by the tree law (2x/bit vs 1.7x/bit): residual size
does not track difficulty — quotient determination does. Consequence:
no cross-width substructure, no cone cancellation, no ladder lifting
between independent instances; the only structure shared across widths
is the six-shape gate library.

**GF(2) lift completeness (skeleton_check.py, 2026-12-07).** Does the
bitmask lift lose linear relations the encoder knew about? No: the
rank of the emitted linear rows equals the rank of the basis
recover_xors rebuilds from the clause bitmasks alone — exactly, at b8
(3320 = 3320) and b12 (6157 = 6157) — and the union of the two adds
nothing. The lift is complete and sound: the adder sum bits lift
exactly, and the entire residual wall is the degree-2 carry majority,
invisible to GF(2) linear algebra by DEGREE, not by any flaw in the
lifting. The adder chains are coherent under the GF(2) view; the
nonlinearity is irreducible within it.

**Hybrid lazy-column store + the union wall cell (hybrid_ab.py,
2026-12-07).** jacsat.pack_cols packs dense bigint columns under a byte
budget and a CSR-backed lazy store above it (occurrence rows from CSR;
hot fixpoint masks materialized on demand; dense path byte-identical).
Equivalence: node-exact vs dense (155/155 at b8, 1249/1249 at b12) at
~1.7x wall on the lazy side; regression gate re-run green after the
edit (demo 6/6, 7247/155/1249). The wall cell: the b8 pubkey-union
formula (366,912 vars / 1,158,705 clauses) — 106.29 GB as dense
columns — packs in 9.8 s at 132 MB peak (806x). Standalone
differential plant-verify (counter BCP over the clause lists, seeded
with initially-unit clamp clauses; validated on the sig-only b8 plant,
6572/6572): the true key satisfies the ENTIRE union — pubkey circuit
plus four signature circuits over shared d — with 0 unsatisfied
clauses, all 366,912 vars assigned. The encoding is correct. Two
follow-on findings: (1) the first jacsat lazy cross-check EXPOSED a
real bug — the pubkey circuit emits 608 same-sign duplicate literals
(dupscan.py; every other family is clean), which desynced the lazy
row-wise cold build (literal counts) from planes_apply's per-var
decrements and stalled the fixpoint; fixed by normalizing duplicates
away in pack_cols (semantic identity; minimal repro verified both
directions; gate re-run green). (2) With the fix, the jacsat lazy
plant-propagate at union width did not complete within 3600s — a
single root fixpoint over 1.16M clause columns is the new wall: the
union wall has MOVED from memory (solved, 806x) to per-node wall-clock
at union width. The union SOLVE cell stays open pending a chunked or
incremental plane strategy for the lazy store.

Findings:
- The blowup is NODES, not per-node cost. 155 -> ~1250 nodes from b=8
  to b=12 (~8x over 4 bits, ~1.7x per added bit; single interval, so
  indicative) while ms/node FALLS (90 -> 74). Time(b) = nodes(b) x
  ms/node, and only nodes(b) grows exponentially.
- The tree is wide and shallow: max_depth grows ~1 per bit (9 -> 12)
  while nodes grow ~8x. Propagation on adder-chain CNF stays weak
  until most d bits are set (carries are nonlocal), so DPLL guesses
  near the root and fans out. Extrapolating (~1.7x nodes/bit, ~50-90
  ms/node) puts b=16 at roughly 10-12k nodes / the full 900 s cell —
  exactly the measured timeout.
- newton=1 and leaf=0 in every cell: the Jacobian probe fires once at
  the root and is budget-refused at depth, and the truth-table leaf
  never triggers.
- Per-node cost is flat-to-falling despite ~2x clause growth (ts is
  cheaper per node than xs at equal b: fewer vars/clauses -> cheaper
  bigint masks). Clause-side consolidation attacks the constant
  factor, not the exponent. The only known techniques that cut node
  explosion are conflict-driven pruning (learning) — measured a net
  loss on jacsat's home families, but adder-chain ECDSA is precisely
  the family where that trade may reverse. Untested here, kept off.

**External comparison: zizorobotics/pvsnp (UACD — degree-4 GF(3)
closure + greedy conditioning, a public P=NP claim)** — Apache-2.0
clone vendored at `pvsnp-github/` for reference (their repo, not ours;
do not commit as own work). Cross-bench via `cross_bench.py`, this
machine, both solvers single-threaded pure Python:

| cell | jacsat | pvsnp engine |
|---|---|---|
| their 100v/400c challenge (SAT) | 0.47 s, witness verified | 1622.6 s + 56.2 GB (their log; optimized unreleased build) |
| rand3 20v (SAT) | ~0.001 s | 2.45 s (27 probes) |
| tseitin 8/12/16/24 (UNSAT) | 0.0001-0.0006 s | 0.27 / 1.19 / 2.16 / 69.5 s |
| php_4 (UNSAT) | 0.0002 s | 0.28 s |
| php_5 (UNSAT, 20 vars) | 0.0003 s | UNDECIDED — degree-4 closure cannot refute |

Their published challenge witness re-verified VALID with their own
checker. The php_5 UNDECIDED is Razborov's polynomial-calculus degree
lower bound made concrete at 20 variables; Tseitin cost grows ~30x per
12 vertices (Grigoriev linear-degree bound biting). Their reference
encoder rejects clauses wider than 4 (degree budget). Their Lean
proofs cover soundness + polynomial fuel bounds, NOT fixed-degree
completeness: the Hajos completeness theorem is degree 3+k with k =
fold depth (unbounded), so the P=NP claim does not follow from the
verified artifacts. Suite scale: <=25 variables / <=16 vertices per
instance, 4,825 instances, good hygiene (independent ground truth,
hash-verified unchanged solver, witness double-checks).

**Extension variables / BVA driver (ab_extvar.py) — NEGATIVE.**
Greedy t=(la OR lb) introduction scored by bitmask pair co-occurrence
(gain = co-occurrences - 3 definition clauses). Result: ext=0 on EVERY
cell — the pair-gain driver found nothing to name. rand3 UNSAT curve
(n=60..150): node counts identical with/without (357 / 1107 / 7247 /
17679 / 116155 — exponential growth on the resolution-hard family
confirmed either way). ECDSA controls reproduced the blowup.py
baseline EXACTLY (155 nodes @ b=8, 1249 @ b=12 — determinism
self-check passed), BVA unchanged. Diagnosis: random 3-SAT pairs
co-occur ~2-3 times (gain < 1), and Tseitin gate CNFs introduce fresh
variables per gate, so no literal pair co-occurs 4+ times either.
Circuit structure is invisible to pair-co-occurrence scoring; a
semantic driver would be needed (propagation/gate-motif guided), which
is open research, not a known technique.

**Quad-collapse preprocessing (quadcollapse.py, ab_quad.py) — MIXED,
net loss at scale.** Encoder-driven degree-2 closure (Gemini's
pipeline, built on gate records the encoder already had): global GF(2)
RREF + quadratic gate-collapse fixed point. It does exactly what it
claims algebraically — b=8: 2178/3276 gates collapse, 32 merges, 2628
constants, vars 6572->3203, clauses 20039->9762, in 0.08 s; b=12:
3610/6264 collapse, vars 12381->6850, in 0.13 s. But the search tree
GROWS: nodes 155->282 at b=8 (net 1.7x FASTER on time, 6.6 s vs
11.4 s), nodes 1249->2875 at b=12 (net 1.33x SLOWER, 122 s vs 92 s).
Instance reduction != tree reduction: the rewrite eliminates exactly
the gate variables whose creation order gave DPLL a good branching
order. The node penalty grows with b (1.8x -> 2.3x), so it loses at
scale. KEPT as the nonlinear-core diagnostic (core fraction grows
32%->42% from b=8 to b=12 — the wall made visible); NOT kept as a
preprocessor in this substitution form. Side finding: a pure variable
relabeling swings node count +-12% on identical formulas (rand3 n100:
7247 vs 8119) — jacsat's branch ordering is order-sensitive;
simplify() therefore relabels in original variable order, and the
rand3 no-op control matches exactly (7247 = 7247).

**CUDA propagation core (jacsat_cuda.py, 2026-12-07) — SHIPPED, exact
parity, wins from b12 up.** The CPU per-node cost lives in _propagate's
Python-bigint plane math (memory-bandwidth C loops with us-scale
interpreter overhead per op — ~98 ms/node at b16). The CUDA port keeps
sat + the counter planes c0/c1/ovf + known/vals as uint64 word arrays
on device and runs the BCP fixpoint as staged word-parallel kernels:
one round = 5 launches in a single stream + ONE sync (status -> wide ->
extract -> force-check -> apply; extract/apply are unconditional
no-ops on empty masks, and a conflicted round's apply writes are
discarded by the caller's snapshot restore). Host keeps the GF(2) lazy
basis scan, root linear_step, Newton, leaf, branch scoring and CHB —
reused from jacsat. PARITY: BCP fixpoints are confluent and with LEARN
off the conflict clause id cannot affect tree shape, so the tree is
bit-identical — verified: rand3 n100 s0 7247 = 7247, b8 155 = 155,
b12 1249 = 1249 (nodes, verdict, witness all equal), b16 GPU-only
19,985 = the known CPU count, key recovered. SPEED (GTX 980, CC 5.2,
cupy-cuda11x; v1 multi-sync -> one-sync pipeline):

| cell | CPU | GPU v1 | GPU one-sync | speedup |
|---|---|---|---|---|
| rand3 n100 (m=426) | 0.83-1.0 s | 45.3 s | 18.8-21.1 s | 0.04-0.05x |
| ecdsa b8 | 4.2-4.5 s | 9.9 s | 5.6-6.3 s | 0.67-0.80x |
| ecdsa b12 | 54.5-56.2 s | 64.2 s | 37.5-40.5 s | 1.4x |
| ecdsa b16 | ~1953 s | — | 731.8 s | 2.7x |

The win scales with clause-mask width (W = m/64 words per plane):
small instances are launch-latency bound (rand3's 7-word planes never
amortize one ~66 us sync), so solve() auto-delegates <4096-clause
instances to the CPU path. The per-round floor is one sync; single-
instance DPLL is a sequential dependency chain, so the headroom left
on this GPU is batch-instance parallelism (many instances concurrently,
one block each), not more single-tree fusion. LEARN/MEMO/LOOKAHEAD are
not ported (off by default; documented in the module header).

## Verdict registry (kept / killed by measurement)

- KEPT: XOR basis consolidation; stateful counter planes; phase
  saving; delta-residual scoring; column-transpose `solve_null`;
  flat-Jacobian guard; NEWTON_ACT_BUDGET=512; HNP lattice stitch
  (Z-linear small-nonce relations; feasibility staircase measured);
  solve() stats hook (nodes/depth/newton/leaf counters);
  sample-occurrence branch scoring (exact same winner, ~12x fewer
  scored vars/node); incremental lazy basis scan via the transposed
  col index (st[6]; partial win — consolidated-basis density blunts
  it); occ-precomputed planes_apply with lit==0 skip; fused-pass rref
  (1.7x, identical output basis); bit-packed numpy rref (_rref_np,
  26x on the elimination, row/pivot-identical to the pure fallback —
  merged to main 2026-12-07, dispatch-guarded at >=256 rows);
  solve(use_xor=0) escape hatch for fat circuits where the recoverable
  XOR basis is O(rows x n) beyond feasibility (added for
  pubkey_union.py; default path unchanged, parity 7247/155/1249
  re-verified after the edit); hybrid lazy-column store
  (pack_cols/_ColStore/LazyCols: dense bigint columns under budget, CSR
  occurrence rows + on-demand hot-window masks above; node-exact at
  155/1249, ~1.7x wall lazy-side; packs the 106.29 GB b8 union formula
  at 132 MB, 806x — clears the pubkey_union representation wall;
  regression gate re-run green after the edit); pack_cols clause
  normalization (same-sign duplicate literals dropped — semantic
  identity; fixes the lazy cold-build desync the union wall cell
  exposed: 608 dup literals in the pubkey circuit stalled the fixpoint;
  minimal repro verified both directions, gate re-run green;
  dupscan.py keeps the family census honest); CUDA propagation core
  (jacsat_cuda.py: exact tree parity, 1.4x at b12, 2.7x at b16 on a
  GTX 980; auto-delegates <4096-clause instances to the CPU path);
- KILLED: clause learning (net loss + wrong verdicts); backjumping
  (same); PURE_JW branching (lost everywhere, 46x on rand150);
  union XOR rows (slower, no benefit); equivalence folding (profiled:
  nothing to win); exact k-plane transposed forcing (slower);
  triangular windowing (proved underdetermined, 2^w per window);
  the "triangular map is an easier wall" hypothesis (A/B: no map
  effect); BVA pair-gain extension driver (ext=0 on every family:
  nothing co-occurs often enough to name); quad-collapse as a
  SUBSTITUTION preprocessor (instance halves, tree grows back 1.8-2.3x
  — net loss at b=12; kept as the nonlinear-core diagnostic only);
  circuit-Jacobian branch voting (sound, cheap, and actively harmful:
  phase-extended gate violations are phantom signal — post-fixpoint,
  only placeholder phase bits are "violated"; sensitivity-ranked vars
  have near-zero propagation pressure; 155 -> 574/3603 nodes at b8);
  redundant addition of closure facts (node-IDENTICAL at b8 and b12:
  155/155, 1249/1249 — jacsat's root fixpoint already forces
  99.6-99.8% of the closure's constants, so the extra clauses are pure
  overhead; 1.6-2.3x slower); static linear-leverage branching (dead on
  arrival: RREF consolidation makes every primary unknown a pivot —
  lev==1 for ALL d/k/t bits, no separation to exploit);
  branch-candidate class restriction (synthetictest/classhook_sweep.py:
  d-only = 152/2716 nodes at b8/b12 — wash then 2.2x worse; k-only =
  >20x explosion at b8; dk-only = node-identical at b12, i.e. the
  volume heuristic never leaves d+k anyway); positional branch
  restriction (carryfirst.py: carry-wire / wrap-quotient-first explode
  past the cell budget at b8; d-high-first is 2.2x worse at b8,
  growing to 5.5x at b12; d-low-first degrades 1.1x -> 2.2x — no
  positional ordering beats native volume, and the margin WIDENS with
  width; see "Value != guessability"). CONCLUSION: on this
  family the branch heuristic is not the bottleneck — the tree IS
  focused guessing on the primary unknowns, and the k-bit churn is
  intrinsic to the instance, not heuristic waste; scale-invariant
  cancellation across widths (selfsim.py: the six-shape gate library
  is shared, but WL refinement is 99%+ discrete at every width, the
  median key coefficient injects at bit 0 so no low cone exists, and
  the residual after a true half-plant is one connected component
  LARGER than the whole smaller rung — no substructure to cancel
  into); sequential high-bit pruning and wrong-prefix shortcuts
  (prefix_refute.py + prefix_cliff.py: a wrong k-th high guess with f
  free bits below refutes in EXACTLY 2^(f+1)-1 nodes — the complete
  residual tree, zero pruning; the ladder 255/127/63/33 at b8,
  4095/2047/1023/511/255/127 at b12 sums to ~2^(b+1) = ~6.5x the
  native 0.305x2^b solve at any width, matching carryfirst's 5.5x;
  the right guess exits at the SAT leaf, a wrong guess never exits
  early — that asymmetry IS the search cost); low-end pruning
  (lowcliff.py: the d-low ladder is EXACTLY the d-high ladder
  rung-for-rung at b12 — 4095/2047/1023/511/255/127 — and nonce
  prefixes are position-nearly-free: bottom-4 = 511 = 2^9-1, top-4 =
  783 via the wrap coupling; no cheap end of the key exists);
  incomplete local search (walksat.py: raw WalkSAT and the GF(2)-flat
  arm both score ZERO solutions in 16 restarts x 200k flips at b8/b12
  — floors ~65/~190 unsat raw, ~3x worse flat — while the complete
  solver needs 155/1249 nodes; engine validated on the
  alpha=3.0 control; the carry-chain landscape is a local-minima
  trap); Newton budget widening (newton_budget.py: node-identical in
  8/8 cells at b8/b12/b16 — 155/1249/19985 at 512 through uncapped;
  the root probe runs when allowed and fails, costing wall-clock only;
  NEWTON_ACT_BUDGET=512 stands);
  conflict-activity ordering and lookahead probing (branch_cells.py:
  CHB halves every random-UNSAT tree — 7247->3385, 6017->2605,
  8009->4237 — but is seed-noise trending worse on ECDSA: 155->88 luck,
  20->43, 81->500, 1249->1497, and EXACTLY node-identical 19,985 at
  b16 (DECIDE_HOOK trace: 2 divergent decisions of the first 200, then
  reconverged — isomorphic trees; consistent with the refutation
  ladder's exact 2^(f+1)-1 complete residual trees: at the wall the
  tree size is order-INVARIANT); march-style failed-literal lookahead
  forces 3 root vars at b8 (155->78), 1 at b12, 0 at b16; ordering
  shuffles the constant at small width and changes nothing at the
  wall; ships CHB=False, LOOKAHEAD_DEPTH=0);
  GF(2)-lift incompleteness hypotheses (skeleton_check.py: no gap —
  recovered-basis rank equals emitted-row rank EXACTLY at b8 and b12,
  union adds nothing; the lift captures 100% of the linear skeleton
  and the residual wall is the degree-2 carry fabric by degree, not by
  any flaw in the lifting); nogood caching
  (ab_memo.py — veto-only: 0 hits on rand3/b8/b12: dead patterns
  never recur as completed assignments; almost-match forcing: halves
  the rand3-UNSAT tree 7247 -> 3545 nodes at 2.8x per-node cost, and
  is INERT on ECDSA — b8: 1 force / 153 nodes, b12: 0 forces / 1249
  nodes; recurrence on that family lives at gadget level, already
  internalized by the fixpoint; ships MEMO=False, MEMO_FORCE=False);
  clause-set consolidation via mask ANDs (synthetictest/dupcheck.py:
  0 tautologies pos[v]&neg[v], 0 exact duplicates on ecdsa b8/b12 and
  rand3 — the encoders emit tight clause sets; m-width irreducible);
  support-mask unit walk (sup[c] per-clause var masks: interleaved
  A/B at b8 min 9.85s vs 9.75s — WASH: one AND on a cold ~800B mask
  per unit clause vs ~2.5 shifts on the hot known int; reverted);
  deep full linear step (ab_lindepth.py: LIN_DEPTH 1..6 all give
  EXACTLY 155 nodes at b8, 1249 at D in {1,2,3} at b12 — forcing is
  already complete at every depth; pure overhead; ships LIN_DEPTH=1);
  Block Wiedemann / Block Lanczos Krylov linear algebra (Gemini
  proposal, rejected on measurement without implementation: jacsat's
  RREF is a ONE-TIME setup consolidation — 0.37 s at b8 post-numpy —
  not the per-node wall; the consolidated basis is DENSE by design, and
  Krylov methods win only on sparse static cores; they also cannot
  serve the per-node incremental forcing role — batch-only, no
  incremental updates, no conflict cores. Revisit trigger: a sparse
  static XOR core with n > 50k AND evidence the GF(2) forcing there is
  not already complete — LIN_DEPTH measurements say it is);
  fat-circuit union cells UNDER DENSE STORAGE (pubkey_union.py:
  column-bigint memory is O(n x m/64) — 24.91 GB at b=7/793k clauses,
  pack() swaps). WALL CLEARED at pack level by the hybrid store
  (hybrid_ab.py: the b8 union — 366,912 vars / 1,158,705 clauses,
  106.29 GB dense estimate — packs at 132 MB peak, 806x; encoding
  validated end-to-end by differential plant-verify: the true key
  satisfies the full pubkey+sig union with 0 unsat). The jacsat lazy
  propagate at that width exceeds 3600s for a single root fixpoint —
  the union wall has MOVED from memory to per-node wall-clock; the
  union SOLVE cell stays open pending a chunked/incremental plane
  strategy for the lazy store;
  pseudo-Boolean column lifting on factoring (pb_factor.py: residual
  bounds + lowest-column parity via the new pb hook — WASH, 0-3%
  nodes across 7 cells, forced=0 everywhere; the one 6.7x cell was
  seed luck, exposed by a 5-semiprime distribution check; baseline
  nodes at fixed width span 146x across N so single cells are
  meaningless on this family; the pb hook is KEPT as opt-in
  infrastructure).

