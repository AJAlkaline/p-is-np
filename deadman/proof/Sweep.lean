import Init

/-!
  Sweep.lean -- "solve as you build": the incremental (streaming) form of
  residual consolidation, machine-checked.

  A stream of factors `F_1, ..., F_T` on the assignment space `Nat → Bool`
  is processed left to right.  After conjoining a factor, the variables that
  no longer occur in any later factor (the *dead* variables) are eliminated.
  The running state is one predicate on the live variables only.

  `sweep_sound` proves that the final state is exactly the ∃-projection of the
  conjunction of all factors.  The working width of the sweep is the number
  of variables the state predicate depends on.

  SWEEP-WIDTH CONJECTURE (the build-and-solve reading of E1): every
  polynomial verifier admits a stream order whose sweep state depends on at
  most polylogarithmically many variables.  (Measured on the lab's ECDSA
  instances: the state collapses -- deterministic carry -> two-sided ->
  affine -> Euclid -- all the way down.)
-/

namespace SweepLab

/-- Update one variable of an assignment. -/
def upd (x : Nat → Bool) (v : Nat) (b : Bool) : Nat → Bool :=
  fun w => if w = v then b else x w

theorem upd_same (x : Nat → Bool) (v : Nat) (b : Bool) : upd x v b v = b := by
  simp [upd]

theorem upd_other (x : Nat → Bool) (v w : Nat) (b : Bool) (h : w ≠ v) :
    upd x v b w = x w := by
  simp [upd, h]

theorem upd_idem (x : Nat → Bool) (v : Nat) (a b : Bool) :
    upd (upd x v a) v b = upd x v b := by
  funext w
  by_cases h : w = v
  · subst h; simp [upd]
  · simp [upd, h]

theorem upd_same_val (x : Nat → Bool) (v : Nat) : upd x v (x v) = x := by
  funext w
  by_cases h : w = v
  · subst h; simp [upd]
  · simp [upd, h]

/-- Existential elimination of one variable. -/
def elim (R : (Nat → Bool) → Bool) (v : Nat) : (Nat → Bool) → Bool :=
  fun x => R (upd x v false) || R (upd x v true)

theorem elim_spec (R : (Nat → Bool) → Bool) (v : Nat) (x : Nat → Bool) :
    elim R v x = true ↔ ∃ b : Bool, R (upd x v b) = true := by
  constructor
  · intro h
    cases hf : R (upd x v false) with
    | true => exact ⟨false, hf⟩
    | false =>
      simp [elim, hf] at h
      exact ⟨true, h⟩
  · rintro ⟨b, hb⟩
    unfold elim
    cases b
    · simp [hb]
    · simp [hb]

/-- Eliminate a list of variables (left to right). -/
def elimList (R : (Nat → Bool) → Bool) : List Nat → (Nat → Bool) → Bool
  | [], x => R x
  | v :: vs, x => elimList (elim R v) vs x

/-- `y` agrees with `x` outside the list `L`. -/
def agreeOff (L : List Nat) (x y : Nat → Bool) : Prop :=
  ∀ v, v ∉ L → y v = x v

theorem elimList_spec (R : (Nat → Bool) → Bool) (L : List Nat) (x : Nat → Bool) :
    elimList R L x = true ↔ ∃ y : Nat → Bool, agreeOff L x y ∧ R y = true := by
  induction L generalizing R x with
  | nil =>
    constructor
    · intro h
      exact ⟨x, fun v _ => rfl, h⟩
    · rintro ⟨y, h, hy⟩
      have : y = x := funext fun v => h v (by simp)
      rw [this] at hy
      exact hy
  | cons v vs ih =>
    show elimList (elim R v) vs x = true ↔ _
    rw [ih (elim R v) x]
    constructor
    · rintro ⟨y, hE, hEl⟩
      rw [elim_spec] at hEl
      obtain ⟨b, hb⟩ := hEl
      refine ⟨upd y v b, ?_, hb⟩
      intro w hw
      have hne : w ≠ v := fun h => hw (by simp [h])
      have hnot : w ∉ vs := fun h => hw (by simp [h])
      rw [upd_other y v w b hne]
      exact hE w hnot
    · rintro ⟨z, hz, hRz⟩
      refine ⟨upd z v (x v), ?_, ?_⟩
      · intro w hw
        by_cases hwv : w = v
        · subst hwv; simp [upd]
        · have hne : w ≠ v := hwv
          rw [upd_other z v w (x v) hne]
          apply hz
          intro hmem
          rw [List.mem_cons] at hmem
          rcases hmem with heq | hin
          · exact hne heq
          · exact hw hin
      · rw [elim_spec]
        refine ⟨z v, ?_⟩
        rw [upd_idem, upd_same_val]
        exact hRz

/-- A factor is invariant under changes on a list of variables. -/
def Invariant (dv : List Nat) (G : (Nat → Bool) → Bool) : Prop :=
  ∀ x y : Nat → Bool, agreeOff dv x y → G x = G y

/-- The dead-variables-stay-dead invariant of a remaining stream. -/
def SweepInv : List (((Nat → Bool) → Bool) × List Nat) → Prop
  | [] => True
  | (_, dv) :: rest => (∀ p ∈ rest, Invariant dv p.1) ∧ SweepInv rest

/-- One sweep step: conjoin a factor, then eliminate the dead variables. -/
def step (R F : (Nat → Bool) → Bool) (dv : List Nat) : (Nat → Bool) → Bool :=
  elimList (fun x => R x && F x) dv

/-- The sweep: process a stream of (factor, dead-variables) pairs. -/
def sweep (R : (Nat → Bool) → Bool) :
    List (((Nat → Bool) → Bool) × List Nat) → (Nat → Bool) → Bool
  | [] => R
  | (F, dv) :: rest => sweep (step R F dv) rest

/-- Overwrite the variables in `dv` by those of `x`. -/
def over (x z : Nat → Bool) (dv : List Nat) : Nat → Bool :=
  fun w => if w ∈ dv then x w else z w

theorem over_agree (x z : Nat → Bool) (dv : List Nat) :
    agreeOff dv (over x z dv) z := by
  intro w hw
  dsimp [over]
  rw [if_neg hw]

theorem over_agreeOff {x z : Nat → Bool} {dv E : List Nat}
    (h : agreeOff (dv ++ E) x z) :
    agreeOff E x (over x z dv) := by
  intro w hw
  by_cases hd : w ∈ dv
  · dsimp [over]; rw [if_pos hd]
  · dsimp [over]; rw [if_neg hd]
    apply h
    intro hc
    rcases List.mem_append.mp hc with h1 | h1
    · exact hd h1
    · exact hw h1

/-- **Sweep soundness.**  If every "dead" list really is dead (the later
factors are invariant under it), the final sweep state is exactly the
∃-projection of the conjunction of all factors. -/
theorem sweep_sound (R : (Nat → Bool) → Bool) :
    ∀ (steps : List (((Nat → Bool) → Bool) × List Nat)) (x : Nat → Bool),
    SweepInv steps →
    (sweep R steps x = true ↔
      ∃ y : Nat → Bool,
        agreeOff (steps.flatMap (fun p => p.2)) x y ∧
        R y = true ∧
        (∀ p ∈ steps, p.1 y = true)) := by
  intro steps
  induction steps generalizing R with
  | nil =>
    intro x hnil
    constructor
    · intro h; exact ⟨x, fun v _ => rfl, h, by intro p hp; simp at hp⟩
    · rintro ⟨y, hag, hy, _⟩
      have : y = x := funext fun v => hag v (by simp)
      rw [this] at hy; exact hy
  | cons p rest ih =>
    obtain ⟨F, dv⟩ := p
    intro x hinv
    obtain ⟨hinv1, hinv2⟩ := hinv
    have hstep := ih (step R F dv) x hinv2
    show sweep (step R F dv) rest x = true ↔ _
    rw [hstep]
    have hflat : (((F, dv) :: rest).flatMap (fun q => q.2))
        = dv ++ rest.flatMap (fun q => q.2) := by simp [List.flatMap]
    rw [hflat]
    have hcons : ∀ y, (∀ q ∈ (F, dv) :: rest, q.1 y = true)
        ↔ F y = true ∧ ∀ q ∈ rest, q.1 y = true := by
      intro y
      constructor
      · intro h
        exact ⟨h (F, dv) (by simp), fun q hq => h q (by simp [hq])⟩
      · rintro ⟨hF, hr⟩ q hq
        rcases List.mem_cons.mp hq with hq' | hq'
        · rw [hq']; exact hF
        · exact hr q hq'
    have hrw : (∃ y : Nat → Bool,
          agreeOff (dv ++ rest.flatMap (fun q => q.2)) x y ∧ R y = true ∧
          (∀ q ∈ (F, dv) :: rest, q.1 y = true))
        ↔ (∃ y : Nat → Bool,
          agreeOff (dv ++ rest.flatMap (fun q => q.2)) x y ∧ R y = true ∧
          F y = true ∧ (∀ q ∈ rest, q.1 y = true)) := by
      constructor
      · rintro ⟨y, h1, h2, h3⟩
        exact ⟨y, h1, h2, (hcons y).mp h3⟩
      · rintro ⟨y, h1, h2, hF, h3⟩
        exact ⟨y, h1, h2, (hcons y).mpr ⟨hF, h3⟩⟩
    rw [hrw]
    constructor
    · rintro ⟨y, hE, hst, hrest⟩
      rw [step] at hst
      rw [elimList_spec] at hst
      obtain ⟨z, hdv, hRF⟩ := hst
      have hRF' : R z = true ∧ F z = true := by
        cases hR : R z <;> cases hF : F z <;> simp [hR, hF] at hRF ⊢
      refine ⟨z, ?_, hRF'.1, hRF'.2, ?_⟩
      · intro w hw
        have hwE : w ∉ rest.flatMap (fun q => q.2) := fun hc => hw (by
          rw [List.mem_append]; exact Or.inr hc)
        have hwdv : w ∉ dv := fun hc => hw (by
          rw [List.mem_append]; exact Or.inl hc)
        have hyw : y w = x w := hE w hwE
        rw [← hyw]
        exact hdv w hwdv
      · intro q hq
        have hinvq : Invariant dv q.1 := hinv1 q hq
        have hyz : q.1 y = q.1 z := hinvq y z hdv
        rw [← hyz]
        exact hrest q hq
    · rintro ⟨z, hzag, hRz, hFz, hrestz⟩
      have hEoff : agreeOff (rest.flatMap (fun q => q.2)) x (over x z dv) :=
        over_agreeOff hzag
      have hstepv : step R F dv (over x z dv) = true := by
        rw [step, elimList_spec]
        refine ⟨z, over_agree x z dv, ?_⟩
        simp [hRz, hFz]
      have hrestv : ∀ q ∈ rest, q.1 (over x z dv) = true := by
        intro q hq
        have hinvq : Invariant dv q.1 := hinv1 q hq
        have : q.1 (over x z dv) = q.1 z := hinvq (over x z dv) z (over_agree x z dv)
        rw [this]; exact hrestz q hq
      exact ⟨over x z dv, hEoff, hstepv, hrestv⟩

#print axioms upd
#print axioms elim_spec
#print axioms elimList_spec
#print axioms sweep_sound

end SweepLab
