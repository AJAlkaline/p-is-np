# Quotient.lean — build, content, and the one sentence it does not prove

## 1. Toolchain

```
Lean (version 4.36.0, x86_64-w64-windows-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)
```

Installed with `elan`; **no mathlib, no Lake project, no dependencies** beyond
`Init`. That is deliberate: the file is meant to be readable and rebuildable
ten years from now, which mathlib's `P`/`NP` corner is not (yet).

Install (one line, any OS with sh):

```sh
curl -sSfL https://elan.lean-lang.org/elan-init.sh | sh -s -- \
     -y --default-toolchain leanprover/lean4:stable
```

Build:

```sh
lean Quotient.lean
```

Expected output: none except the five `depends on axioms` lines (§3). No
warnings, no `sorry`, no `admit`. The build takes ≈ 1 s.

## 2. What is in it

```
A        := List Bool                       -- a witness is k bits, in order
Oracle φ dec k  : Prop                      -- dec is a correct prefix oracle
search dec      : Nat → A → A               -- greedy descent; `def`, computable
witness_from_decisions : Oracle φ dec k → dec [] = true →
                         φ (search dec k []) = true
```

* `Oracle` says two things about the decision procedure `dec`, which is what a
  verifier exposes when asked about *partial* witnesses:
  1. below width `k`, `dec p` is true iff one of the two one-bit extensions is
     dec-true (`dec` is a *local* predicate, not a global existential);
  2. at width `k`, `dec p` agrees with `φ p` (no extension is left).
  Clause (1) is the entire content of "the verifier checks a shape": if it did
  not, then `dec` would be an oracle for `φ`'s existential and nothing would be
  gained. Clause (2) is what stops the descent at a full witness.
* `search` is the descent. It calls `dec` exactly `k` times, once per level.
* `witness_from_decisions` is the theorem. Its proof is 26 lines; the
  load-bearing step is `by_cases hbt : dec (p ++ [true]) = true` — one query,
  two branches, and in the false branch clause (1) hands over the sibling.

The rest of the file is the contrast and the reality check:

| name | role |
|---|---|
| `witnessOf` / `witnessOf_spec` | the same witness obtained from `∃ w`, by `Classical.choose`; **one axiom**, no cost model, no construction |
| `Lossy` | two distinct accepted witnesses of width `k` |
| `unique_not_lossy` | uniqueness ⇒ no twins (the cheap direction) |
| `pad` / `pad_equiv` | prepending an ignored bit preserves satisfiability |
| `pad_lossy` | …and manufactures a twin for every witness |

## 3. Axiom audit (the point of the file)

```
'QuotientLab.witness_from_decisions' depends on axioms: [propext, Quot.sound]
'QuotientLab.witnessOf_spec' depends on axioms: [Classical.choice]
'QuotientLab.unique_not_lossy' does not depend on any axioms
'QuotientLab.pad_equiv' depends on axioms: [propext]
'QuotientLab.pad_lossy' depends on axioms: [propext]
```

Read the first two lines against each other. *Same conclusion* ("there is an
accepted witness"). A1 reaches it by computation and pays nothing in logic; A2
reaches it by assumption and pays `Classical.choice`. A1's price is hidden in
`dec`'s runtime; A2's price is hidden in an axiom. `P = NP` is the claim that for
every polynomial `φ` there is a `dec` whose price is polynomial — i.e. that the
*conclusion* can always be moved from A2's column to A1's without blowing up the
budget. Lean can prove that the move is possible; it cannot price it, because
`dec` is an uninterpreted function in this file.

Keep the test green: if `witness_from_decisions` ever prints
`[Classical.choice]`, the proof has silently assumed its own conclusion. That is
the regression to watch when editing.

## 4. The open sentence

The file's cost model is a definition, not a theorem:

```lean
-- not in the file; this is the shape of the missing piece
def Poly (f : Nat → Nat) : Prop := ∃ c k, ∀ n, f n ≤ c * n ^ k + c

-- dec is a correct oracle for φ at width k, and is poly-time in (k, log of the
-- formula) — the second parameter is what the toy model above omits.
Conjecture (E1) : ∀ (φ : A → Bool), Poly φ → ∃ dec, Oracle φ dec k ∧ Poly (cost dec)
```

The omission is the `Poly φ` hypothesis and the notion of "size of φ": the file
treats `φ` as an arbitrary Bool-valued function on lists of length `k`, for
which `dec` is *not* poly (take `φ` to be a lookup table of one accepted list:
`dec` must search). Adding the hypothesis is not hard; **proving the result is
`P = NP` and is open.** Anyone extending the file should add the hypothesis
first, because without it the statement is false for the trivial reason, and a
false statement is easy to "prove" quickly and hard to notice.

Two further cautions for an extender:

1. Do not quantify `dec` over all *computable* functions and call it done. A
   computable `dec` may be `2^(2^k)`-time; the conjecture is about `Poly`, and
   that word is where all the content lives.
2. Do not read `A1`'s axiom list as "choice-free mathematics". `propext` and
   `Quot.sound` remain; they are not the issue here, but the audit should be
   quoted in full or not at all.

## 5. Relation to QUOTIENT.md

`QUOTIENT.md` is the working memo: Section Lemma, padding, unique-SAT,
rank-as-scoreboard. Its §5 ("the thesis is a different conjecture") was
loosened prose; `WHATS-PROVEN.md` §C5/§D5 states the sharp version, and this
file is the machine-checked fragment of §4–§5 of the memo:

* memo §2 (Section Lemma) → `witness_from_decisions` + `search`;
* memo §3 (collisions ≠ sections) → `witnessOf_spec`'s `[Classical.choice]`;
* memo §4 ("compression is the statement, not the proof") → the absence of a
  cost hypothesis in `Oracle`;
* memo §6 (bijections blind) → not formalised here; the measurement lives in
  `analysis/MEASUREMENTS.md` §3, and the argument is one line of arithmetic
  (`rank(f∘g) ≤ min`), not a Lean obligation.

The file is 119 lines, of which 91 are non-comment. The main theorem is 26
lines. It is not shorter because the `search` function had to be written to be
*computable* — a `noncomputable` version proves the same statement in three
lines and says nothing, which is precisely the failure mode §3 is auditing.
