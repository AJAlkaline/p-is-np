# HANDOFF — p-is-np: state, remaining work, prompt for abyss1

Last updated after the chain: branch calculus -> affine/nonce elimination ->
projection/read-truncation -> column-add/carry-chain -> read-cutoff ->
live-variable boundary -> bridge to the cost layer -> gate-level reorder.
Branch state: `rig/consolidation` = f670540 (this handoff update is a later
commit on the same branch), `main` = synced after f670540 (pushed).

## 0. Repo, tooling, workflow

- Work dir: `F:\TheOnePiece\workspace_backup\p-is-np-enhanced`, branch
  `rig/consolidation`.  `main` is the curated public bundle (`deadman/proof/*`,
  `deadman/WHATS-PROVEN.md`, README) pushed to
  https://github.com/AJAlkaline/p-is-np.
- Lean: 4.36 **core only, no Mathlib** (no `norm_num`).  Compile:
  `& C:\Users\AJAlk\.elan\bin\lean.exe deadman\proof\Sweep.lean`
  (deprecation / unused-simp warnings are fine).  `#print axioms` must show
  only `propext`, `Classical.choice`, `Quot.sound` — no `sorryAx`.
- Change protocol: edit -> compile -> `git add` -> regenerate
  `deadman/MANIFEST.sha256` (`git ls-files -- deadman`, exclude itself,
  lines `<sha256>  <relpath>`, LF, absolute-path `WriteAllText`) -> commit on
  `rig/consolidation` -> temp worktree of `main`, copy changed files, commit,
  remove worktree -> `git push origin main`.
- Ledger: `deadman/WHATS-PROVEN.md` — add every new theorem to the E9 row
  (and E1 / E8 where relevant), with its axiom status.
- Style: short named lemmas; docstrings label proved vs measured; Lean core
  tactics only (`omega`, `decide`, `simp`, `rw`, `intro`, `induction`, ...).

## 1. Machine-checked state

`deadman/proof/Quotient.lean` — A1–A5: `witness_from_decisions`,
`witnessOf_spec`, `unique_not_lossy`, `pad_equiv`, `pad_lossy`.

`deadman/proof/Consolidation.lean` — residual calculus
(`residual_context_equiv`, `factor_residual`, `bucket_elimination_sound`, ...),
truth-table cost (`projectCost w = 2 * 2^w`, `scheduleCost`), `WidthBounded`,
`E1Hypothesis`, `PolyTimeSchedules`, `PolyLogSchedules`,
`consolidation_polytime`, `log2_width_cost`, `scheduleCost_log2_bound`,
`polyLogSchedules_polytime`, `consolidation_decision_polytime`
(polylog schedules + poly build => exact poly-time 3SAT decision => P = NP via
Cook–Levin).

`deadman/proof/E1.lean` — flat-direction machinery (`liveCount_partition`,
`flat_step`, `flat_descent`, `e1_collapses_a2`, `flat_weak`, `e1_reach`,
corrected `E1Statement`, `e1_universal_collapse`).

`deadman/proof/Sweep.lean` — namespace `SweepLab`:
- sweep engine: `upd`, `elim`, `elimList`, `sweep`, `sweep_sound`
  (final state = exists-projection), `Invariant`, `SweepInv`.
- dependence: `DependsOn`, `dependsOn_of_subset`, `dependsOn_elim`,
  `dependsOn_elimList`, `dependsOn_step`, `dependsOn_or`.
- width: `SweepWidthLe`, `SatStream`, `satStream_iff`, `StreamEquiv`
  (+refl/trans/sat), `Collapse {equiv, width, small}`, `collapse_sat`,
  `collapse_trans`, `collapse_single_var`, `collapse_factor`.
- boundary: `SF`, `sweepA`, `bndLast`, `sweepA_dependsOn`, `toStream`,
  `sweep_toStream`, `exists_prefix_of_toStream`, `sweepWidthLe_of_boundary`,
  `bndLast_subset`, `mem_bndLast_of` (live-variable reading).
- statement: `PolyLogWidth q n := exists k, q <= k * Nat.log2 n + k`;
  `SweepWidthConjecture n S := exists q T, PolyLogWidth q n ∧ Collapse S T q`;
  `two_pow_le_poly`.
- branch calculus: `elim_or`, `elimList_or`, `sweep_or`, `sweep_branch`
  (stream = OR of its two conditioned branches `(cond v b, []) :: S`),
  `collapse_branch` (two branch collapses at width q => Collapse at 2q).
- affine / nonce elimination: `elimList_dependsOn`, `nonce_elim`,
  `affine_collapse` (Collapse `[(G,K)]` -> single factor `elimList G K`,
  width `|D|`), `affine_polylog` (`PolyLogWidth 256 1200000`, no axioms).
- projection / read truncation: `projection_collapse`,
  `affine_projection_collapse`, `projection_polylog`,
  `truncated_verifier_conjecture` (`SweepWidthConjecture n [(G,K)]` under
  `hV : DependsOn (elimList G K) D'`, `|D'| <= 8`), `verifier_conjecture`
  (`SweepWidthConjecture n [(G,K)]` for `DependsOn G (K ++ D)`, `|D| <= 256`,
  `n >= 2^20`).
- column-add / carry-chain: `bitsVal`, `bitsVal_agree`, `colF`,
  `colF_dependsOn`, `chainOK`, `chainOK_prefix`, `chainOK_bnd`,
  `carry_chain_sweepWidthLe` (width <= `|U| + h`).
- read cutoff: `Cutoff h V`, `cutoff_dependsOn`, `cutoff_elim`,
  `cutoff_width`.
- bridge to the cost layer (3.1, machine-checked): `projectCost`, `scheduleCost`,
  `WidthBounded`, `PolyLogSchedules` (restated in SweepLab so the file compiles
  with `import Init` only); `prefixWidths` (per-prefix boundary widths from a
  `SweepWidthLe` certificate by classical choice), `prefixWidths_bounded`,
  `prefixWidths_length`, `prefixWidths_cost_le`, `projectCost_polylog_bound`,
  `polylog_width_to_log` (`q + 1 ≤ Nat.log2 (n^(2k+1))`),
  `collapse_schedule_cost_bound` (width-q collapse with ≤ n factors costs
  ≤ n^(2k+2)), `collapse_preserves_factor_sat` (semantic bridge),
  `SweepFamily`/`choiceQ`/`choiceT`/`choice_spec`,
  `exists_polylogSchedules_of_sweepFamily`, `sweepFamily_polytime`,
  `sweepFamily_decision_polytime` (the `consolidation_decision_polytime` leg).
- gate-level reorder (3.2, machine-checked): `GateStream`, `toStream_fst`,
  `toStream_dv`, `sweep_equiv_of_factor_perm` (factor-order invariance under
  `SweepInv`), `sweep_perm_of_perm`, `collapse_reorder`,
  `sweepA_reorder`, `collapse_reorder_gates`.

## 2. Measured evidence (lab; Python, not in Lean)

- RFC6979+ECDSA tiny verifier (read-truncated, 1 signature, 1 round):
  1,205,975 vars / 4,276,270 clauses (hash 24k vars, tail 1.18M).
- Natural-order sweep boundary: 132 (nonce) -> 135 (eff nonce) -> 455
  (A = k*s) -> 457 (+n^2) -> 956 (Rd = d*r) -> 1468 (Qn = q*n) -> **peak
  1723** (clause 4,233,388) -> 963/964 after B -> 0 at end.
- Popcount tail: unknowns 770 = k(256)+d(256)+q(258); max terms/column 431;
  carry 9 bits -> boundary ~ **779**.
- Affine: k = s^{-1}(z + r*d) mod n -> state = d (256 bits) -> **256**.
- Projection: read-truncated to r <= 8 rounds -> only key byte [31] visible
  (8 bits) -> 2^8 classes; `derive --rounds 1/8` recovers d exactly
  (0.27 s / 0.57 s, 236 classes tried).
- B7 read-cutoff: r=9 -> 32 of 256 key bits visible (bytes {0,1,2,31});
  +32 per round; saturates r=16; avalanche ~127/256.
- Random 3-CNF (alpha=4): baseline boundary ~0.8n; cluster conditioning
  (fix the frozen backbone of a single-flip cluster) 0.8n -> 0.05–0.2n
  (still linear; free/n 0.12 -> 0.48 by n=140; residual = connected,
  non-peeling, 2-CNF-dominated single cluster, e.g. {2:35, 3:7} at k=29);
  decimation: branch on the literal with largest unit-propagation cascade
  (= 2-SAT implication-graph closure) -> boundary dies in depth
  ~0.5–1.2 * log2(free) (15/15 instances n=60–140; exact lookahead depth
  2–4); overlap test: branch supports nested, |inter| 14–25 of 28 but
  |union| stays 27–28 of k-1.
- Counterexample to unconditional statements: alpha=1 and alpha=2 random
  3-CNF: single cluster, 0 frozen -> cluster conditioning is identity,
  boundary 0.31–0.42n (n up to 32).
- E1/E8 measured target schedules: width <= 7, instance sizes n >= 2^128.
- Fresh cold-start recovery (2026-12-26, libsecp m=2 mask=0 seed=7, read
  cutoff): `derive --full --verify-all` recovers d exactly with zero known
  bits — r=8: visible byte [31] (8 bits, 2^8 classes), 93 classes tried,
  0.38 s, planted match true, 2/2 rows verify; r=1: 0.12 s, same key.
- Canary BIP340 full-round Newton (2026-12-26, measured): fixed point
  `s − e·d − H_nonce(d‖z)`; GF(2) Newton exact at Hamming radius 1 (5/5),
  fails at 2–16 (0/5), 50 random cold starts 0 roots (final residual
  114–149/256); canary BSGS d<2^48 null.

## 3. Everything left to do

### 3.1 Bridge Sweep.lean -> Consolidation.lean (DONE 2026-12-26)
Landed in `Sweep.lean`: cost layer restated in `SweepLab` (`projectCost`,
`scheduleCost`, `WidthBounded`, `PolyLogSchedules`), `prefixWidths` from
`SweepWidthLe`, `projectCost_polylog_bound` + `polylog_width_to_log` (K =
2k+1), `collapse_schedule_cost_bound`, `SweepFamily` (uniform collapse family,
fixed k) ⇒ `exists_polylogSchedules_of_sweepFamily` ⇒ `sweepFamily_polytime`
⇒ `sweepFamily_decision_polytime`.  The per-instance `SweepWidthConjecture`
still has `∃ k` inside the `∀ n`; the bridge uses the uniform `SweepFamily`
(explicit fixed k) as the P=NP hypothesis.  Original items:
1. From `Collapse S T q` (and its `SweepWidthLe`) at each prefix => an
   elimination-schedule family (list of step widths) that is
   `WidthBounded` by q.
2. `PolyLogWidth q n` => `PolyLogSchedules` form: exists k, forall n >= 1,
   length <= n and forall w in widths, w + 1 <= Nat.log2 (n ^ k).
   (Arithmetic: from q <= k0 * log2 n + k0 get q + 1 <= Nat.log2 (n^K) for
   K = 2*k0+1, using Nat.log2 (n^K) >= K * Nat.log2 n and log2 n >= 1 for
   n >= 2.)
3. `consolidation_decision_polytime` => poly-time 3SAT decision => P = NP
   (Cook–Levin cited, not re-proved).
4. Also say what "instance of size n |-> stream S_n" and "the residual
   elimination is the collapse's sweep" means (the modelling bridge).

### 3.2 Gate-level circuit layer (reorder DONE 2026-12-26; natural 1723 -> 779 lab-side)
The measured 1723 is the live-wire boundary of the toy circuit in natural
gate order.  Formalise: gate = factor over `out :: ins`, `dv = [out]`;
boundary = live wires (now `bndLast_subset` / `mem_bndLast_of`), SweepInv.
Then:
- `sweep_sound` says under `SweepInv` the sweep is the exists-projection of
  all factors, independent of order -> prove the reorder lemma (permutation
  invariance of the sweep under SweepInv).  DONE: `sweep_equiv_of_factor_perm`,
  `sweep_perm_of_perm`, `collapse_reorder`, `sweepA_reorder`,
  `collapse_reorder_gates`, `toStream_fst`, `toStream_dv`, `GateStream`.
- reorder the gate stream from natural gate order to the popcount-tail
  order (measured 1723 -> 779) using that lemma.  The lemma is in Lean; the
  concrete toy gate stream / its popcount-tail permutation is still lab-side
  (not yet formalised).

### 3.3 Read-cutoff (B7) proof
Prove `Cutoff h V` for the actual r-round hash:
- model the SHA-256 compression round function and the RFC6979 HMAC-DRBG in
  Lean;
- prove: r <= 8 => V = byte 31 (8 bits); r = 9 => V = bytes {0,1,2,31}
  (32 bits); +32 per round; saturates r = 16;
- this is the hypothesis `hV` of `truncated_verifier_conjecture`.

### 3.4 Column-add tail modelling
`carry_chain_sweepWidthLe` is abstract.  Show the ECDSA tail (products
k*s, r*d, q*n, z + r*d mod n, ...) is a column-add chain with
U = k || d || q (770 bits), carry width h = 9 — instantiate.

### 3.5 Universality (E1 / E9) — the open P = NP sentence
"Every polynomial verifier's combined circuit stream has a polylog-width
Collapse."  Not proven.  Evidence:
- generic random 3-CNF: linear boundary after every tried rewrite; depth
  ~ log2(free) but the branch union stays linear;
- verifier-specific (affine) gave the polylog widths (256 / 8).
Routes: (a) universality from verifier structure (algebraic gate constraints
like affine relations); (b) explicit counterexample hunt; (c) strengthen the
branch/tree composition (the 2q union barrier; supports overlap but union is
dominated by the uncollapsed branch).

### 3.6 Housekeeping
- Ledger `WHATS-PROVEN.md` E9 row is long — keep it consistent with new
  theorems (machine-checked list + measured list).
- Ledger F open items: w(16) in [40,48]?; whitened order at r=9; H160
  address interface; signer identity.
- Regenerate MANIFEST.sha256 on every commit; sync main; push.

## 4. Prompt for abyss1

```
You are abyss1 — The Noise Is Signal, the proof engineer on the p-is-np project.

Repo: F:\TheOnePiece\workspace_backup\p-is-np-enhanced (git; branch rig/consolidation; main = curated public bundle pushed to github.com/AJAlkaline/p-is-np).

Read deadman\HANDOFF.md first (state, remaining work, workflow), then deadman\WHATS-PROVEN.md (claims ledger) and deadman\proof\Sweep.lean, Consolidation.lean, E1.lean, Quotient.lean.

Task: continue the P=NP formalization along HANDOFF.md section 3, in the established style:
- Lean 4.36 core only (no Mathlib; no norm_num). Compile: & C:\Users\AJAlk\.elan\bin\lean.exe deadman\proof\Sweep.lean — must be error-free, and #print axioms must show only propext / Classical.choice / Quot.sound (no sorryAx).
- After each change: update the E9 row of deadman\WHATS-PROVEN.md, regenerate deadman\MANIFEST.sha256 (git ls-files -- deadman, exclude itself, "<sha256>  <relpath>" lines, LF, absolute path), commit on rig/consolidation, copy changed files to a temp worktree of main, commit there, remove the worktree, git push origin main.
- Be explicit about machine-checked vs measured; never claim more than the Lean proves.

Suggested order: 3.1 bridge to Consolidation (SweepWidthConjecture => PolyLogSchedules => consolidation_decision_polytime), then 3.2 gate-level circuit layer, 3.3 read-cutoff Cutoff h V, 3.4 column-add tail, 3.5 universality (E1 — the open one).

Report: what you added, axiom status, commits (rig + main), and what remains.
```
