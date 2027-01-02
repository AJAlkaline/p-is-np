# unlimited_sword

Hybrid solver for ARX-style Boolean circuits (modular add / rotate / xor /
and) combining

* a **2-adic Hensel ladder** that turns lifted integer congruences into F₂
  rows one precision level at a time,
* a **local Coppersmith shift-row resolver** (shift family → Boolean
  idempotence reduction → centred bounds → LLL → Howgrave-Graham → kernel
  extraction) for non-linear residuals in a few variables,
* a **pseudo-Boolean store** (lifted adders without carry variables,
  McCormick envelopes, parity rows lifted from F₂), and
* an **incremental bit-parallel F₂ Gaussian elimination** store,

bridged through a shared trail and driven by DPLL search when propagation
stalls.  Pure Python, no dependencies (`fpylll` is used for LLL if present).

```
pip install -e .[dev]
python -m pytest -q
python examples/arx_demo.py
python benchmarks/bench.py            # add --hard for the key-recovery family
```

## Layout

| file | role |
|---|---|
| `unlimited_sword/poly.py` | multilinear integer polynomials over 0/1 vars (`y² = y` built in) |
| `unlimited_sword/gf2.py` | Store B: fully-reduced incremental F₂ RREF on int bitsets, with a column index so back-elimination touches only rows containing the new pivot; `affine_relations` turns a solution set into parity rows |
| `unlimited_sword/pb.py` | Store A: bounded-integer linear constraints with slack/bound propagation; lifted adders, McCormick AND, parity-with-σ |
| `unlimited_sword/lattice.py` | Euclidean echelon basis + integral LLL (Cohen 2.6.7) |
| `unlimited_sword/coppersmith.py` | shift family `2^{r(t-i)} y^α g^i`, centring `y = z + ½`, HG short-vector filter, kernel root extraction, enumeration fallback |
| `unlimited_sword/circuit.py` | gate builder producing the polynomial / F₂ / PB views |
| `unlimited_sword/layered.py` | **layered recursive lifter**: incremental residuals + level buckets, advancing the whole circuit one 2-adic lift at a time |
| `unlimited_sword/engine.py` | `UnlimitedSword`: lifter-driven propagation + bridge + DPLL |

## How the engine propagates — the layered lifter

The core (`layered.LayeredLifter`) treats precision level `k = 0, 1, 2, …`
as a **matrix layer**, exactly the composed step operator
`T_k : x^{(k)} ↦ x^{(k+1)}`.  It repeatedly attacks the *lowest* level that
still carries information:

1. assemble the mod-2 Jacobian rows of **every** gate whose residual sits at
   that level into one F₂ system — this is `J_F(x^{(k)}) y ≡ −F(x^{(k)})/2^k
   (mod 2)` across all gates at once;
2. solve it in Store B, and for any non-affine residual in ≤ `lattice_max_vars`
   variables call `coppersmith.resolve` and inject the F₂-affine relations its
   Boolean root set implies (unique root ⇒ unit rows);
3. fix the forced bits and recompute the frontier.

Crucially each gate advances at *its own* valuation: a linear adder keeps
valuation 0 and re-emits an affine row every time one of its bits is fixed
(the carry ladder), while a deep AND gate stays dormant until its inputs
resolve.  Everything is incremental:

* **Residuals** are mutable term maps with a `var → monomials` index, so
  fixing `y_j = b` visits only the monomials containing `y_j`.
* **The 2-adic valuation** (`level`) is maintained without rescanning terms —
  insertions can only lower it, deletions raise it monotonically.
* **Levels are bucketed**, so the frontier is popped in O(1), not found by a
  scan.
* **Store B** drains newly-created unit rows from a queue and uses a column
  index for back-elimination.

Net effect: one full lift ladder costs **O(sum of gate sizes)** term
operations instead of O(depth × circuit).  (Measured: 3n+1 term touches for
an n-bit adder, and near-linear wall-clock up to n≈512 — see below.)

Around the lifter, Store A (PB) propagates slack on the lifted adders /
McCormick rows, lifter assignments are mirrored into it, and short F₂ rows
are lifted back as `Σ x_j − 2σ = b`.  When nothing changes, branch (DPLL).

## What the experiments showed

**Design-note instances reproduce.** The 4-bit `((x+y)<<<1) ^ z = out` case
(y=6, z=5, out=3) recovers x=13 with zero decisions; the AND variant yields
exactly the 4 solutions {0, 1, 12, 13}.  The shift family for
`g = 4y₂ + 8y₃ + 4 (mod 16)`, `t = 2`, matches the rows in the note and the
lattice-kernel path alone returns `(y₂, y₃) = (1, 1)`.

**The closed-form determinant condition in the note is not reliable.**
`Σ (r·i + d·i + |α|) > r·t·ω` evaluates to *false* on the note's own
worked example, yet the exact Howgrave-Graham test (3 of 4 LLL vectors
below `N/√ω`) succeeds.  The code reports both (`gemini_bound_ok`,
`log2_det`, `log2_hg_bound`) but only trusts the exact check, and falls
back to enumeration (labelled `method="enumerate"`) when the kernel is not
one-dimensional, so answers are always correct.

**The Coppersmith path only engages on non-linear gates.** A lifted adder is
a *linear* integer polynomial, so for pure ARX (add/rotate/xor) the Hensel
ladder never produces a non-linear residual and `coppersmith_calls` stays 0.
The lattice is exercised by AND/OR/multiplication gates (and by the
AND-mixer benchmark).

## Benchmark (Python 3.11, Windows, single core)

Time to first solution, best of 2–3 runs; "decisions" = DPLL branches.

| family | n=8 | 16 | 32 | 64 | 128 | 256 | log-log slope |
|---|---|---|---|---|---|---|---|
| xor-round, propagation only | 0.4 ms | 1.3 | 2.3 | 3.1 | 6.3 | 29 ms | **1.12** |
| 4 stacked xor-rounds | 1.7 ms | 3.7 | 12 | 28 | 98 | 310 ms | **1.5** |
| and-mixer, first of 2^k solutions | 4 ms | 16 | 23 | 104 | 556 | 2434 ms | **1.8** |
| x, y unknown: x+y and x^y known | 2.8 ms | 6.8 | 24 | 108 | 420 | 2672 ms | **2.0** |

The two propagation-only families are now **near-linear** (the layered
lifter rewrite took xor-round from slope 1.7 to 1.12 and cut 4-round xor
from 3.0 s to 0.31 s at n=256).  The two *search* families stay ≈ quadratic
because each DPLL decision snapshots the whole lifter state (O(circuit)); a
trail with undo would make that O(changes) and is the next optimisation.
Decisions grow linearly in n (one per undetermined bit); none backtracks
more than ~n/3 times.

Isolated lift-ladder scaling (one n-bit adder, both inputs fixed, sum
lifted — the pure recursive-lifting cost with no search):

| n | 64 | 128 | 256 | 512 | 1024 | 2048 | 4096 | 8192 |
|---|---|---|---|---|---|---|---|---|
| time | 1.0 ms | 2.0 | 4.2 | 9.2 | 26 | 66 | 190 | 574 ms |
| term touches | — | — | — | — | — | — | — | exactly 3n+1 |

Linear (×2.0–2.1 per doubling) through n≈512; the drift to ×3 past n≈2⁴ is
the big-integer word-width O(n/64) factor in the F₂ row masks, not the
lifter.

Key recovery (one key word reused across R generic ARX Feistel rounds,
known plaintext/ciphertext) is the hard family:

| R | n=8 | 10 | 12 | 14 | 16 |
|---|---|---|---|---|---|
| 4 | 8 dec / 0.02 s | 21 / 0.28 | 21 / 0.24 | 6 / 0.06 | 15 / 0.23 |
| 6 | 28 / 0.19 s | 616 / 5.0 | 2395 / 22 | 1682 / 18 | 26 285 / 416 |
| 8 | 46 / 0.6 s | 616 / 12.5 | timed out (>500 s) | | |

Component micro-benchmarks:

| component | scaling observed |
|---|---|
| `GF2System.add_row`, N rows × N vars | N^2.0 total (per row ∝ rank × N/64 words) |
| `coppersmith.resolve`, ω = 2^u, r=8, t=2 | 0.4 ms (u=1) · 1 ms · 4 ms · 48 ms · 0.49 s (u=5) · 2.5 s (u=6); ≈ ω^4.9 |

## Complexity — the honest answer to "is it O(n)?"

It depends which part, and the honest decomposition is the useful answer:

* **The lifting scaffold is O(n).**  After the incremental rewrite
  (`layered.py`), advancing the full lift ladder costs work proportional to
  the total gate size, not depth×circuit.  Isolated and instrumented on an
  n-bit adder (fix both inputs, lift the sum): **exactly 3n+1 term touches**,
  and wall-clock scaling of ×2.0–2.1 per doubling up to n≈512 (slope ≈1.05,
  i.e. linear).  This is the piece the "work lift-by-lift in matrix layers"
  design is about, and it is now genuinely linear.

* **The F₂ linear-algebra core is superlinear, and fundamentally so.**
  Above n≈10³ the wall-clock slope creeps toward ~1.5 because each Store-B
  row is an n-bit big-integer: O(rows) insertions × O(n/64) words per XOR
  gives the O(n²/64) word-factor you cannot escape while representing an
  n-variable coupled system.  The column index keeps *sparse/unit* rows
  (the common ARX case) at O(1) back-elimination, but a genuinely coupled
  linear subsystem (e.g. a wide carry chain that fills in) is Gaussian
  elimination — Θ(rank²/64) — and no amount of bookkeeping removes that.

* **PB propagation: O(Σ constraint lengths)** per fixpoint round, re-queuing
  only constraints whose variables narrowed.

* **Coppersmith: exponential in the number of local variables u** —
  ω = O(2^u) multilinear monomials, LLL O(ω⁴·log B) exact-integer
  operations (measured exponent ≈5 in u).  It is intentionally a *local*
  oracle (`lattice_max_vars=4` by default); enumeration over `{0,1}^u` is
  exact and cheaper for u ≤ ~8, so the lattice matters only when u outgrows
  enumeration *and* the HG bound holds (unique root, enough precision r).

* **Search: O(2^{#free bits})** worst case (chronological backtracking, no
  clause learning).  Observed ≈2ⁿ decisions for 6-round key recovery.  Each
  decision snapshots state (O(#rows + #constraints)); a trail with undo
  would make that O(changes).

**So: is the whole solver O(n)?  No — it can't be**, because the problem it
solves (SAT of ARX circuits with non-linear gates / key recovery) is
NP-hard, so the search is worst-case exponential, and even the
polynomial-time propagation core contains an irreducible F₂ Gaussian
elimination that is Θ(n²/w) for coupled subsystems.  What *is* now O(n) is
the recursive lifting machinery itself — the part that used to dominate with
a redundant Θ(n²) re-scan.

## Caveats / future work

* Chronological backtracking only — no learned clauses, no restarts,
  no activity-based branching (branch order is `Circuit.decision_order`).
* Propagation re-scans every equation each pass (the Θ(n²) above).
* Single-polynomial shift families only; several residual gates sharing
  variables are resolved independently (their solution sets are still
  intersected through the F₂ store).
* `fpylll` is auto-used when importable; without it the integral LLL is
  fine up to ω ≈ 30–60.
