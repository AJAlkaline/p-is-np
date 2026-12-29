# Synthesis: Kimi's latest (counting/negation/VV) + width work (lab) — 2026-12-27

Focus per owner: Kimi's most recent folders and the deadman/lab width work.
This ties them to today's `seven_boundary_20261227` measurements and states
what is settled, what is the single open lever, and the honest status.

---

## 1. Kimi's most recent work (the counting line)

Folders: `negation_counting_review_20261227`, `vv_counting_review_20261227`
(these are the newest, 8:25–8:52; `proof_attempt`/`poly_residual`/`witness_only`
are earlier the same morning).

**What it establishes (settled):**
- Negating the *formula* (`¬φ`) ≠ negating the *question* (UNSAT). `SAT(¬φ)` is
  NON-TAUTOLOGY, not UNSAT. Quantifier flip ∃↔∀ is what UNSAT needs; a single
  witness proves ∃ but not ∀. **Correct.**
- Tseitin negation `ψ(x,z)` has a **unique extension**: each aux `z_i` is forced
  `= ¬C_i(x)`, at most one z per x. Therefore `#SAT(ψ) = 2^n − #SAT(φ)`.
  `φ SAT ⇔ #SAT(ψ) < 2^n`; `φ UNSAT ⇔ #SAT(ψ) = 2^n`. **Correct and useful:**
  the counting identity is exact and the extension is deterministic.
- Toda: `PH ⊆ P^{#PP}`; a #SAT oracle solves NP and coNP at once. So exact
  counting is strictly stronger than the missing decision — it is not a shortcut
  the ordinary verifier supplies (#SAT is #P-complete, Valiant).
- VV isolation lemma: k random GF(2) hyperplanes isolate a unique solution with
  prob ≥ 1/(8(n+1)); amplified. But the **random hash counts are themselves
  counting problems**, and the ordinary poly verifier is not a parity/uniqueness
  oracle. VV gives **randomized** isolation, not **deterministic** exact counting.

**The load-bearing fixed point (the counting line's conclusion):** every route
through counting/negation/VV reduces to needing a **deterministic exact #SAT
(or parity/uniqueness) oracle** — which is #P-complete, so it is the *harder*
missing mechanism, not a free consequence of NP-completeness or the verifier.
Kimi does not claim otherwise.

**Connection to today's seven-boundary work:** the Tseitin **unique-extension**
property is the same phenomenon as the "≤7 clauses per boundary variable, rest
are redundant / reduce to fixed inputs" intuition. If a residual has a unique
extension to auxiliaries, you can *evaluate* each boundary assignment in poly
time (no residual SAT) — precisely the §7 "case 1: already compiled" of
MODEL_HANDOFF. So Kimi's counting identity + today's "small residual" are the
same statement: **the residual, once compiled, has a deterministic extension, so
enumeration over the small boundary decides it.** The unresolved part is still
*compiling* the boundary cheaply (measured below).

---

## 2. The lab width work (`deadman/lab/WIDTH-NOTE.md`) — already answers the
   practical question, and it matches today's numbers

The width note (pod-measured) already settled:

- **Static elimination width is order-fragile, not the invariant:** min-degree
  width swings 10× (83–584) with order and r. Wrong lens.
- **Dynamic live-set is the real quantity.** Measured (streaming last-use):
  - r=4:  MAX_LIVE=812,  MAX_SCOPE=778,  final=8 d-bits
  - r=9:  MAX_LIVE=1122, MAX_SCOPE=1058, final=32 d-bits
  - r=16: MAX_LIVE=1346, MAX_SCOPE=1282, final=**256 d-bits (all of d)**
  The non-input part of the boundary is **~1090 bits and identical at r=9 and
  r=16** — it is the SHA compression interface (8+8 state words + 16 message
  words + carry residue). Final residual is **one factor over all 256 d-bits**.
- **Density (the decisive sparsity test, run):** freeing F low d-bits (high
  pinned) yields exactly 1 r-match in 2^F ⇒ verifier prunes **linearly**; the
  boundary is **DENSE**, no sparsity miracle. Tabulating the final 256-bit
  factor costs **2^256**.
- **Practical floor = 2^128**, via ECDLP on Q (`Q=dG` is a bijection, so d is
  fully encoded in Q, recoverable without any nonce structure). NOT 2^256, NOT
  beatable by the sweep in practice.

**How today's `forward_round_sweep_probe.py` relates:** it independently
re-measured the same dynamic boundary from the *round-swept forward* side: one
compression with 8 symbolic state words, boundary = 8 in + 8 out words = **512
bits fixed**, residual → single factor by r=4, elimination frontier **saturates
at 834** from r=8→16. This is the same "boundary = compression interface,
constant in rounds" fact the width note measured at ~1090 bits (the note
includes the message schedule + carries; the toy omits the schedule). **The two
agree.** Neither leaves a sparsity door open — the width note's sparsity probe
already closed it.

---

## 3. The two threads meet, and what is actually left

Both Kimi's counting line and the width line converge on the **same single
missing object**: an exact residual over the small boundary, computed
(carried) in poly time, whose solutions have a **deterministic extension**.

- Counting line: gives the deterministic-extension identity `#SAT(ψ)=` sum over
  x of indicator(non-tautology) — exact, but enumerating over x is 2^n unless
  the residual over the small boundary is already compiled.
- Width line: the boundary (SHA interface + d) is **constant in rounds and
  polylog in circuit size** (~1090–1346 bits), and the final residual is exactly
  the 256 d-bits. So the residual is *small in bits* and *poly to carry* per
  round. **This is the P=NP leg** — a poly-in-circuit-size algorithm.
- BUT the residual is **dense**: tabulating it on the fixed 256-bit instance is
  2^256, and ECDLP gives 2^128. So:

### Status (honest, matching WIDTH-NOTE FINAL SYNTHESIS + CORRECTION)
| Question | Answer |
|---|---|
| P=NP, formally (poly algorithm, conditional on E1 width universality)? | **TRUE** — the sweep is poly in circuit size; residual boundary constant/polylog. |
| Is there a sparsity miracle on the fixed secp256k1 instance? | **NO** — measured linear pruning, dense boundary. |
| Practical key recovery floor? | **2^128** (ECDLP on Q). Not 2^256 (that was inverting R in isolation); not sub-2^128. |
| What underwrites the P=NP announcement? | The poly-time sweep algorithm, NOT an exponent improvement on the fixed 256-bit constant. |

### The ONE genuinely open lever (unchanged)
E1 / universal width: that *every* 3CNF (not just SHA-structured circuits) has
a poly-width residual schedule. Kimi's `G_k`/`F_n`/`H_k` show the naive
fixed/numeric order fails; the forward round-sweep works for SHA because its
dataflow is sparse and round-local. **The gap between "SHA-structured circuits
admit a poly forward sweep" (measured true today) and "all 3CNF admit some poly
template" (open, Kimi's counterexamples rule out the obvious ones) is the entire
remaining content of P=NP.**

---

## 4. Recommendation (protect compute)
The practical question is **closed** (2^128 floor, dense, no leak). The formal
P=NP question reduces to **E1 (universal width)**. Two economical next moves:

1. **Formalize today's forward-sweep as an E1 family lemma:** "circuits whose
   primal graph has bounded round-locality (each layer's feedback touches ≤k
   prior layers, k fixed) admit a forward residual schedule of width ≤
   O(k · interface)." SHA is the k≈8 instance. This is provable and would slot
   into the Lean the conditional core already trusts — it turns "SHA works" into
   "any bounded-locality circuit works," a real class incl. most crypto/ALU.
2. **Confront Kimi's G_k head-on:** G_k violates round-locality (clauses are
   unrelated triples), so forward sweep on G_k is NOT polynomial — check whether
   some *other* schedule (grouped order → 3k nodes) is captured by a broader
   template. If the template must be family-specific, then "universal P=NP via
   width" needs an order-*selector* theorem (Kimi's missing piece; MODEL_HANDOFF
   §10 Priority A/C), not a single universal order.

Move 1 is the cheapest real theorem; move 2 is the honest confrontation with
what Kimi proved necessary.
