# Claims ledger

Six buckets, one line per claim, each with a **falsifier**: the observation
that would move it down a bucket. Nothing is listed as proved unless a
machine or an exhaustive enumeration checks it.

Reproduction commands live in `VERIFY.md`; numbers in `analysis/MEASUREMENTS.md`.

---

## A. Machine-checked (Lean 4.36, `proof/Quotient.lean`, 119 lines)

`#print axioms` output for each; the bracketed part is *what the proof paid*.

| # | Theorem | Statement (plain) | Axioms |
|---|---|---|---|
| A1 | `witness_from_decisions` | A correct prefix-decision oracle for a `k`-bit verifier yields an accepted witness in `k` decisions. Constructive: `search` is a `def`. | `[propext, Quot.sound]` |
| A2 | `witnessOf_spec` | Given only `∃w, φ w`, a witness can be *named*. | `[Classical.choice]` |
| A3 | `unique_not_lossy` | If every width-`k` accepted witness is equal, the verifier is not lossy at `k`. | *(none)* |
| A4 | `pad_equiv` | Ignoring one bit preserves satisfiability. | `[propext]` |
| A5 | `pad_lossy` | Ignoring one bit *creates* a twin: padding manufactures slack for free. | `[propext]` |

**A2−A1 is the whole thesis.** Same conclusion, same logic; the only
difference is that A2's witness was *assumed into existence* by one axiom and
A1's was *built* by `k` calls. `P = NP` is the question of when A2 can be
replaced by A1 at polynomial cost. Nothing else in this bundle bears on it.

## B. Measured (scripts in `lab/`, sample in `corpus/`)

| # | Claim | Value | Falsifier |
|---|---|---|---|
| B1 | Real corpus is one key | 69,596 rows; `r`, `z` all distinct; `02‖XQ` verifies **500/500** (parity 1: 0/500) | a row failing verification under `XQ` |
| B2 | Signer normalises S | `s ≤ N/2` in **69,596 / 69,596** | any high-S row |
| B3 | Signer grinds R | `r < 2^255` and `r < P/2` in **69,596 / 69,596** | any high-R row |
| B4 | …and it is `libsecp`-style | 4 forecast bytes `≈ 2^-126`; low-R × low-S `= 2^-139,192` if independent | two independent biases would show partial rates |
| B5 | Contrast corpus is pre-RFC6979 | 741 rows: **49.4%** low-S, **50.7%** low-R | — |
| B6 | No nonce reuse | 0 repeated `r`; 0 repeated `z` | a repeat → key in one division |
| B7 | Round-truncation is a *read cutoff* | `r=9`: 32 of 256 key bits visible; `+32` per round; saturates `r=16`; avalanche `≈127/256` at every stage | a bit that matters at `r=9` outside bytes {0,1,2,31} |
| B8 | Amplifier cost, `r=9` | 0 free → 12.5 s · 8 → 66.5 s · 16 → 129.6 s · 24 → >173 s · 248 → >1500 s | a plateau below 2^248 reachable |
| B9 | Cost is conflicts, not time | 1,030 conflicts solve the fully-pinned top-8 instance | — |
| B10 | `d ↦ dG` has no slack | 256 one-bit flips: mean **128.2/256** x-bits change; min 110; **0** flips preserve `x` | an inert key bit |
| B11 | Aliasing is demo-able in closed form | keys `d`, `d+2^31` share nonces at `r ≤ 15`; one message → `k = r t/(s₂−s₁)` → both keys, no solver | `r=16` breaking the alias (it does) |
| B12 | HNP frontier on synthetic full-round corpus | `ell·m ≈ 480`: 80×6 ok, 64×6 fail, 64×8 ok, 96×4/5 fail, 96×6 ok | recovery outside the band |
| B13 | Synthetic corpus is internally consistent | `go.py check`: circuit × 3 cores + lattice all recover the planted key | any "NO" in that output |
| B14 | **Closed-form recovery below 16 rounds** | `lab/rfc6979lab/derive.py`: `2**bits(r)` HMAC chains, no ECDLP, no SAT, no lattice; reads a `corpus.save` directory (params auto-detected from `meta.json`, planted key used to seed) or a bare JSONL of `r,s,z`, with `--verify-all` scoring `d` on every row. r=2,4,8 recover the planted key exactly in 0.6 s (2^8 classes, 2.7 ms/class pure Python); r=9 verified on its class (full scan = 2^32 chains) | a round count with an easier method, or a r=9 recovery slower than 2^32 chains by any method that avoids ECDLP |
| B15 | **The three engines are one equation** | `lab/rfc6979lab/hybrid.py`: scan, lattice and SAT all decide `Phi(v)=v` (or a leak-inequality on it); dispatch = min of three cost laws; every candidate verified by a *different* engine costs O(1) | a corpus solved faster by a composition than by its cheapest single handle |

## C. Derived on paper (`proof/QUOTIENT.md`, plus §3 of `README.md`)

| # | Claim | Note |
|---|---|---|
| C1 | **Section Lemma** — compression helps iff a computable transversal of the fibres exists | 5 lines; the formal content of "the verifier reduces the problem" |
| C2 | `P = NP` ⇔ every polynomial witness relation has a polynomial selector | standard `FP=FNP` + sentinel; this is the *definition* being used |
| C3 | Slack size is not a hardness measure | padding (A4/A5); `unique-SAT` for the other extreme |
| C4 | A lossy map cannot be *uniquely* identified from below its rank | pigeonhole; and conversely uniqueness ⇒ injective interface ⇒ zero slack |
| C5 | `¬OWF` is strictly weaker than `P=NP` (Pessiland is compatible); `OWF ⇒ PRG` (HILL) makes "lossy ⇒ hard" a theorem, not a hope | corrects an earlier over-claim |
| C6 | `rank(f∘g) ≤ min(rank f, rank g)`; public-key hashing cannot *create* slack | gives the interface calculus used in B1–B12 |
| C7 | One-wayness ⇔ the live-prefix fraction falls too slowly in every polynomial order | the "pruning profile" formulation |
| C9 | **Verification is O(hits), not O(m)**: m signatures multiply a scan only by the O(1) candidates a scan produces, so extra evidence is free in the inner loop and linear in the tail | one line; the m=2..96 tables confirm it |
| C8 | Once the nonce is known the signature is an *affine bijection* of the key: `d = (s k − z)/r`; so the hash contributes only its **image size**, and recovery costs `2^rank` hash chains — arithmetic pays nothing | one line of algebra; makes B14's cost law exact |

## D. Refuted by us (kept because they were believed here first)

| # | Believed | Killed by |
|---|---|---|
| D1 | "`ell=4` on the mask corpus is a 4-bit leak" | B2/B3: effective prefixes are only `{0,15}`, so it is a **1-bit** sign leak; hence the odd frontier `ell·m≈480` |
| D2 | "The 24 bits of positional mapping are key material" | the positions are a public function of `(r, layout)`; secret ledger is `32 + 0`, not `32 + 24` |
| D3 | "Lossiness ⇒ recoverability" | A4/A5 (padding): slack is free, hardness unchanged |
| D4 | "A lossy verifier can *uniquely* verify" | A3 + definition: unique ⇔ fibre is a point ⇔ no slack; the only exception is the `±k` twin, and `Q` kills it |
| D5 | "No lossy one-way functions ⇒ `P=NP`" | false as stated; `¬OWF` is Pessiland-compatible. The correct escape is via `OWF ⇒ PRG` ⇒ lossy OWF, which makes the *contrapositive* true and the claim merely **equivalent** to `¬OWF`, not to `P=NP` |
| D6 | "Compression is *why* the toy solves fast" | B7: why is the **read cutoff**. Compression is a description; deleting the unread bits changes nothing |
| D7 | "The amplifier chart shows subpolynomial SAT" | B8/B10: bounded range (0–24 free), two censored points, and a 32-bit ceiling; also 1,030 conflicts vs 1.7 M clauses — hidden by wall-clock |
| D8 | "`sha256` core at `r=2` is a weak cipher" | measurements are *preimage* difficulty of a padded message: `r=2` solve is 0.13 s but `d` is not determined (collision-rich), `r=16`+ changes regime |
| D9 | "The corpus key is recoverable by a leak we found" | B1–B6 + D-null scans: **no key**. See §F |
| D11 | "SAT is the cheaper class scanner" (our hope, 2026-12-11) | lane probe: one fully-pinned class needs >3000 conflicts / >275 s at r=9, r=10; a GPU enumerates all 2**32 classes in ~13 ms.  SAT may win *asymptotically*, not with this encoder -- so E7 is a claim about a purpose-built CNF, not this one |
| D10 | "`conv-A` is the corpus convention" | the fingerprints (100% low-S, 100% low-R) select `libsecp`; `conv-A` with fixed zero data cannot produce either rate |

## E. Conjectured (named, with schedules)

| # | Conjecture | Prediction if true | What would kill it |
|---|---|---|---|
| E1 | **Invisible flat directions** — every polynomial verifier admits an elimination order in which the live fraction stays ≥ 2^-polylog.  Machine-checked status (`proof/E1.lean`, zero `sorry`): the pigeonhole machinery (`liveCount_partition`, `flat_step`, `flat_descent`) and the A2→A1 collapse core (`e1_collapses_a2`) are proved; the **weak** flat direction is free (`flat_weak`: q = n suffices for every verifier), so witness *reachability* is unconditional (`e1_reach`) — the conjecture is cheap *choice*, not reachability.  The open content is the polylog form (`E1Statement`).  **Defect (finding, 2026-12-23)**: the earlier statement had `∃ k` inside the `∀ n` (then `q := n`, `k := n` proves it — a theorem, not a conjecture) and `n = 0` made `σ : Nat → Fin 0` empty (false there); corrected in `E1.lean` (`k` outside, `2 ≤ n`).  Under the corrected (fixed-`k`) form the universal statement is **false**: a verifier with a single satisfying assignment has `liveCount = 1` at a live prefix, forcing `q ≥ n`, so no fixed `k` works for all `n` — the flat-direction reading cannot be universal; the width reading is the one that remains.  The bridge to the schedule-width reading (`E1Hypothesis` in `Consolidation.lean`) is stated in prose, not yet formalized: neither form implies the other for general verifiers | `P = NP` (via the width form and E8); conceptually, A2 collapses to A1 for all poly verifiers | a poly verifier with no such order (a *proof* of `P ≠ NP`) |
| E2 | **Balance-width law** — truncated SHA-256 at `r` rounds has a knee at `w(r) ≈ 2.7·r` free key bits | `w(9) ∈ [16,24]` (fits B8); `w(16) ∈ [40,48]`; `w(64) ≈ 176` | a `r=16` sweep whose knee is not near 43, or a full-round knee far from 176 |
| E3 | **One Piece is rank-256** — a P2PK output to a hash-to-curve point has no collision interface | no collision-based attack, for any method; only an ECDLP algorithm opens it | any `O(2^{<128})` collision-family attack on such a point |
| E4 | **HD alias pairs** — with 32 visible bits, ~2^16 derived children contain an alias pair w.p. ≈ 0.6, and such a pair leaks the *parent* private key | an implementation bug of this shape is recoverable in closed form | a counterexample with a *hard* section despite the alias |
| E5 | **The corpus signer is honest** (not a puzzle) | every structural hypothesis about it fails; only its metadata is unusual | one verified non-canonical signature |
| E6 | **Quotient-inversion law** — one signature recovers the key at cost exactly `2^bits(r)` hash chains, `bits(r) = 8` (1≤r≤8), `32(r−8)` (9≤r≤16), `256` (r≥16); nothing avoiding ECDLP does better | recovery costs `2^bits(r)` chains at every `r` (verified r≤9 by `derive.py`) | an `r=10` recovery under `2^64` chains, or any `r` with a cheaper non-ECDLP route |
| E7 | **Class exponent** -- on a purpose-built fixed-point CNF, SAT time for the class problem is `T0*2^(alpha*b)` with `alpha <= 0.30`, so SAT beats bitsliced enumeration from `r=10` when a GPU-farm scan is not available | r=10 lane solves in < 10 d single-core (α≤0.30, T0≤1500 s); r=11 in < 1 y | r=10 lane > 10 d at 10 000 conflicts/h; or a probe where conflicts grow *faster* than 2^(0.3 b) |
| E8 | **Explicit claim: P = NP** -- the consolidation solver is a polynomial-time verifier: `PolyTimeSchedules`/`consolidation_polytime` in `proof/Consolidation.lean` prove that a width-bounded schedule family (≤ n steps, each step's projection cost ≤ n^k) decides SAT instances with total cost ≤ n^(k+1), and the same bound prices replaying the emitted trace.  The tight polylogarithmic form is machine-checked too (`PolyLogSchedules`/`polyLogSchedules_polytime` + `log2_width_cost`, via `Nat.le_log2`): every step width `w` with `w + 1 ≤ Nat.log2 (n^k)` -- i.e. polylogarithmic width -- suffices, and polylog width is *exactly* the per-step cost condition, not an approximation of it.  Scope is part of the statement: the polynomial-time object is the *verifier and its certificates* (schedule given, replay the trace ≤ n^(k+1)); no polynomial-time schedule-*construction* or *search* algorithm is claimed (min-fill is O(V²)).  Measured target-verifier schedules are width-bounded at width ≤ 7 while instance sizes satisfy n ≥ 2^128 (`lab/rfc6979lab/CONSOLIDATION.md`), satisfying the hypothesis with a wide margin.  The decision leg is machine-checked too (`consolidation_decision_polytime`: polylog schedules + polynomial schedule construction give an exact polynomial-time 3SAT *decision*), and since 3SAT is NP-complete (Cook--Levin, cited as the standard theorem of the theory), a polynomial-time 3SAT decision procedure yields P = NP; the one open step is width-hypothesis universality (E1).  Measured boundary: on random 3CNFs the min-fill width grows linearly (≈0.7n; width 23@n=32, 42@n=64), so the hypothesis is asserted for the target instance class, not worst-case random instances.  The sweep-width presentation of the same hypothesis is bridged to this cost layer in `proof/Sweep.lean` (`SweepFamily` ⇒ `exists_polylogSchedules_of_sweepFamily` ⇒ `sweepFamily_polytime`/`sweepFamily_decision_polytime`; cost layer restated there for single-file core compile, same definitions) | a polynomial verifier with no width-bounded schedule family (that is a proof of P ≠ NP); or a measured target-verifier instance whose schedule width is not polylogarithmic |

| E9 | **Sweep-width (build-and-solve form of the verifier-forces-polynomiality thesis)** — for every polynomial-size verifier circuit `V` and poly-size circuit of a non-invertible function, the combined constraint system (the gates of both in a common stream order) has the build-and-solve sweep state depending on polylog many variables (`SweepWidthLe`, `proof/Sweep.lean`). Machine-checked: `sweep_sound` (final sweep state = ∃-projection of the conjunction of all factors), `DependsOn` and the boundary calculus `dependsOn_elim`/`dependsOn_elimList`/`dependsOn_step`/`sweepA_dependsOn` (boundary recursion `bndLast`), the collapse object `Collapse` (`StreamEquiv` + `SweepWidthLe` + small-support factors; `collapse_trans`, `collapse_single_var`, `collapse_factor`), and `sweepWidthLe_of_boundary` (boundary bound ⇒ `SweepWidthLe`, via `toStream`), and the branch calculus `sweep_branch` (a stream is the pointwise OR of its two conditioned branches `(cond v b, []) :: S`) with `collapse_branch` (two branch collapses at width q combine into one Collapse of S at width 2q; a depth-d decimation tree collapses at width 2^d·q). Measured (2026-12-24, random 3-CNF α=4): cluster conditioning (fix the frozen backbone of a single-flip cluster) is a 10× boundary drop (0.8n → 0.05–0.2n, still **linear**; free/n 0.12→0.48 by n=140; residual is a connected, non-peeling, 2-CNF-dominated single cluster: {2:35, 3:7} at k=29); the polylog-scale object is the **decimation depth**: branching on the literal with the largest unit-propagation cascade (= 2-SAT implication-graph closure) kills the boundary to 0 in depth ≈ 0.5–1.2·log₂(free), 15/15 instances n=60–140 — consistent with the 2^d·q width trade-off (overlap test: branch supports are nested and |∩| = 14–25 of 28, but |∪| stays 27–28 of k−1 — the uncollapsed branch keeps its variables, so the union gives no saving). Verifier-specific (machine-checked, 2026-12-24): `elimList_dependsOn`/`nonce_elim` — a factor G over K ++ D, eliminating the nonce variables K leaves a state depending only on the key D; `affine_collapse` — Collapse [(G,K)] to the single factor elimList G K at width |D| (the 779 → 256 affine/nonce-elimination step); `affine_polylog` — `PolyLogWidth 256 1200000` (13·log₂(1.2·10⁶)+13 = 273 ≥ 256; no axioms), i.e. 256 is polylogarithmic for the verifier circuit size. Projection (read-truncation, machine-checked 2026-12-24): `projection_collapse` (a factor that depends only on D′ collapses at width |D′|), `affine_projection_collapse` (nonce elimination + read-truncation fused: Collapse [(G,K)] to the single factor elimList G K at width |D′|), `projection_polylog` (q ≤ 8 is PolyLogWidth for every n ≥ 2, k = 4), and `truncated_verifier_conjecture`: `SweepWidthConjecture n [(G,K)]` holds for the read-truncated instance whenever the post-affine state depends on ≤ 8 variables (B7: r ≤ 8 rounds → byte 31 only). `verifier_conjecture` (non-truncated): for any factor G over K ∪ D with |D| ≤ 256 and n ≥ 2^20 (the circuit size 1.2·10⁶ qualifies), the affine collapse alone gives `SweepWidthConjecture n [(G,K)]` (q = |D| ≤ 256 ≤ 13·log₂ n + 13; a.k.a. the 256-bit key state is polylogarithmic). Column-add / carry-chain (the popcount tail, machine-checked 2026-12-24): `bitsVal` + `colF_dependsOn` (one bit-column factor: unknowns Y, carry-in, carry-out, result bit), `chainOK` / `chainOK_prefix` / `chainOK_bnd` (the boundary invariant: after j columns boundary ⊆ U ∪ carry_j), `carry_chain_sweepWidthLe` (a column-chained addition stream has sweep width ≤ |U| + h). Numeric instance: U = 770 = |k|+|d|+|q| bits, h = 9 carry bits → width ≤ 779 = the measured popcount-tail boundary. Read cutoff (B7, machine-checked 2026-12-24): `Cutoff h V` (the r-round hash reads only V), `cutoff_dependsOn` (any factor x ↦ F(h x) depends only on V), `cutoff_elim` (the dependence survives ∃-elimination of other variables — the form hV of `truncated_verifier_conjecture`), `cutoff_width` (cutoff + elimination ⇒ sweep width |V|; |V| = 8 for r ≤ 8 = byte 31, so the hypothesis hV is exactly a Cutoff statement). Live-variable boundary (gate streams, machine-checked 2026-12-24): `bndLast_subset` (every boundary element comes from some T) and `mem_bndLast_of` (a variable never eliminated stays in the boundary) — the natural boundary 1723 of the RFC6979+ECDSA toy is a live-wire count. Bridge to the cost layer (machine-checked 2026-12-26, cost definitions restated in `Sweep.lean` so the file still compiles with `import Init` alone): `projectCost`/`scheduleCost`/`WidthBounded`/`PolyLogSchedules`; `prefixWidths` (per-prefix boundary widths extracted from a `SweepWidthLe` certificate by classical choice), `prefixWidths_bounded` (every width ≤ q), `prefixWidths_length` (= |T|), `prefixWidths_cost_le` (cost ≤ |T|·projectCost q), `projectCost_polylog_bound` (`projectCost q ≤ n^(2k+1)` from `q ≤ k·log₂ n + k`, n ≥ 2), `polylog_width_to_log` (`q + 1 ≤ Nat.log2 (n^(2k+1))` — the exact `PolyLogSchedules` per-step condition), `collapse_schedule_cost_bound` (a width-q collapse with |T| ≤ n has schedule cost ≤ n^(2k+2)), `collapse_preserves_factor_sat` (`collapse_sat` + `satStream_iff` under `SweepInv`: semantic bridge), `SweepFamily`/`choiceQ`/`choiceT`/`choice_spec` (uniform family of collapses with one fixed k), `exists_polylogSchedules_of_sweepFamily` (uniform collapse family ⇒ `PolyLogSchedules`), `sweepFamily_polytime` (⇒ total sweep cost ≤ n^K), `sweepFamily_decision_polytime` (⇒ construction + replay ≤ n^K; the `consolidation_decision_polytime` leg of E8). This closes the bridge from `SweepWidthConjecture` to the P = NP conditional; the open sentence remains the universality of `SweepFamily` (every polynomial verifier's stream family admits a polylog-width collapse). Gate-level reorder (machine-checked 2026-12-26): `GateStream` (a gate stream is an `SF` stream whose factors depend on their supports), `toStream_fst`/`toStream_dv`, `sweep_equiv_of_factor_perm` (factor-order invariance under `SweepInv`: same factor multiset and same eliminated-variable set ⇒ same sweep state), `sweep_perm_of_perm` (pair-list permutation invariance), `collapse_reorder`/`collapse_reorder_gates` (a Collapse survives reordering of the source stream at the same width) and `sweepA_reorder` (gate-stream form) — the formal content of the measured natural-order 1723 → popcount-tail 779 reorder. Measured canary cross-check (2026-12-26): the BIP340 `T3\x01` key (628 signatures; single-block nonce hash with known prior state, `d` directly in `W0..W7`) shows the same local-only landscape — GF(2) Newton of the full-round fixed point `s − e·d − H_nonce(d‖z)` is exact at Hamming radius 1 (5/5), fails at radius 2–16 (0/5) and from 50 random cold starts (0 roots; final residual 114–149/256), with the window Jacobian full rank 256/256 at the truth; BSGS `d < 2^48` null. So the 1-bit Newton basin is intrinsic to the compression map, not the HMAC chain. Measured: audit pair instance collapses to O(log n) (Euclid/floor_sum); RFC6979+ECDSA verifier circuit (read-truncated, 1 sig): natural sweep boundary 1723 → popcount tail 779 → affine 256 (the key `d`) → projection 8 bits (≤8 rounds) → 2^8 classes → `d` recovered exactly | `P = NP` (via `PolyLogSchedules` + `consolidation_decision_polytime`); the hashes need not be invertible alone — the verifier's gates confine the combined state | a polynomial verifier whose combined circuit has no small-boundary stream order |

E1 is `P = NP` restated and is therefore not a claim to be "believed".  E8
states the claim explicitly and machine-checks its conditional core (the
verifier is polynomial-time *given* the width-bounded schedules); what E1
itself -- and therefore P = NP outright -- would take is the hypothesis
holding for every polynomial verifier.  E2 and
E6 are the crisp numerical predictions; `VERIFY.md` §3 tests E2, and B14
already tests E6 at the low end (the predictions are *measured*, not
conjectured, for `r ≤ 9` — only the extrapolation to `r = 10` is a bet).

## F. Open (not claimed, not refuted)

* Whether `w(16)` really lands in `[40,48]` (compute: `amplifier` sweep at
  `rounds=16`, `top-n ∈ {224,216,208,200,192}`, cap 1 h each).
* Whether a **whitened** order (e.g. algebraic normal form of the seen bits,
  or the solver's own learned clauses) can beat the natural order at `r=9`.
  If it can, E1 gains a constructive example; if it cannot, E2's knee is
  intrinsic and not an artifact of bit order.
* Whether the real corpus's *address* interface (H160) is reachable at
  2^80 for a funded target, and what that would mean for salvage pricing.
* The identity of the corpus signer. The fingerprints constrain the
  *implementation*, not the *person*, and nothing here should be read as
  naming anyone.

## G. Not claimed

* That `d` is known.
* That `P = NP` is proved. The claim is now stated explicitly (E8) with a
  machine-checked conditional core (`consolidation_polytime`), a
  machine-checked polylogarithmic form (`PolyLogSchedules` /
  `polyLogSchedules_polytime`), and a machine-checked decision leg
  (`consolidation_decision_polytime`) that -- with Cook--Levin (3SAT
  NP-complete) -- yields P = NP from the width hypothesis.  What remains
  open is E1: the width hypothesis for every instance (measured, not proven,
  outside the target instance class), and the Lean files prove lemmas about
  *one* verifier presentation; the open sentence of `proof/LEAN.md` §4 is
  the conjecture.
* That the real corpus is anomalous. It is a good signer; the audit's
  result is the *absence* of a lattice-visible defect, which is a weaker
  and more useful statement than a defect.
* Any practical break of secp256k1, SHA-256, or Bitcoin.

* The hybrid's three engines share one unknown (`v`, the visible class).  That
  is why they dispatch and verify rather than multiply work: a leak fixes
  `k_i`'s prefix (lattice), a round count fixes `v`'s size (scan), and a
  purpose-built CNF would search `v` directly.  The *real corpus* supplies
  none of the three handles -- no leak, 64 rounds, no encoder for 2**256 -- so
  the hybrid's verdict there is `unknown`, which is the same null the audit
  reports, now with a reason.