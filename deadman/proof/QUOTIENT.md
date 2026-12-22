> **Status (2026-12-10).** This is the working memo, kept for provenance.
> Two parts have been superseded by later work and are *not* the claim set:
> §5's comparison of the thesis to `P = NP` is tightened in
> `WHATS-PROVEN.md` §C5/§D5, and §8's formalisation plan is now executed in
> `Quotient.lean` / `LEAN.md` (119 lines, Lean 4.36, no mathlib).
> Everything else stands.

# The quotient view of verifiers (and where P = NP actually sits)

Written to capture the general statement proposed from the bench, in a form
that can be formalized in Lean without importing a complexity theory library.
Everything here is elementary; the only non-trivial step is named (F4).

## 1. Objects

A **verifier** is a map `V : X → W → Bool` with `W` the witness type, both
efficiently representable, and `V x ·` deciding in polynomial time in `|x| + |w|`.

```
R_V   : Set (X × W)      := { (x,w) | V x w = true }        -- the relation
L_V   : Set X            := dom R_V                         -- the NP language
π_V   : X × W → X        := Prod.fst                        -- the projection
```

A **selector** (the thing P = NP is about) is `f : X → W` with `(x, f x) ∈ R_V`
for all `x ∈ L_V`. `FP = FNP` says every polynomial verifier has a polynomial
selector; with a sentinel witness (`f x = ␀` meaning "no witness") that is
equivalent to `P = NP`.

## 2. What compression actually gives you

**Section Lemma.** Let `π : W → U` be polynomial-time with a polynomial-time
section `σ : im π → W`, i.e. `π (σ u) = u`. Suppose `V` factors through `π`:
`V x w = V' x (π w)` for a polynomial `V'`. Then

1. `∃ w, V x w` ⇔ `∃ u, V' x u` (existence is preserved);
2. if `u` is a witness for `V'` then `σ u` is a witness for `V`;
3. witness search for `V` costs no more than witness search for `V'`
   plus the cost of `σ`.

*Proof.* (1) both directions compose the factorization with `π`/`σ`.
(2) `V x (σ u) = V' x (π (σ u)) = V' x u = true`. (3) run the search in the
image. ∎

So **compression helps exactly when a section is available**, and a section is
a transversal: a *choice of one representative per fibre*, made by a function.

## 3. Collisions are not sections

Pigeonhole: if `rank π < |W|` then every fibre has ≥ 2 elements and there are
`2^(|W| − rank)` aliases. That gives **existence** of a transversal — in Lean,
`Classical.choice`:

```lean
noncomputable def transversal {α β} (π : α → β) (h : Function.Surjective π)
    (u : β) : α :=
  Classical.choose (h u)

theorem transversal_spec ... : π (transversal π h u) = u :=
  Classical.choose_spec (h u)

#print axioms transversal   -- [Classical.choice]
```

`Quotient.out` is the same object for the kernel quotient, and it is
`noncomputable` for the same reason. **Existence of transversals is the axiom
of choice, not a theorem about verifiers.**

Two consequences, both of which defeat "collisions ⇒ easy":

* **Padding is free.** Take any hard witness relation and pad the witness with
  `k` ignored bits. Fibres grow by `2^k`, hardness is unchanged. So slack size
  is not a hardness measure, and its presence certifies nothing.
* **Unique witnesses are also hard.** `unique-SAT` (the promise that at most
  one assignment satisfies the formula) is NP-hard under randomized
  reductions, and almost-easy under worst-case. So a fibre of size 1 can be
  maximally hard. Slack is neither necessary nor sufficient for difficulty.

The correct quantity is therefore not `|fibre|` but **`cost(section)`**: the
price of the cheapest *computable* transversal, not the cheapest set-theoretic
one.

## 4. This is exactly the conjecture

* `(∀ V, computable poly-section) ⇒ P = NP`: instantiate on SAT's verifier.
* `P = NP ⇒ (∀ V, poly selector)`: standard search-to-decision, with sentinel.
* Conclusion: **"every polynomial verifier has a polynomial transversal" is
  P = NP, stated in the language of fibres.** Strong and weak points both:
  it is a genuinely different *formulation*, and it cannot be *proved* by an
  argument that only uses the existence of fibres.

The compression story is therefore not a proof of P = NP. It is the
**statement** of P = NP in the vocabulary where the intuition lives.

## 5. The one-sided error in the intuition

The intuition is `lossy ⇒ recoverable`. Cryptography's counter-thesis is
`lossy ⇒ *chosen* to be unrecoverable`:

> A verifier accepts a **shape**. The design question is whether the shape is
> *parametric* (few free parameters, cheap to complete: truncated SHA, masked
> nonces, low-S) or *concealed* (one equation, no parameters: a lossy PRF).
> Both are polynomial predicates. Polynomiality prices the *test*, not the
> *shape*.

Falsifier, in one line: if `F : {0,1}^n → {0,1}^{n/2}` is a poly-time computable,
inverting-hard function, then

```
V y w  :=  (F w = y)
```

is a polynomial verifier with 2^{n/2} witnesses per `y` and **no** polynomial
section (a section would invert `F` on its image). Padding shows the converse:
slack can be added to anything. Hence

> "Every verifier compresses" ⇔ "no lossy one-way function exists".

If a one-way function exists at all, then one with a lossy image exists
(`g(x) := 0 || f x`). So the thesis is equivalent to **"no one-way functions
exist"**, which is implied by `P = NP` but is *strictly stronger* than it: one
can consistently imagine `P ≠ NP` with no OWFs? No — `OWF ⇒ P ≠ NP` is the
theorem, `P ≠ NP ⇏ OWF`. So `¬OWF` does not follow from `P = NP`'s negation,
and `P = NP` does not follow from `¬OWF` either. **The thesis is a different
conjecture from P = NP**, weaker in the sense that it does not by itself
decide SAT, and stronger in the sense that it kills all of modern cryptography
if true.

That is worth knowing before investing in it as "P = NP".

## 6. Bijections: the blind spot of the collision method

`d ↦ dG` on secp256k1 is a bijection with **zero slack**: every key has its own
public point, every point its own key. Measured (256 flips of one bit of `d`):

```
mean x(Q) bits changed   128.2 / 256
min 110, max 153
flips leaving x(Q) fixed  0
```

No fibre, no collision, no quotient, no argument. If the method's only
primitive is "find a collision of the verifier", it says nothing about ECDLP,
RSA, or any injective hard map — and yet `P = NP` would have to say something
about them, because they are in NP. Two readings:

* *Optimistic reading*: they fall by **reduction**, not by collision. SAT is
  lossy, so if SAT is easy then everything in NP is easy, including the
  injective problems. The collision method needs `P = NP` already proved; it
  does not produce it on its own.
* *Pessimistic reading*: the method is a **certificate format** for easiness,
  not a discovery procedure. It tells you, for a given interface, where to look
  and how much to pay: rank of the interface, then a transversal. That is still
  extremely useful — it is how the lab found the truncated-round and low-S
  structure — but it is a tool *for the easy part*, and must not be mistaken for
  the whole theorem.

## 7. Rank as a scoreboard

For each interface, record `(rank, slack = 256 − rank, cost to enter the slack)`:

| interface | rank | slack | cheapest entry | reference |
|---|---:|---:|---|---|
| `d ↦ dG` (secp256k1) | 256 | 0 | — | measured 128.2/256 avalanche, 0 debts |
| `Q` known to verifier + full-round sig | 256 | 0 | inverted once; aliases die | audit: all scans null |
| H160(address) | 160 | 96 | 2^80 birthday, needs funded target | classical |
| txid prefix (4 bytes) | 32 | 224 | free (birthday) | mempool practice |
| BIP-32 non-hardened child | 256 | 0 | `IL` public — *not* a collision, a known offset | BIP-32 spec |
| truncated DRBG, `r` rounds | `8r` | `256−8r` | `2^(8r)` hash + arithmetic | this lab: r=9 → 32 bits |
| low-S normalisation | 255 | 1 | sign twin, killed by `Q` | this lab |
| rejected-candidate DRBG (`filter`) | 256 | 0 | retry index `c` | this lab |

Reading the table: **slack exists where an interface drops bits**. The
one-wayness of a *good* interface is not that it hides information — it is that
the bits it drops are exactly the bits you cannot replace for free. Bitcoin's
`Q`-interface drops none; its address interface drops 96 and is worth 2^80; a
truncated DRBG drops 224 and is worth nothing, because the arithmetic puts them
back.

## 8. Formalization plan (honest version)

No Lean toolchain is installed on this machine; the snippets below are the
*shape* of the statements, not compiled output.

**P provable today** (finite, ~200 lines with `Finset`/`Fintype`):

1. `fibre_card`: for `f : α → β` with finite types, `card α = Σ b, card (f⁻¹ b)`;
   if `card β < card α` then some fibre has ≥ 2 elements (pigeonhole).
2. `section_lifts`: the Section Lemma as three implications.
3. `no_section_of_rank`: if `rank f = 0` and `|α| > 1`, no injective section
   exists — the degenerate case, useful as the "constant verifier" sanity check.
4. `visible_rounds`: for the toy signer, `r ≤ 15 → V` factors through the
   projection `d ↦ (d[0..2], d[31])`. Provable by induction on `r` on the
   round function; this is a real theorem about the *implementation*.

**P not provable today** (the asymptotic gap):

5. `P = NP ↔ ∀ V ∈ Poly, ∃ σ ∈ Poly, section σ V`. This is the *definition* of
   the programme, and it is a genuine biconditional (`search-to-decision`), so
   it is provable in Lean — **provided** `Poly`, `V`, `σ` are the standard
   Turing-machine vocabulary, which is the heavy part (an entire library of
   machines, clocks, composition).
6. Whether the right-hand side is true: **open**, and Lean will not help.

**The trap to avoid.** In Lean, the sentence "every verifier has a section" is
provable in one line by `Classical.choose`, and the proof term records
`[propext, Classical.choice, Quot.sound]`. `#print axioms` will show it. That is
not a proof of P = NP; it is a proof that `transversal` is `noncomputable`. The
entire distance between the two statements is the distance between `Prop` and
`Type` — between a function that exists and a function that runs. A
formalization that does not carry a *cost model* (a clock, a `Nat`-valued size
bound, or an explicit `eval` with a step counter) will silently spend the
conjecture on `Classical.choice` and be proud of itself. Put every lemma's
`#print axioms` in the README; if you see `Classical.choice`, you have bought
existence, not computation.

## 9. What would count as progress

Not "π is a quotient", but:

* **A cost function for sections.** For each interface, exhibit `σ` and a bound
  `c(n)` on `|σ|`'s evaluation time. The table in §7 is exactly this, with `c`
  sometimes infinite. The conjecture `P = NP` becomes "for every poly-time
  verifier, `c ∈ poly`".
* **A composition rule for rank.** The lab already uses it implicitly:
  `rank(f ∘ g) ≤ min(rank f, rank g)`, with equality if `g` is injective.
  Consequences: hashing a signature can only *help* the verifier; adding a
  public key cannot *create* slack; compressing a key can only *destroy*
  alignment. Each is a lemma, and each is testable on real corpora.
* **A search discipline over interfaces.** The corpus audit is the first
  application: enumerate the interfaces a system exposes, compute rank and
  section cost, sort. Systems with an entry cost below the intended security
  level are broken — by definition, not by luck.

That is a research programme with a scoreboard, which is more than most
`P = NP` theses have. It is also, notably, not the statement `P = NP`; it is
the statement that *hardness is a property of a chosen interface*, and the
theorem to chase is a classification of interfaces by section cost.
