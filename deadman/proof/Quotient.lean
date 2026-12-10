/-
  Quotient.lean — the smallest formal core of "the verifier compresses".

  Witness = List Bool of length k.  φ : List Bool → Bool is the verifier.
  dec : List Bool → Bool is a *prefix decision oracle*: it answers "does this
  partial witness extend to an accepted one?"  (Oracle, below, says what that
  means; below width k it is local, at width k it agrees with φ.)

  Main theorem: k calls to dec produce an accepted witness.
  No inversion.  No enumeration.  The witness space never appears.
  The classical price of the same statement is `witnessOf_spec` (choice).

  Not here: a cost model for `dec`.  `P = NP` is the statement that for φ from
  a polynomial verifier, `dec` can be chosen polynomial-time — i.e. that
  `witness_from_decisions` can be *instantiated* cheaply.  That is the open
  problem, and it enters only at this last sentence.
-/
import Init

namespace QuotientLab

abbrev A := List Bool

/-- Local decisions below width `k`; agreement with `φ` at width `k`. -/
def Oracle (φ dec : A → Bool) (k : Nat) : Prop :=
  (∀ p, p.length < k →
      (dec p = true ↔ dec (p ++ [true]) = true ∨ dec (p ++ [false]) = true)) ∧
  (∀ p, p.length = k → (dec p = true ↔ φ p = true))

/-- One greedy decision per level: ask about `p ++ [true]`, commit, recurse. -/
def search (dec : A → Bool) : Nat → A → A
  | 0,     p => p
  | n + 1, p => if dec (p ++ [true]) then search dec n (p ++ [true])
                                    else search dec n (p ++ [false])

/-- **Main.**  `k` decisions from a correct prefix oracle produce an accepted
    witness.  `search` is a `def`: computable, and no `Classical.choice` is used. -/
theorem witness_from_decisions (φ dec : A → Bool) (k : Nat)
    (h : Oracle φ dec k) (h0 : dec [] = true) :
    φ (search dec k []) = true := by
  suffices ∀ n p, p.length + n = k → dec p = true → φ (search dec n p) = true by
    exact this k [] (by simp) h0
  intro n
  induction n with
  | zero =>
      intro p hp hd
      simp only [search]
      exact (h.2 p (by omega)).mp hd
  | succ n ih =>
      intro p hp hd
      simp only [search]
      by_cases hbt : dec (p ++ [true]) = true
      · rw [ite_eq_left hbt]
        exact ih (p ++ [true]) (by
          simp only [List.length_append, List.length_singleton] at hp ⊢; omega) hbt
      · rw [ite_eq_right hbt]
        have hbf : dec (p ++ [false]) = true := by
          rcases (h.1 p (by omega)).mp hd with h | h
          · exact absurd h hbt
          · exact h
        exact ih (p ++ [false]) (by
          simp only [List.length_append, List.length_singleton] at hp ⊢; omega) hbf

/-! ## The contrast: existence vs computation -/

noncomputable def witnessOf (φ : A → Bool) (hex : ∃ w, φ w = true) : A :=
  Classical.choose hex

theorem witnessOf_spec (φ : A → Bool) (hex : ∃ w, φ w = true) :
    φ (witnessOf φ hex) = true :=
  Classical.choose_spec hex

/-! ## Slack is padding-invariant, hence carries no hardness

Uniqueness forbids collisions; padding manufactures them for free without
changing satisfiability.  So "lossy" cannot be the variable that explains
difficulty — the *section* is. -/

def Lossy (φ : A → Bool) (k : Nat) : Prop :=
  ∃ w w' : A, w ≠ w' ∧ w.length = k ∧ w'.length = k ∧ φ w = true ∧ φ w' = true

theorem unique_not_lossy (φ : A → Bool) (k : Nat)
    (h : ∀ w w', w.length = k → w'.length = k → φ w = true → φ w' = true → w = w') :
    ¬ Lossy φ k := by
  intro hl
  obtain ⟨w, w', hne, hw, hw', hfw, hfw'⟩ := hl
  exact hne (h w w' hw hw' hfw hfw')

/-- Padding: ignore one bit, then verify. -/
def pad (φ : A → Bool) : A → Bool
  | []      => false
  | _ :: xs => φ xs

theorem pad_equiv (φ : A → Bool) : (∃ w, pad φ w = true) ↔ (∃ w, φ w = true) := by
  constructor
  · rintro ⟨w, hw⟩
    cases w with
    | nil => simp [pad] at hw
    | cons b w' => exact ⟨w', by simpa [pad] using hw⟩
  · rintro ⟨w, hw⟩
    exact ⟨true :: w, by simpa [pad] using hw⟩

/-- …and padding *creates* slack. -/
theorem pad_lossy (φ : A → Bool) (k : Nat) {w : A} (hw : w.length = k)
    (hφ : φ w = true) : Lossy (pad φ) (k + 1) := by
  refine ⟨true :: w, false :: w, ?_, ?_, ?_, ?_, ?_⟩
  · intro h; cases h
  · simp [hw]
  · simp [hw]
  · simpa [pad] using hφ
  · simpa [pad] using hφ

#print axioms witness_from_decisions
#print axioms witnessOf_spec
#print axioms unique_not_lossy
#print axioms pad_equiv
#print axioms pad_lossy

end QuotientLab
