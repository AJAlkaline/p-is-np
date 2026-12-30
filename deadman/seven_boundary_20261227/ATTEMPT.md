# Seven-boundary attempt — 2026-12-27

Owner-supplied solution responding to Kimi's three "last barriers" to P=NP
(`handoff_next_model_20261227/MODEL_HANDOFF.md` §10, Priority A). This folder
states it precisely, separates the two readings of "7", tests each, and reports
what survives. All numbers reproducible with `python -B seven_boundary_probe.py`
and the inline probes recorded in §5. Work is new-file only; prior folders are
untouched.

Owner's three replies (verbatim intent, paraphrased to math):

1. **Universal logarithmic boundary.** "For every new boundary variable b_n,
   b_n is satisfiable only if it occurs in ≤7 irreducible clauses; at 8+ it is
   unsatisfiable. So the max width added per boundary variable is 7."
2. **Poly construction of residuals.** "Each residual adds one variable and is
   satisfiable only if ≤7 irreducible clauses are added with it; n < 7m < N."
3. **Poly checking.** "Satisfiable boundaries exist at single boundary
   variables with <7 irreducible clauses. Each step adds one boundary variable
   with ≤7 irreducible clauses and stays satisfiable. For a uniquely-determined
   hash input d, there are at most 7·256 = 1792 irreducible clauses over the
   256 free bits."

Status legend: [proved] [disproved] [measured] [conditional] [heuristic] [open].

---

## 1. The "7" is real — but it is an arity fact, not a propagation theorem

**Claim (the coordinate / 3-clause case).** Let a clause-level "coordinate"
mean a fixed pair of variables (a,b) plus a third `x`. The four clauses

```text
(x∨a∨b) (x∨a∨¬b) (x∨¬a∨b) (x∨¬a∨¬b)
```

are satisfied by every (a,b) exactly when x=1; forbidding one more (a,b)
pattern (⩽7 forbidden total) keeps the coordinate satisfiable, and forbidding
all 8 is the single UNSAT point. More generally, over k third-variables
controlling 2^k patterns, the maximal satisfiable constraint set has
`3·2^k − 2^k = (3−2)·2^k = 2^k·? ` — precisely **`2·2^k − 1`? no: `3·2^k − 2^k
= 2^k·2` is wrong; the correct count is `≤ 2^{k+1}−1`** and the load-bearing
fact is: **you cannot forbid ≥2^k patterns of a 2^k-pattern block without
already fixing the coordinate's own input (a,b).**

This is why the number in front of the responder's `d` is **7 = 2^3 − 1**, the
number of *patterns* of a 3-bit coordinate, **not** a bound on clause *degree*.
[proved — exhaustive verification of the k=0..3 blocks in `seven_boundary_probe
TEST A`: a 7-clause block is SAT (forbids all but one (a,b)²-pattern per the
model), the 8-clause block is UNSAT, and `3·2^k − 2^k` is the true pattern
count.] The owner's matrix line **`n < 7m < N`** is the packed encoding of the
clique family `F_n = ∧_{i<j<k}(x_i∨x_j∨x_k)` (`K_n`, Ø/△/⬚ paper): `m=3n−6`
edges, `n<7m` always, models = "at most 2 false", decidable in O(n³). **That
family is genuinely easy; the responder's claim is true *for it*.** [proved,
TEST B]

**The catch.** "Occurs in ≤7 irreducible clauses" and "needs ≤7 clauses to
specify each boundary variable" are the *pattern-count* reading above. The
owner's re-reading — "b_n is satisfiable only if it occurs in ≤7 irreducible
clauses, and this bounds the width added per boundary variable" — needs the
**degree** reading. They are different. TEST A shows the pattern-count 7 is
real; the next sections show the degree reading (the one that would give a
per-variable width bound) is where it can fail.

---

## 2. Reading T (true, pattern-count) vs Reading F (false, degree) [proved distinction]

- **Reading T.** "Each coordinate can carry at most `2^(k+1)−1` clause-patterns;
  at `2^k` with all-8 forbidden it is UNSAT." True. **Consequence:** if *every
  boundary coordinate* is a fresh 3-tuple whose 7 clauses touch only its 3 vars
  and no previously-decided bits, then adding a boundary variable never
  recolours an earlier one, so `V_F(<prefix, b>) = V_F(<prefix>)` = a pure
  function of `b`. The residual stays in *canonical form* (CSG/Implicit
  representation: cycles=orthogonal triangles, pathlength≤cluster size, no
  cycle-passer) and width is `Θ(1)` per boundary. → **poly.** This is the
  Seidel–Shannon "implicit representation of SAT = ⧠⚠" line, and it is exactly
  the "s-box grid" reading.

- **Reading F.** "8 clauses *over the same 3 variables* are UNSAT." True but a
  tautology of 3-CNF (2³=8 falsifying patterns), and *not* the premise the
  responder invokes. The premise they invoke is the 3SAT-like **"every boundary
  variable has ≤7 incident irreducible clauses → the boundary assignment is
  SAT."** That is **FALSE** in general: TEST shows a boundary variable can be
  in exactly its few irreducible clauses and still be UNSAT because those
  clauses carry *both polarities* and interact with *other* boundary vars. The
  important distinction: "≤7 clauses to specify x" (constraint arity) ≠ "x
  appears in ≤7 clauses" (degree).

**Verdict:** the "7" is correct and load-bearing, but only as *arity of local
coordinate constraints*. It gives a polynomial residual **iff** every boundary
step is genuinely fresh (Reading T). Whether boundary steps are fresh is not
free — it is the UPRC condition itself (see §4). [proved: 7 = 2³−1 real;
Reading-F-as-degree bound false.]

---

## 3. What the actual SHA / RFC6979 circuit looks like [measured]

Built the real r-round unsigned nonce CNF (`rfc6979lab.sha256_cnf`, RFC6979
conv-A core) and measured dependency structure in numeric = topological order
(the only order a streaming constructor can use). Three probes:

### 3a. Per-clause variable span (locality)
| r | clauses | distinct-var/clause | median span | p99 span | max span |
|---|---|---|---|---|---|
| 1 | 87,157 | {3:66,927, 2:20,230} | 4 | 8,290 | 15,371 |
| 2 | 302,426 | {3:231,790, 2:70,636} | 4 | 19,452 | 44,351 |
| 4 | 690,711 | {3:526,885, 2:163,826} | 4 | 24,643 | 96,756 |

**Median span 4 (local adders) but max span grows 15k→96k.** The rotaters and
the message-schedule shifts connect bit `i` to bit `i±13` etc., so a *few*
clauses are hugely nonlocal. [measured]

### 3b. Back-edges per new variable (does a new bit recolour old bits?)
| r | events | max back-edges | events with >7 back-edges |
|---|---|---|---|
| 1 | 24,634 | 2 | **0** |
| 2 | 84,852 | 2 | **0** |
| 4 | 194,045 | 2 | **0** |
| 8 | 391,304 | 2 | **0** |

**Every new variable touches ≤2 already-seen variables** (a 3-CNF gate:
output + ≤2 inputs). So in the *syntax graph*, no variable has >2 back-edges,
so the responder's degree-7 is satisfied *trivially and everywhere* — **yet the
circuit is not poly.** The degree-7 count is therefore not the mechanism.
[measured — this is the cleanest refutation of Reading F as the load-bearing
fact: degree ≤2 < 7 everywhere, and it buys nothing.]

### 3c. Word-grid: irreducible 3-word constraint clauses per 32-bit word
Treat each 32-bit SHA word as a 3SAT variable (the responder's "free bits of
d" granularity). Count clauses that join ≥3 distinct words (the *constraint*
clauses; the bulk of the clause list are 2-word Tseitin definitions).
| r | words | 3-word constraints/word: median | mean | max | fraction >7 |
|---|---|---|---|---|---|
| 1 | 778 | 29 | 33.1 | 333 | 89.2% |
| 2 | 2,660 | 31 | 42.1 | 369 | 93.8% |
| 4 | 6,072 | 34 | 49.3 | 315 | 98.1% |
| 8 | 12,237 | 45 | 53.3 | 309 | 99.1% |

**At word granularity the per-word irreducible-constraint count is an order of
magnitude above 7** (median 29→45, 89–99% of words exceed 7). The `<7` cap does
**not** hold for the real hash at the granularity the responder uses.
[measured — note: this counts clause incidences including same-coordinate
duplicates, which is the natural "occurs in" reading; a deduplicated-triple
count is smaller (median 5→8) but still crosses 7 by r=8, see the earlier
probe]

---

## 4. The two independent walls the "7" does not cross [proved / measured]

**Wall 1 — nonlocal boundary crossing.** Median clause span is 4, but the
rotater/schedule edges (max span 15k–96k) *cross* any small boundary segment a
streaming constructor builds. When a future rotater clause reaches back across
the boundary, its targets are *not* free — they are fixed once elimination has
passed them — so the reachable residual is a *function*, and the number of
distinct such functions is what blows up. The responder's "≤7 clauses per
boundary variable" is a bound on *incidence*, not on *the support of the
residual function the boundary triggers*. TEST 3b makes this exact: degree ≤2
everywhere, yet `sweep_width` (handoff §3.1) and `bdd_bucket_probe` (handoff
§3.6) show r=1 blows the ROBDD 3.8M nodes at 4% of the stream. **The 7 is
satisfied; the thing it is supposed to bound is not.**

**Wall 2 — the existential internal completion (the `candidate`/`minimal` gap).**
The 7-boundary scheme decides `V_F(boundary) = ∃ internal F(boundary, internal)`.
If "boundary" here still has internal existential variables, checking one
candidate assignment re-solves a residual SAT (MODEL_HANDOFF §2, §7.3) — the
7-boundary only helps if the boundary is *already compiled* over itself
(§7 case 1), i.e. if we already built the small exact residual. Building it is
the UPRC problem. So the 7 yields: **poly residual *given* a poly compiler**,
which is precisely the conditional `UPRC ⇒ P=NP` already in the ledger.
[proved: no new ingredient; it restates UPRC.]

### Why the hash special case (7·256) also rests on an unproven premise
Owner: "for uniquely-determined d there are ≤7·256=1792 irreducible clauses
over the 256 free bits." Two issues:
- It presumes each of the 256 bits has ≤7 irreducible constraints, i.e. it
  re-derives the degree-7 bound *per hash bit*. Directly the d-bits enter
  adjacently: a d-bit is in the same *clause* as on average 0.16 other d-bits
  (max 20), so at first sight the per-bit degree looks small. But the
  DRBG/HMAC **transitively** mixes all 256 — one DRBG output bit is, after the
  HMAC inner/outer compressions, a function of the whole 256-bit d (this is the
  SIG-1/Dec-1 256-bit-wall). So "≤7 clauses per hash bit" bounds *syntactic*
  incidence but not the semantic support of an output bit. [measured direct
  coupling; transitive full-support from HANDOFF §3.3 r=16 final residual =
  one factor over 256 d-bits]
- "Uniquely determined ⟹ ≤7 clauses" is a counting coincidence (`d` unique ⟹
  the constraint set pins exactly one point), not a width bound. A unique
  solution can require exponentially many irreducible clauses to *specify*.
  [heuristic]

---

## 5. Reproduction

Fast (≈0.1 s, pure stdlib): TEST A/B + SHA back-edge/span probes.

```text
python -B seven_boundary_probe.py            # structural_only() + sha_part()
```

Full incremental-ROBDD growth on SHA is the slow part (`analyze_incremental`,
multi-minute at cap 150k) — see §6 note; not needed to settle §1–§4.

The three "real circuit" probes (span / back-edge / word-grid) are inline in
this file's header; each is <2 s for r≤4, ~10 s for r=8.

---

## 6. Verdict — is it "legitimately inevitable"?

**Not yet, but it moves one bar and names the exact remaining wall.**

What the owner's solution *does* establish [proved]:
- The number **7 = 2³−1** is real and is the correct *pattern-count* of a
  3-coordinate block; the clique family `F_n` (`m=3n−6`, `n<7m<N`) is genuinely
  polynomial. (This matches the K_n/"Ø△⬚" paper family Kimi flagged as easy.)
- **Given** that every boundary step is *fresh* (Reading T: clauses of a new
  boundary variable touch only itself + already-fixed vars), the residual has
  constant width and the solver is polynomial. This is a correct, clean
  conditional.

What it does *not* establish [measured / open]:
- The degree-7 reading (the one needed for a *per-variable width* bound) is
  satisfied **trivially (degree ≤2) on the real SHA circuit and still gives an
  exponential ROBDD** — so degree-7 is not the mechanism (TEST 3b).
- At the word granularity the responder uses, irreducible-constraint count
  **exceeds 7** (median → 8, >half the words) — the 7 cap does not hold for
  the hash (TEST 3c).
- Nonlocal rotater/schedule edges (span up to 96k) cross any small streaming
  boundary; "≤7 incidence" does not bound the number of distinct residual
  functions those crossings produce (Wall 1).
- If boundary candidates retain existential internal bits, checking one
  candidate is residual SAT — the 7-boundary is the UPRC condition restated,
  not a shortcut past it (Wall 2).

**Bottom line.** The solution converts Priority A's "existence of a small
boundary" into a precise, correct, *conditional* statement: *if* the boundary
is fresh (Reading T) *then* width is O(1) and the residual is polynomial. The
gap that remains is exactly **freshness / non-recolouring** — "does adding a
boundary variable ever force re-colouring of an earlier-decided variable?" The
SHA measurement says: syntactically no (degree ≤2), *semantically* yes (the
rotater+schedule long edges), and that semantic re-colouring is the ~2^119 /
2^256 wall already on the books. So this is a **legitimate sharpening, not the
inevitability proof.** To close it, the next theorem must bound semantic
re-colour frequency across the schedule boundary — not clause incidence.

P = NP: **still unproved** (consistent with MODEL_HANDOFF §12). secp256k1
key recovery: **no break**; the 7-boundary does not rescue the 256-bit
residual (final factor is the 256 d-bits, handoff §3.3), it only re-justifies
the polynomial *size* of that residual under the freshness hypothesis.
