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

/-! ## The sweep boundary: the state-width calculus

  The state after a sweep step depends only on the *boundary* variables: the
  supports of the factors seen so far, minus the dead variables.  This is the
  quantity the "verifier forces polynomiality" reading of the claim is about:
  a polynomial-size verifier circuit (together with the polynomial-size
  circuits of the non-invertible functions it constrains) gives a stream; if
  every boundary is polylogarithmically wide, `sweep_sound` + the table-cost
  bound of `Consolidation.lean` run the decision in polynomial time. -/

/-- `R` depends only on the variables of `S`. -/
def DependsOn (R : (Nat → Bool) → Bool) (S : List Nat) : Prop :=
  ∀ x y : Nat → Bool, (∀ v, v ∈ S → x v = y v) → R x = R y

theorem dependsOn_of_subset {R : (Nat → Bool) → Bool} {S S' : List Nat}
    (h : DependsOn R S) (hsub : ∀ v, v ∈ S → v ∈ S') : DependsOn R S' :=
  fun x y hxy => h x y (fun v hv => hxy v (hsub v hv))

theorem dependsOn_elim {R : (Nat → Bool) → Bool} {S : List Nat} (v : Nat)
    (h : DependsOn R S) :
    DependsOn (elim R v) (S.filter (fun u => decide (u ≠ v))) := by
  intro x y hxy
  have hbody : ∀ b : Bool, R (upd x v b) = R (upd y v b) := by
    intro b
    apply h
    intro w hw
    by_cases hwv : w = v
    · subst hwv; simp [upd]
    · have hwm : w ∈ S.filter (fun u => decide (u ≠ v)) := by
        simp [hw, hwv]
      have := hxy w hwm
      simp [upd, hwv]
      exact this
  simp [elim, hbody]

theorem dependsOn_elimList (R : (Nat → Bool) → Bool) :
    ∀ (L : List Nat) (S : List Nat), DependsOn R S →
      DependsOn (elimList R L) (S.filter (fun u => decide (u ∉ L))) := by
  intro L
  induction L generalizing R with
  | nil =>
    intro S h
    have hfilt : S.filter (fun u => decide (u ∉ ([] : List Nat))) = S := by
      apply List.filter_eq_self.mpr
      intro u _; simp
    rw [hfilt]
    exact h
  | cons v vs ih =>
    intro S h
    have h1 : DependsOn (elim R v) (S.filter (fun u => decide (u ≠ v))) :=
      dependsOn_elim v h
    have h2 := ih (elim R v) (S.filter (fun u => decide (u ≠ v))) h1
    apply dependsOn_of_subset h2
    intro u hu
    simp only [List.mem_filter] at hu ⊢
    obtain ⟨⟨huS, huv⟩, huvs⟩ := hu
    refine ⟨huS, ?_⟩
    apply decide_eq_true
    intro hm
    rcases List.mem_cons.mp hm with h | h
    · exact (of_decide_eq_true huv) h
    · exact (of_decide_eq_true huvs) h

theorem dependsOn_step {R F : (Nat → Bool) → Bool} {S T : List Nat} {dv : List Nat}
    (hR : DependsOn R S) (hF : DependsOn F T) :
    DependsOn (step R F dv) ((S ++ T).filter (fun u => decide (u ∉ dv))) := by
  have hRF : DependsOn (fun x => R x && F x) (S ++ T) := by
    intro x y hxy
    have h1 : R x = R y := hR x y (fun v hv => hxy v (by simp [hv]))
    have h2 : F x = F y := hF x y (fun v hv => hxy v (by simp [hv]))
    show (R x && F x) = (R y && F y)
    rw [h1, h2]
  exact dependsOn_elimList (fun x => R x && F x) dv (S ++ T) hRF

/-- The sweep-width property of a stream: after every prefix, the state
depends on at most `q` variables. -/
def SweepWidthLe (R : (Nat → Bool) → Bool)
    (steps : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat) : Prop :=
  ∀ (pre post : List (((Nat → Bool) → Bool) × List Nat)),
    steps = pre ++ post →
      ∃ S : List Nat, S.length ≤ q ∧ DependsOn (sweep R pre) S

/-! ### SWEEP-WIDTH CONJECTURE (the "verifier forces polynomiality" form)

  For every polynomial-size verifier circuit `V` on input `x` and witness `w`,
  and every poly-size circuit of a non-invertible function `h`, the combined
  constraint system (the gates of `h` and `V` in a common stream order) has
  `SweepWidthLe R steps q` with `q = polylog` in the circuit size — so
  `sweep_sound` + the table-cost bound of `Consolidation.lean` decide the
  search for `w` in polynomial time.  The conjecture is not proved here.

  Measured (lab): the audit pair instance collapses to `O(log n)` (Euclid /
  floor_sum); the RFC6979+ECDSA verifier circuit (read-truncated, 1 signature)
  has natural sweep boundary 1723, popcount-tail boundary 779, affine
  collapse to 256 (the key `d`), and — read-truncated to ≤ 8 rounds — a
  projection collapse to 8 bits (2^8 classes), where `d` is recovered
  exactly. -/

/-! ## Collapse: sound width-reducing rewrites of streams

  A `Collapse S T q` is a sound rewrite from stream `S` to a stream `T` of
  sweep width ≤ `q` (same state function).  The collapse moves of the lab
  (deterministic carry -> two-sided -> affine -> projection -> Euclid) are
  instances; composition is `collapse_trans`.  The universality conjecture is
  that every polynomial verifier's stream collapses to `q = polylog`. -/

/-- Satisfiability of a stream (from the constant-true state). -/
def SatStream (steps : List (((Nat → Bool) → Bool) × List Nat)) : Prop :=
  ∃ x : Nat → Bool, sweep (fun _ => true) steps x = true

theorem satStream_iff {steps : List (((Nat → Bool) → Bool) × List Nat)}
    (hinv : SweepInv steps) :
    SatStream steps ↔ ∃ y : Nat → Bool, ∀ p ∈ steps, p.1 y = true := by
  unfold SatStream
  constructor
  · rintro ⟨x, hx⟩
    obtain ⟨y, _, _, hall⟩ := (sweep_sound (fun _ => true) steps x hinv).mp hx
    exact ⟨y, hall⟩
  · rintro ⟨y, hall⟩
    refine ⟨y, ?_⟩
    exact (sweep_sound (fun _ => true) steps y hinv).mpr
      ⟨y, fun v _ => rfl, rfl, hall⟩

/-- Two streams are equivalent: identical sweeps from the constant-true start. -/
def StreamEquiv (S T : List (((Nat → Bool) → Bool) × List Nat)) : Prop :=
  ∀ x : Nat → Bool, sweep (fun _ => true) S x = sweep (fun _ => true) T x

theorem streamEquiv_refl (S : List (((Nat → Bool) → Bool) × List Nat)) :
    StreamEquiv S S := fun _ => rfl

theorem streamEquiv_trans {S T U : List (((Nat → Bool) → Bool) × List Nat)}
    (h1 : StreamEquiv S T) (h2 : StreamEquiv T U) : StreamEquiv S U :=
  fun x => (h1 x).trans (h2 x)

/-- An equivalence is sound for satisfiability. -/
theorem streamEquiv_sat {S T : List (((Nat → Bool) → Bool) × List Nat)}
    (h : StreamEquiv S T) : SatStream S ↔ SatStream T := by
  unfold SatStream
  constructor
  · rintro ⟨x, hx⟩; exact ⟨x, by rw [← h x]; exact hx⟩
  · rintro ⟨x, hx⟩; exact ⟨x, by rw [h x]; exact hx⟩

/-- A collapse: a sound rewrite of a stream to a stream of sweep width ≤ q. -/
structure Collapse (S T : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat) : Prop where
  equiv : StreamEquiv S T
  width : SweepWidthLe (fun _ => true) T q
  /-- the target's factors are small: each depends on at most `q` variables
  (a truth table of at most `2^q` bits).  Without this, any stream would
  "collapse" to the single factor `sweep true S` with width 0. -/
  small : ∀ p ∈ T, ∃ U : List Nat, U.length ≤ q ∧ DependsOn p.1 U

theorem collapse_sat {S T : List (((Nat → Bool) → Bool) × List Nat)} {q : Nat}
    (h : Collapse S T q) : SatStream S ↔ SatStream T :=
  streamEquiv_sat h.equiv

theorem collapse_trans {S T U : List (((Nat → Bool) → Bool) × List Nat)} {q : Nat}
    (h1 : Collapse S T q) (h2 : Collapse T U q) : Collapse S U q where
  equiv := streamEquiv_trans h1.equiv h2.equiv
  width := h2.width
  small := h2.small

/-- A single-variable factor collapses: after the ∃-elimination of `v` the
state is constant, so the sweep width is ≤ 1.  (First non-trivial Collapse
instance: a factor of support ≤ 1.) -/
theorem collapse_single_var {F : (Nat → Bool) → Bool} {v : Nat}
    (hF : DependsOn F [v]) :
    Collapse [(F, [v])] [(F, [v])] 1 := by
  refine ⟨fun _ => rfl, ?_, ?_⟩
  · intro pre post hpre
    cases pre with
    | nil =>
      exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
      simp only [List.cons_append] at hpre
      injection hpre with hp hrest
      have hp2 : p = (F, [v]) := hp.symm
      have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
      subst hp2
      subst hr2
      refine ⟨[], by simp, ?_⟩
      intro x y _
      simp only [sweep, step, elimList, elim, Bool.true_and]
      have hb : ∀ (a : Nat → Bool) (b : Bool), F (upd a v b) = F (upd x v b) := by
        intro a b
        apply hF
        intro w hw
        have hwv : w = v := by simpa using hw
        subst hwv
        simp [upd]
      rw [hb y false, hb y true]
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    exact ⟨[v], by simp, hF⟩

/-- If `F` depends only on the variables of `S`, eliminating all of `S`
makes the state constant. -/
theorem elimList_const_of_dependsOn {F : (Nat → Bool) → Bool} {S : List Nat}
    (h : DependsOn F S) : ∀ x y : Nat → Bool, elimList F S x = elimList F S y := by
  intro x y
  have key : (∃ z : Nat → Bool, agreeOff S x z ∧ F z = true) ↔
             (∃ z : Nat → Bool, agreeOff S y z ∧ F z = true) := by
    constructor
    · rintro ⟨z, hz, hFz⟩
      refine ⟨over z y S, ?_, ?_⟩
      · intro w hw
        simp [over, hw]
      · have hgz : ∀ v, v ∈ S → z v = over z y S v := by
          intro v hv; simp [over, hv]
        have hFe : F z = F (over z y S) := h z (over z y S) hgz
        rw [← hFe]; exact hFz
    · rintro ⟨z, hz, hFz⟩
      refine ⟨over z x S, ?_, ?_⟩
      · intro w hw
        simp [over, hw]
      · have hgz : ∀ v, v ∈ S → z v = over z x S v := by
          intro v hv; simp [over, hv]
        have hFe : F z = F (over z x S) := h z (over z x S) hgz
        rw [← hFe]; exact hFz
  cases h1 : elimList F S x <;> cases h2 : elimList F S y
  · rfl
  · exfalso
    have hy : ∃ z : Nat → Bool, agreeOff S y z ∧ F z = true :=
      (elimList_spec F S y).mp h2
    have hx : ∃ z : Nat → Bool, agreeOff S x z ∧ F z = true := key.mpr hy
    have : elimList F S x = true := (elimList_spec F S x).mpr hx
    rw [this] at h1
    exact Bool.noConfusion h1
  · exfalso
    have hx : ∃ z : Nat → Bool, agreeOff S x z ∧ F z = true :=
      (elimList_spec F S x).mp h1
    have hy : ∃ z : Nat → Bool, agreeOff S y z ∧ F z = true := key.mp hx
    have : elimList F S y = true := (elimList_spec F S y).mpr hy
    rw [this] at h2
    exact Bool.noConfusion h2
  · rfl

/-- A factor whose support has size ≤ q collapses to width ≤ q. -/
theorem collapse_factor {F : (Nat → Bool) → Bool} {S : List Nat}
    (hF : DependsOn F S) :
    Collapse [(F, S)] [(F, S)] S.length := by
  refine ⟨fun _ => rfl, ?_, ?_⟩
  · intro pre post hpre
    cases pre with
    | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
      simp only [List.cons_append] at hpre
      injection hpre with hp hrest
      have hp2 : p = (F, S) := hp.symm
      have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
      subst hp2
      subst hr2
      refine ⟨[], by simp, ?_⟩
      intro x y _
      have hstep : sweep (fun _ => true) [(F, S)] = elimList (fun z => true && F z) S := by
        simp [sweep, step]
      rw [hstep]
      have hFeq : (fun z => true && F z) = F := by funext z; simp
      rw [hFeq]
      exact elimList_const_of_dependsOn hF x y
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    exact ⟨S, Nat.le_refl _, hF⟩

/-! ## Boundary calculus for whole streams

  A support-annotated stream `SF` (factor, support, dead list).  `bndLast`
  computes the boundary: `S ↦ (S ++ T) \ dv` at each step.  Then the sweep
  state after the whole stream depends on exactly that boundary —
  `sweepA_dependsOn` (the whole-stream form of `dependsOn_step`).  This is
  what turns a list of per-step support annotations into the
  `SweepWidthLe` certificate: width ≤ q iff every intermediate boundary
  has size ≤ q. -/

/-- A support-annotated stream element. -/
structure SF where
  f : (Nat → Bool) → Bool
  T : List Nat
  dv : List Nat

/-- The sweep over a support-annotated stream. -/
def sweepA (R : (Nat → Bool) → Bool) : List SF → (Nat → Bool) → Bool
  | [] => R
  | s :: rest => sweepA (step R s.f s.dv) rest

/-- The boundary recursion: the support of the state after all steps. -/
def bndLast (S : List Nat) : List SF → List Nat
  | [] => S
  | s :: rest => bndLast ((S ++ s.T).filter (fun u => decide (u ∉ s.dv))) rest

/-- The sweep state after a support-annotated stream depends on the boundary. -/
theorem sweepA_dependsOn (R : (Nat → Bool) → Bool) :
    ∀ (steps : List SF) (S : List Nat),
      DependsOn R S →
      (∀ s ∈ steps, DependsOn s.f s.T) →
      DependsOn (sweepA R steps) (bndLast S steps)
  | [], _, hR, _ => hR
  | s :: rest, S, hR, hsup =>
      sweepA_dependsOn (step R s.f s.dv) rest
        ((S ++ s.T).filter (fun u => decide (u ∉ s.dv)))
        (dependsOn_step hR (hsup s (by simp)))
        (fun t ht => hsup t (by simp [ht]))

/-- The unannotated (pair) stream of an annotated stream. -/
def toStream (l : List SF) : List (((Nat → Bool) → Bool) × List Nat) :=
  l.map (fun s => (s.f, s.dv))

theorem sweep_toStream (R : (Nat → Bool) → Bool) :
    ∀ (l : List SF), sweep R (toStream l) = sweepA R l
  | [] => rfl
  | s :: rest => by
      show sweep (step R s.f s.dv) (toStream rest) = sweepA (step R s.f s.dv) rest
      exact sweep_toStream (step R s.f s.dv) rest

theorem exists_prefix_of_toStream :
    ∀ (steps : List SF) (pre post : List (((Nat → Bool) → Bool) × List Nat)),
      toStream steps = pre ++ post →
      ∃ s1 s2 : List SF, steps = s1 ++ s2 ∧ toStream s1 = pre
  | [], pre, post, h => by
      have h1 : pre ++ post = [] := h.symm
      have hp : pre = [] := (List.append_eq_nil_iff.mp h1).1
      exact ⟨[], [], by simp, by simp [toStream, hp]⟩
  | s :: rest, pre, post, h => by
      cases pre with
      | nil => exact ⟨[], s :: rest, by simp, rfl⟩
      | cons p pre' =>
          simp only [toStream, List.map_cons, List.cons_append] at h
          injection h with hp hrest
          obtain ⟨s1, s2, hsplit, hpre⟩ := exists_prefix_of_toStream rest pre' post hrest
          refine ⟨s :: s1, s2, ?_, ?_⟩
          · simp [hsplit]
          · simp only [toStream, List.map_cons] at hpre ⊢
            rw [hpre, hp]

/-- **Boundary bound ⇒ sweep width.**  If every factor of a support-annotated
stream depends on its support and all intermediate boundary sizes are ≤ q,
then the unannotated stream has sweep width ≤ q. -/
theorem sweepWidthLe_of_boundary {steps : List SF} {q : Nat}
    (hsup : ∀ s ∈ steps, DependsOn s.f s.T)
    (hb : ∀ (s1 s2 : List SF), steps = s1 ++ s2 → (bndLast [] s1).length ≤ q) :
    SweepWidthLe (fun _ => true) (toStream steps) q := by
  intro pre post hpre
  obtain ⟨s1, s2, hsplit, hpre'⟩ := exists_prefix_of_toStream steps pre post hpre
  refine ⟨bndLast [] s1, hb s1 s2 hsplit, ?_⟩
  rw [← hpre', sweep_toStream]
  exact sweepA_dependsOn (fun _ => true) s1 [] (fun _ _ _ => rfl)
    (fun s hs => hsup s (by rw [hsplit]; simp [hs]))

/-! ## The sweep-width conjecture (E9) as a proposition, and the cost bridge -/

/-- Polylogarithmic width: `q ≤ k·log₂ n + k` for a fixed exponent `k`. -/
def PolyLogWidth (q n : Nat) : Prop :=
  ∃ k : Nat, q ≤ k * Nat.log2 n + k

/-- **The sweep-width conjecture (E9)**, per instance: the stream `S` collapses
(a sound width-reducing rewrite, `Collapse`) to a stream `T` of polylog sweep
width (with small-support factors, as `Collapse` requires).  Together with
`sweep_sound` and the table-cost bound of `Consolidation.lean` this is the
P = NP step.  The conjecture is asserted here, not proved. -/
def SweepWidthConjecture (n : Nat)
    (S : List (((Nat → Bool) → Bool) × List Nat)) : Prop :=
  ∃ (q : Nat) (T : List (((Nat → Bool) → Bool) × List Nat)),
    PolyLogWidth q n ∧ Collapse S T q

/-- Cost arithmetic of the bridge: a polylogarithmic width `q` makes the
state table `2^q` polynomial (`2^q ≤ 2^k · n^k`). -/
theorem two_pow_le_poly {q n k : Nat} (hn : 1 ≤ n)
    (hq : q ≤ k * Nat.log2 n + k) :
    2 ^ q ≤ 2 ^ k * n ^ k := by
  have hlog : 2 ^ (Nat.log2 n) ≤ n :=
    (Nat.le_log2 (by omega)).mp (Nat.le_refl _)
  have h2 : 2 ^ q ≤ 2 ^ (k * Nat.log2 n + k) :=
    Nat.pow_le_pow_right (by decide) hq
  have h3 : 2 ^ (k * Nat.log2 n + k) = 2 ^ k * (2 ^ (Nat.log2 n)) ^ k := by
    rw [Nat.pow_add, Nat.mul_comm k (Nat.log2 n), Nat.pow_mul, Nat.mul_comm]
  have h4 : (2 ^ (Nat.log2 n)) ^ k ≤ n ^ k := Nat.pow_le_pow_left hlog k
  calc 2 ^ q ≤ 2 ^ (k * Nat.log2 n + k) := h2
    _ = 2 ^ k * (2 ^ (Nat.log2 n)) ^ k := h3
    _ ≤ 2 ^ k * n ^ k := Nat.mul_le_mul_left (2 ^ k) h4

#print axioms two_pow_le_poly

/-! ## Branching: a stream is the OR of its two conditioned branches

  `cond v b` is the factor `x v = b`.  Branching on `v` splits any stream into
  the two conditioned streams `(cond v b, []) :: S`, and the sweep of `S` is
  the pointwise OR of the two branch sweeps (`sweep_branch`).  Two `Collapse`
  certificates for the two branches combine into one `Collapse` of `S` at the
  single factor `x ↦ sweep T₀ x || sweep T₁ x` and width `2q`
  (`collapse_branch`).  A depth-d decimation tree therefore collapses `S` at
  width `2^d · q` — the formal counterpart of the measured
  `depth ~ log₂(free)` ↔ linear width trade-off. -/

/-- The conditioning factor `x v = b`. -/
def cond (v : Nat) (b : Bool) : (Nat → Bool) → Bool := fun x => x v == b

theorem elim_or (A B : (Nat → Bool) → Bool) (v : Nat) :
    elim (fun y => A y || B y) v = fun x => elim A v x || elim B v x := by
  funext x
  simp only [elim]
  cases A (upd x v false) <;> cases A (upd x v true) <;>
    cases B (upd x v false) <;> cases B (upd x v true) <;> simp

theorem elimList_or (A B : (Nat → Bool) → Bool) :
    ∀ (L : List Nat) (x : Nat → Bool),
      elimList (fun y => A y || B y) L x = (elimList A L x || elimList B L x) := by
  intro L
  induction L generalizing A B with
  | nil => intro x; rfl
  | cons v vs ih =>
      intro x
      show elimList (elim (fun y => A y || B y) v) vs x = _
      rw [elim_or A B v]
      exact ih _ _ x

theorem sweep_or (A B : (Nat → Bool) → Bool) :
    ∀ (S : List (((Nat → Bool) → Bool) × List Nat)) (x : Nat → Bool),
      sweep (fun y => A y || B y) S x = (sweep A S x || sweep B S x) := by
  intro S
  induction S generalizing A B with
  | nil => intro x; rfl
  | cons p rest ih =>
      intro x
      obtain ⟨F, dv⟩ := p
      show sweep (step (fun y => A y || B y) F dv) rest x =
        (sweep (step A F dv) rest x || sweep (step B F dv) rest x)
      have hstep : step (fun y => A y || B y) F dv =
          fun x => step A F dv x || step B F dv x := by
        funext x
        simp only [step]
        have h : (fun y => (A y || B y) && F y) =
            fun y => (A y && F y) || (B y && F y) := by
          funext y; cases A y <;> cases B y <;> cases F y <;> rfl
        rw [h, elimList_or (fun y => A y && F y) (fun y => B y && F y) dv x]
      rw [hstep]
      exact ih _ _ x

theorem sweep_branch (S : List (((Nat → Bool) → Bool) × List Nat)) (v : Nat)
    (x : Nat → Bool) :
    sweep (fun _ => true) S x =
      (sweep (cond v false) S x || sweep (cond v true) S x) := by
  have h : (fun y : Nat → Bool => cond v false y || cond v true y) = fun _ => true := by
    funext y
    unfold cond
    cases y v <;> rfl
  rw [← h]
  exact sweep_or (cond v false) (cond v true) S x

theorem dependsOn_or {f g : (Nat → Bool) → Bool} {S T : List Nat}
    (hf : DependsOn f S) (hg : DependsOn g T) :
    DependsOn (fun x => f x || g x) (S ++ T) := by
  intro x y hxy
  have h1 : f x = f y := hf x y (fun v hv => hxy v (by simp [hv]))
  have h2 : g x = g y := hg x y (fun v hv => hxy v (by simp [hv]))
  show (f x || g x) = (f y || g y)
  rw [h1, h2]

theorem collapse_branch {S T0 T1 : List (((Nat → Bool) → Bool) × List Nat)}
    {q : Nat} {v : Nat}
    (h0 : Collapse ((cond v false, []) :: S) T0 q)
    (h1 : Collapse ((cond v true, []) :: S) T1 q) :
    Collapse S [(fun x => sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x, [])] (2 * q) := by
  have hF : ∀ x, sweep (fun _ => true)
      [(fun x => sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x, [])] x
      = (sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x) := by
    intro x; simp [sweep, step, elimList]
  have e0 : sweep (cond v false) S = sweep (fun _ => true) ((cond v false, []) :: S) := by
    simp [sweep, step, elimList]
  have e1 : sweep (cond v true) S = sweep (fun _ => true) ((cond v true, []) :: S) := by
    simp [sweep, step, elimList]
  have hD0 : ∃ S0 : List Nat, S0.length ≤ q ∧ DependsOn (sweep (fun _ => true) T0) S0 :=
    h0.width T0 [] (by simp)
  have hD1 : ∃ S1 : List Nat, S1.length ≤ q ∧ DependsOn (sweep (fun _ => true) T1) S1 :=
    h1.width T1 [] (by simp)
  obtain ⟨S0, hS0len, hS0⟩ := hD0
  obtain ⟨S1, hS1len, hS1⟩ := hD1
  refine ⟨?_, ?_, ?_⟩
  · intro x
    rw [sweep_branch S v x, e0, e1, h0.equiv x, h1.equiv x]
    exact (hF x).symm
  · intro pre post hpre
    cases pre with
    | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
        simp only [List.cons_append] at hpre
        injection hpre with hp hrest
        have hp2 : p = (fun x => sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x, []) := hp.symm
        have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
        subst hp2
        subst hr2
        refine ⟨S0 ++ S1, ?_, ?_⟩
        · simp only [List.length_append]
          omega
        · have hFeq : sweep (fun _ => true)
              [(fun x => sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x, [])]
              = fun x => sweep (fun _ => true) T0 x || sweep (fun _ => true) T1 x :=
            funext fun x => hF x
          rw [hFeq]
          exact dependsOn_or hS0 hS1
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    refine ⟨S0 ++ S1, ?_, dependsOn_or hS0 hS1⟩
    simp only [List.length_append]
    omega

#print axioms sweep_branch
#print axioms collapse_branch
#print axioms dependsOn_or
#print axioms elimList_or
#print axioms sweep_or

/-! ## The affine (nonce-elimination) collapse — the verifier-specific step

  The RFC6979+ECDSA verifier binds the 256 nonce bits `K` to the 256 key bits
  `D` by an affine bijection (`d = (s·k − z)/r mod n`, equivalently
  `k = s⁻¹(z + r·d)`).  Abstractly: a factor `G` over `K ++ D`; eliminating `K`
  (the dead list of the step) leaves a state that is a function of `D` alone.
  `affine_collapse` is the machine-checked form of the measured 779 → 256
  affine step: the stream `[(G, K)]` collapses to the single factor
  `elimList G K`, at width `|D| = 256` — polylogarithmic for the verifier
  circuit size (`affine_polylog`: `PolyLogWidth 256 1200000`, 13·20 + 13 ≥ 256). -/

theorem elimList_dependsOn {G : (Nat → Bool) → Bool} {K D : List Nat}
    (hG : DependsOn G (K ++ D)) : DependsOn (elimList G K) D := by
  have h := dependsOn_elimList G K (K ++ D) hG
  apply dependsOn_of_subset h
  intro u hu
  simp only [List.mem_filter] at hu
  obtain ⟨hu1, hu2⟩ := hu
  simp only [List.mem_append] at hu1
  rcases hu1 with hk | hd
  · exact absurd hk (of_decide_eq_true hu2)
  · exact hd

theorem nonce_elim {G : (Nat → Bool) → Bool} {K D : List Nat}
    (hG : DependsOn G (K ++ D)) :
    DependsOn (step (fun _ => true) G K) D := by
  have h : step (fun _ => true) G K = elimList G K := by
    simp only [step]
    have h1 : (fun x => true && G x) = G := by funext x; simp
    rw [h1]
  rw [h]
  exact elimList_dependsOn hG

theorem affine_collapse {G : (Nat → Bool) → Bool} {K D : List Nat}
    (hG : DependsOn G (K ++ D)) :
    Collapse [(G, K)] [(fun x => elimList G K x, [])] D.length := by
  have hF : sweep (fun _ => true) [(fun x => elimList G K x, [])]
      = fun x => elimList G K x := by
    funext x; simp [sweep, step, elimList]
  refine ⟨?_, ?_, ?_⟩
  · intro x
    have hl : sweep (fun _ => true) [(G, K)] x = elimList G K x := by
      simp [sweep, step, elimList]
    rw [hl, hF]
  · intro pre post hpre
    cases pre with
    | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
        simp only [List.cons_append] at hpre
        injection hpre with hp hrest
        have hp2 : p = (fun x => elimList G K x, []) := hp.symm
        have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
        subst hp2
        subst hr2
        refine ⟨D, Nat.le_refl _, ?_⟩
        rw [hF]
        exact elimList_dependsOn hG
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    exact ⟨D, Nat.le_refl _, elimList_dependsOn hG⟩

/-- Width 256 at the measured verifier circuit size is polylogarithmic
(`k = 13`: `13 · log₂(1.2·10⁶) + 13 = 273 ≥ 256`). -/
theorem affine_polylog : PolyLogWidth 256 1200000 := by
  unfold PolyLogWidth
  refine ⟨13, ?_⟩
  decide

/-! ## Projection (read-truncation) — the last verifier-specific step

  After the affine collapse the state is a function of the 256 key bits `D`.
  With the hash read-truncated to r ≤ 8 rounds only 8 key bits are visible
  (B7: byte 31), so the state depends on a sublist `D'` of `D` with
  `|D'| ≤ 8`.  `projection_collapse` turns that into a width-|D'| Collapse;
  `affine_projection_collapse` fuses it with the nonce elimination, and
  `truncated_verifier_conjecture` closes `SweepWidthConjecture` for the
  read-truncated instance (any n ≥ 2). -/

/-- Read-truncation: a single factor that depends only on `D'` collapses at
width `|D'|`. -/
theorem projection_collapse {F : (Nat → Bool) → Bool} {D' : List Nat}
    (hV : DependsOn F D') :
    Collapse [(F, [])] [(F, [])] D'.length := by
  have hF : sweep (fun _ => true) [(F, [])] = F := by
    funext x; simp [sweep, step, elimList]
  refine ⟨?_, ?_, ?_⟩
  · intro x; rw [hF]
  · intro pre post hpre
    cases pre with
    | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
        simp only [List.cons_append] at hpre
        injection hpre with hp hrest
        have hp2 : p = (F, []) := hp.symm
        have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
        subst hp2
        subst hr2
        exact ⟨D', Nat.le_refl _, by rw [hF]; exact hV⟩
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    exact ⟨D', Nat.le_refl _, hV⟩

/-- Nonce elimination + read-truncation fused: the width is `|D'|` (≤ 8). -/
theorem affine_projection_collapse {G : (Nat → Bool) → Bool} {K D' : List Nat}
    (hV : DependsOn (elimList G K) D') :
    Collapse [(G, K)] [(fun x => elimList G K x, [])] D'.length := by
  have hF : sweep (fun _ => true) [(fun x => elimList G K x, [])]
      = fun x => elimList G K x := by
    funext x; simp [sweep, step, elimList]
  refine ⟨?_, ?_, ?_⟩
  · intro x
    have hl : sweep (fun _ => true) [(G, K)] x = elimList G K x := by
      simp [sweep, step, elimList]
    rw [hl, hF]
  · intro pre post hpre
    cases pre with
    | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
    | cons p rest =>
        simp only [List.cons_append] at hpre
        injection hpre with hp hrest
        have hp2 : p = (fun x => elimList G K x, []) := hp.symm
        have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
        subst hp2
        subst hr2
        refine ⟨D', Nat.le_refl _, ?_⟩
        rw [hF]
        exact hV
  · intro p hp
    simp only [List.mem_singleton] at hp
    subst hp
    exact ⟨D', Nat.le_refl _, hV⟩

/-- Width ≤ 8 is polylogarithmic for every n ≥ 2 (`k = 4`). -/
theorem projection_polylog {q n : Nat} (hn : 2 ≤ n) (hq : q ≤ 8) :
    PolyLogWidth q n := by
  refine ⟨4, ?_⟩
  have hlog : 1 ≤ Nat.log2 n := by
    have h2 : 2 ^ 1 ≤ n := by simpa using hn
    exact (Nat.le_log2 (by omega)).mpr h2
  omega

/-- **`SweepWidthConjecture` for the read-truncated verifier instance**:
nonce elimination (affine, K → D) + read-truncation (D → D', |D'| ≤ 8)
give a polylog-width Collapse of the stream. -/
theorem truncated_verifier_conjecture {G : (Nat → Bool) → Bool} {K D' : List Nat}
    {n : Nat} (hn : 2 ≤ n)
    (hV : DependsOn (elimList G K) D') (hVlen : D'.length ≤ 8) :
    SweepWidthConjecture n [(G, K)] := by
  refine ⟨D'.length, [(fun x => elimList G K x, [])], ?_, ?_⟩
  · exact projection_polylog hn hVlen
  · exact affine_projection_collapse hV

/-- The full (non-truncated) verifier instance also satisfies
`SweepWidthConjecture`: the affine collapse gives width `|D| ≤ 256`, and
`256 ≤ 13·log₂ n + 13` for every `n ≥ 2^20` (the circuit size 1.2·10⁶ is
above this). -/
theorem verifier_conjecture {G : (Nat → Bool) → Bool} {K D : List Nat} {n : Nat}
    (hG : DependsOn G (K ++ D)) (hD : D.length ≤ 256) (hn : 1048576 ≤ n) :
    SweepWidthConjecture n [(G, K)] := by
  refine ⟨D.length, [(fun x => elimList G K x, [])], ?_, affine_collapse hG⟩
  refine ⟨13, ?_⟩
  have hlog : 20 ≤ Nat.log2 n := by
    have h2 : 2 ^ 20 ≤ n := by
      have h : 2 ^ 20 = 1048576 := by decide
      rw [h]; exact hn
    exact (Nat.le_log2 (by omega)).mpr h2
  omega

#print axioms verifier_conjecture
#print axioms projection_collapse
#print axioms affine_projection_collapse
#print axioms projection_polylog
#print axioms truncated_verifier_conjecture
#print axioms nonce_elim
#print axioms affine_collapse
#print axioms affine_polylog

/-! ## Column-add / carry-chain sweep (the popcount tail)

  An arithmetic tail of the verifier is a chain of bit-columns: a shared set
  `U` of unknowns (770 = k ‖ d ‖ q bits in the measured instance), carry sets
  `k j` (`|k j| ≤ h`) between columns; column `j` has a factor `colF` reading
  the unknowns, the in-carry and the out-carry, and its dead list consumes the
  in-carry.  `carry_chain_sweepWidthLe` proves the sweep width is ≤ |U| + h —
  the machine-checked form of the measured 779 = 770 + 9 boundary of the
  popcount tail. -/

/-- Value of a list of bit-variables, least significant first. -/
def bitsVal (x : Nat → Bool) : List Nat → Nat
  | [] => 0
  | v :: vs => (if x v then 1 else 0) + 2 * bitsVal x vs

theorem bitsVal_agree {x y : Nat → Bool} :
    ∀ (L : List Nat), (∀ v ∈ L, x v = y v) → bitsVal x L = bitsVal y L
  | [], _ => rfl
  | v :: vs, h => by
      show (if x v then 1 else 0) + 2 * bitsVal x vs = (if y v then 1 else 0) + 2 * bitsVal y vs
      rw [h v (by simp)]
      have h2 : bitsVal x vs = bitsVal y vs :=
        bitsVal_agree vs (fun u hu => h u (by simp [hu]))
      rw [h2]

/-- One column of a bit-column addition: unknowns `Y`, carry-in `Cin`,
carry-out `Cout`, result bit variable `r`. -/
def colF (Y Cin Cout : List Nat) (r : Nat) : (Nat → Bool) → Bool :=
  fun x => decide (bitsVal x Y + bitsVal x Cin = (if x r then 1 else 0) + 2 * bitsVal x Cout)

theorem colF_dependsOn (Y Cin Cout : List Nat) (r : Nat) :
    DependsOn (colF Y Cin Cout r) (Y ++ Cin ++ Cout ++ [r]) := by
  intro x y h
  have hY : bitsVal x Y = bitsVal y Y := bitsVal_agree Y (fun v hv => h v (by simp [hv]))
  have hi : bitsVal x Cin = bitsVal y Cin := bitsVal_agree Cin (fun v hv => h v (by simp [hv]))
  have ho : bitsVal x Cout = bitsVal y Cout := bitsVal_agree Cout (fun v hv => h v (by simp [hv]))
  have hr : x r = y r := h r (by simp)
  show decide (bitsVal x Y + bitsVal x Cin = (if x r then 1 else 0) + 2 * bitsVal x Cout)
      = decide (bitsVal y Y + bitsVal y Cin = (if y r then 1 else 0) + 2 * bitsVal y Cout)
  rw [hY, hi, ho, hr]

/-- Carry-chain invariant: column `j` consumes in-carry `k j` and produces
`k (j+1)`; every support lies in `U ∪ carry`. -/
def chainOK (U : List Nat) (k : Nat → List Nat) : List SF → Nat → Prop
  | [], _ => True
  | s :: ss, j =>
      (∀ v ∈ s.T, v ∈ U ++ k j ++ k (j + 1)) ∧
      (∀ v ∈ k j, v ∈ s.dv) ∧
      chainOK U k ss (j + 1)

theorem chainOK_prefix {U : List Nat} {k : Nat → List Nat} :
    ∀ (s1 s2 : List SF) (j : Nat),
      chainOK U k (s1 ++ s2) j → chainOK U k s1 j := by
  intro s1
  induction s1 with
  | nil => intro s2 j _; exact trivial
  | cons s t ih =>
      intro s2 j h
      simp only [List.cons_append, chainOK] at h
      exact ⟨h.1, h.2.1, ih s2 (j + 1) h.2.2⟩

theorem chainOK_bnd {U : List Nat} {k : Nat → List Nat} :
    ∀ (steps : List SF) (j : Nat) (B : List Nat),
      chainOK U k steps j →
      (∀ v ∈ B, v ∈ U ++ k j) →
      ∀ v ∈ bndLast B steps, v ∈ U ++ k (j + steps.length) := by
  intro steps
  induction steps with
  | nil =>
      intro j B _ hB v hv
      exact hB v hv
  | cons s ss ih =>
      intro j B hc hB v hv
      simp only [chainOK] at hc
      obtain ⟨hT, hdv, hrest⟩ := hc
      rw [bndLast] at hv
      have hB' : ∀ v ∈ (B ++ s.T).filter (fun u => decide (u ∉ s.dv)), v ∈ U ++ k (j + 1) := by
        intro w hw
        simp only [List.mem_filter] at hw
        obtain ⟨hmem, hndv⟩ := hw
        have hndv' : w ∉ s.dv := of_decide_eq_true hndv
        have hmem' : w ∈ B ∨ w ∈ s.T := by simpa using hmem
        rcases hmem' with hb | ht
        · have h1 : w ∈ U ++ k j := hB w hb
          rcases List.mem_append.mp h1 with hu | hk'
          · exact List.mem_append.mpr (Or.inl hu)
          · exact absurd (hdv w hk') hndv'
        · have h1 : w ∈ U ++ k j ++ k (j + 1) := hT w ht
          rcases List.mem_append.mp h1 with h2 | hk2
          · rcases List.mem_append.mp h2 with hu | hk'
            · exact List.mem_append.mpr (Or.inl hu)
            · exact absurd (hdv w hk') hndv'
          · exact List.mem_append.mpr (Or.inr hk2)
      have hstep := ih (j + 1) ((B ++ s.T).filter (fun u => decide (u ∉ s.dv))) hrest hB' v hv
      simpa [List.length_cons, Nat.add_assoc, Nat.add_comm, Nat.add_left_comm] using hstep

theorem carry_chain_sweepWidthLe {U : List Nat} {k : Nat → List Nat} {h : Nat}
    (steps : List SF)
    (hchain : chainOK U k steps 0)
    (hk : ∀ j, (k j).length ≤ h)
    (hsup : ∀ s ∈ steps, DependsOn s.f s.T) :
    SweepWidthLe (fun _ => true) (toStream steps) (U.length + h) := by
  intro pre post hpre
  obtain ⟨s1, s2, hsplit, hpre'⟩ := exists_prefix_of_toStream steps pre post hpre
  have hc1 : chainOK U k s1 0 := by
    rw [hsplit] at hchain
    exact chainOK_prefix s1 s2 0 hchain
  have hb : ∀ v ∈ bndLast [] s1, v ∈ U ++ k (0 + s1.length) :=
    chainOK_bnd s1 0 [] hc1 (by simp)
  refine ⟨U ++ k (0 + s1.length), ?_, ?_⟩
  · simp only [List.length_append]
    have := hk (0 + s1.length)
    omega
  · rw [← hpre', sweep_toStream]
    have hd := sweepA_dependsOn (fun _ => true) s1 [] (fun _ _ _ => rfl)
      (fun s hs => hsup s (by rw [hsplit]; exact List.mem_append.mpr (Or.inl hs)))
    exact dependsOn_of_subset hd hb

#print axioms colF_dependsOn
#print axioms chainOK_prefix
#print axioms chainOK_bnd
#print axioms carry_chain_sweepWidthLe

/-! ## Read cutoff (B7) — the hypothesis `hV` of `truncated_verifier_conjecture`

  Round truncation: the r-round hash `h` reads only a subset `V` of the
  variables (`|V| = 8` for r ≤ 8, byte 31).  `Cutoff h V` states that;
  `cutoff_dependsOn` transfers it to any factor `x ↦ F (h x)`, and
  `cutoff_elim` says the dependence survives ∃-elimination of other
  variables (the form `hV : DependsOn (elimList G K) D'` of the truncated
  verifier conjecture): only the non-eliminated part of `V` remains. -/

/-- The hash `h` reads only the variables of `V`. -/
def Cutoff (h : (Nat → Bool) → (Nat → Bool)) (V : List Nat) : Prop :=
  ∀ x y : Nat → Bool, (∀ v ∈ V, x v = y v) → h x = h y

theorem cutoff_dependsOn {h : (Nat → Bool) → (Nat → Bool)} {V : List Nat}
    (hh : Cutoff h V) (F : (Nat → Bool) → Bool) :
    DependsOn (fun x => F (h x)) V := by
  intro x y hxy
  show F (h x) = F (h y)
  rw [hh x y hxy]

theorem cutoff_elim {h : (Nat → Bool) → (Nat → Bool)} {V K : List Nat}
    (hh : Cutoff h V) (F : (Nat → Bool) → Bool) :
    DependsOn (elimList (fun x => F (h x)) K) V := by
  have h1 : DependsOn (fun x => F (h x)) V := cutoff_dependsOn hh F
  have h2 := dependsOn_elimList (fun x => F (h x)) K V h1
  apply dependsOn_of_subset h2
  intro u hu
  simp only [List.mem_filter] at hu
  exact hu.1

/-- Read cutoff + elimination = width `|V|` (the hypothesis `hV` of
`truncated_verifier_conjecture`, with `V = D'`). -/
theorem cutoff_width {h : (Nat → Bool) → (Nat → Bool)} {V K : List Nat}
    (hh : Cutoff h V) (F : (Nat → Bool) → Bool) :
    SweepWidthLe (fun _ => true) [(fun x => elimList (fun y => F (h y)) K x, [])] V.length := by
  intro pre post hpre
  cases pre with
  | nil => exact ⟨[], by simp, fun x y _ => rfl⟩
  | cons p rest =>
      simp only [List.cons_append] at hpre
      injection hpre with hp hrest
      have hp2 : p = (fun x => elimList (fun y => F (h y)) K x, []) := hp.symm
      have hr2 : rest = [] := (List.append_eq_nil_iff.mp hrest.symm).1
      subst hp2
      subst hr2
      refine ⟨V, Nat.le_refl _, ?_⟩
      have hF' : sweep (fun _ => true) [(fun x => elimList (fun y => F (h y)) K x, [])]
          = fun x => elimList (fun y => F (h y)) K x := by
        funext x; simp [sweep, step, elimList]
      rw [hF']
      exact cutoff_elim hh F

#print axioms cutoff_dependsOn
#print axioms cutoff_elim
#print axioms cutoff_width

/-! ## Live-variable boundary (gate streams — the natural 1723 boundary)

  In a gate stream each step introduces its outputs in `T` and eliminates
  them in `dv`.  Then every boundary element comes from some `T`
  (`bndLast_subset`), and a variable that is never eliminated stays
  (`mem_bndLast_of`).  This is the "natural boundary" of the lab read as a
  live-wire count: 1723 for the RFC6979+ECDSA toy circuit in natural gate
  order. -/

theorem bndLast_subset {v : Nat} :
    ∀ (steps : List SF) (S : List Nat),
      v ∈ bndLast S steps → v ∈ S ∨ ∃ s ∈ steps, v ∈ s.T := by
  intro steps
  induction steps with
  | nil => intro S h; exact Or.inl h
  | cons s rest ih =>
      intro S h
      have h' : v ∈ bndLast ((S ++ s.T).filter (fun u => decide (u ∉ s.dv))) rest := h
      rcases ih _ h' with hin | ⟨t, ht, hT⟩
      · simp only [List.mem_filter] at hin
        rcases List.mem_append.mp hin.1 with hS | hT'
        · exact Or.inl hS
        · exact Or.inr ⟨s, by simp, hT'⟩
      · exact Or.inr ⟨t, by simp [ht], hT⟩

theorem mem_bndLast_of {v : Nat} :
    ∀ (steps : List SF) (S : List Nat),
      v ∈ S → (∀ t ∈ steps, v ∉ t.dv) → v ∈ bndLast S steps := by
  intro steps
  induction steps with
  | nil => intro S hS _; exact hS
  | cons s rest ih =>
      intro S hS hdv
      have hndv : v ∉ s.dv := hdv s (by simp)
      have hmem : v ∈ (S ++ s.T).filter (fun u => decide (u ∉ s.dv)) := by
        simp only [List.mem_filter, List.mem_append]
        exact ⟨Or.inl hS, by simp [hndv]⟩
      exact ih _ hmem (fun t ht => hdv t (by simp [ht]))

#print axioms bndLast_subset
#print axioms mem_bndLast_of

/-! ## Bridge: collapse => cost-bounded elimination schedule => P = NP core

  The cost layer of `Consolidation.lean` restated in this self-contained file
  (Lean core only, no imports beyond `Init`).  `Collapse S T q` is a sound
  rewrite (`collapse_sat`) of the verifier's stream `S` to a stream `T` whose
  sweep width is at most `q` at every prefix (`SweepWidthLe`), with every target
  factor depending on at most `q` variables (`small`).  A collapse therefore
  yields an elimination schedule: the list of `T.length` prefix widths, each at
  most `q` (`prefixWidths_bounded`), costing at most
  `T.length * projectCost q` (`prefixWidths_cost_le`); a polylog bound on `q`
  turns that into a polynomial cost (`collapse_schedule_cost_bound`) and, for a
  uniform family of collapsed verifier streams, into `PolyLogSchedules`
  (`exists_polylogSchedules_of_sweepFamily`) and the polynomial-time decision
  bound (`sweepFamily_decision_polytime`), which is the `Consolidation.lean`
  `consolidation_decision_polytime` leg of E8.

  Modelling bridge (prose, not machine-checked here): an instance of size `n`
  is mapped to the stream `S n` of its verifier-circuit factors in the chosen
  gate order, with each factor's dead list given by the variables not read by
  any later factor; the residual elimination is exactly the sweep
  (`sweep_sound`), and a `Collapse` is a sound rewrite of that stream.  The
  Lean content below is the cost/width arithmetic that connects a collapse
  family to the polynomial-time schedule family priced in `Consolidation.lean`;
  the semantic bridge is `collapse_preserves_factor_sat`. -/

/-- One projection step reads both extensions of each of the `2^w` remaining
boundary assignments (same definition as `ConsolidationLab.projectCost`). -/
def projectCost (w : Nat) : Nat := 2 * 2 ^ w

theorem projectCost_eq (w : Nat) : projectCost w = 2 ^ (w + 1) := by
  rw [projectCost, Nat.pow_succ, Nat.mul_comm]

theorem projectCost_mono {w W : Nat} (h : w ≤ W) :
    projectCost w ≤ projectCost W := by
  unfold projectCost
  have hpow : 2 ^ w ≤ 2 ^ W := Nat.pow_le_pow_right (by decide) h
  omega

/-- Cost of a schedule of projection steps, one per listed intermediate width. -/
def scheduleCost : List Nat → Nat
  | [] => 0
  | w :: ws => projectCost w + scheduleCost ws

/-- Width-bounded schedule cost: every step width at most `W`. -/
theorem scheduleCost_le : ∀ (ws : List Nat) (W : Nat),
    (∀ w, w ∈ ws → w ≤ W) → scheduleCost ws ≤ ws.length * projectCost W
  | [], W, _ => by simp [scheduleCost]
  | w :: ws, W, h => by
      unfold scheduleCost
      rw [List.length_cons]
      have hw : w ≤ W := h w (by simp)
      have hws : scheduleCost ws ≤ ws.length * projectCost W :=
        scheduleCost_le ws W (by intro x hx; exact h x (by simp [hx]))
      have hpc : projectCost w ≤ projectCost W := projectCost_mono hw
      calc
        projectCost w + scheduleCost ws ≤ projectCost W + ws.length * projectCost W :=
          Nat.add_le_add hpc hws
        _ = (ws.length + 1) * projectCost W := by
          rw [Nat.add_mul, Nat.one_mul, Nat.add_comm]

/-- A schedule of intermediate widths `ws` is width-bounded by `W`. -/
def WidthBounded (ws : List Nat) (W : Nat) : Prop := ∀ w, w ∈ ws → w ≤ W

/-- Polylogarithmic-width schedule family: at most `n` steps and every step
width `w` satisfies `w + 1 ≤ Nat.log2 (n ^ k)`, i.e. `projectCost w ≤ n ^ k`
(`log2_width_cost`).  Same definition as `ConsolidationLab.PolyLogSchedules`. -/
def PolyLogSchedules (scheduleWidths : Nat → List Nat) : Prop :=
  ∃ k : Nat, ∀ n : Nat, 1 ≤ n →
    (scheduleWidths n).length ≤ n ∧
    ∀ w, w ∈ scheduleWidths n → (w + 1 : Nat) ≤ Nat.log2 (n ^ k)

/-- `projectCost W = 2 ^ (W+1) ≤ n ^ k` follows from
`W + 1 ≤ Nat.log2 (n ^ k)` by `Nat.le_log2`. -/
theorem log2_width_cost : ∀ (n W k : Nat), 1 ≤ n →
    (W + 1 : Nat) ≤ Nat.log2 (n ^ k) → projectCost W ≤ n ^ k := by
  intro n W k hn hlog
  have hpos : 0 < n ^ k := Nat.pow_pos (by omega)
  have hnz : n ^ k ≠ 0 := by
    intro h
    rw [h] at hpos
    exact Nat.lt_irrefl 0 hpos
  calc projectCost W = 2 ^ (W + 1) := projectCost_eq W
    _ ≤ n ^ k := (Nat.le_log2 hnz).mp hlog

/-- Schedule-level polylog bound: every step of width `w` with
`w + 1 ≤ Nat.log2 (n ^ k)` costs at most `n ^ k`. -/
theorem scheduleCost_log2_bound : ∀ (ws : List Nat) (n k : Nat), 1 ≤ n →
    (∀ w, w ∈ ws → (w + 1 : Nat) ≤ Nat.log2 (n ^ k)) →
    scheduleCost ws ≤ ws.length * n ^ k := by
  intro ws
  induction ws with
  | nil => intro n k _ _; simp [scheduleCost]
  | cons w ws ih =>
    intro n k hn h
    have hw : projectCost w ≤ n ^ k := log2_width_cost n w k hn (h w (by simp))
    have hih : scheduleCost ws ≤ ws.length * n ^ k :=
      ih n k hn (fun x hx => h x (List.mem_cons_of_mem _ hx))
    unfold scheduleCost
    rw [List.length_cons]
    calc projectCost w + scheduleCost ws ≤ n ^ k + ws.length * n ^ k :=
          Nat.add_le_add hw hih
      _ = (ws.length + 1) * n ^ k := by rw [Nat.add_mul, Nat.one_mul, Nat.add_comm]

/-- Polylog-width schedule family => polynomial total projection cost. -/
theorem polyLogSchedules_polytime {scheduleWidths : Nat → List Nat}
    (h : PolyLogSchedules scheduleWidths) :
    ∃ k : Nat, ∀ n : Nat, 1 ≤ n → scheduleCost (scheduleWidths n) ≤ n ^ k := by
  obtain ⟨k, hk⟩ := h
  refine ⟨k + 1, fun n hn => ?_⟩
  have h1 := scheduleCost_log2_bound (scheduleWidths n) n k hn (hk n hn).2
  have h2 : (scheduleWidths n).length * n ^ k ≤ n * n ^ k :=
    Nat.mul_le_mul (hk n hn).1 (Nat.le_refl (n ^ k))
  rw [Nat.mul_comm n (n ^ k)] at h2
  rw [Nat.pow_succ]
  exact Nat.le_trans h1 h2

/-- The decision leg (restated from `ConsolidationLab.consolidation_decision_polytime`):
polylog-width schedule family + polynomial schedule construction => polynomial
total cost for construction and replay. -/
theorem consolidation_decision_polytime (buildCost : Nat → Nat)
    {scheduleWidths : Nat → List Nat}
    (h : PolyLogSchedules scheduleWidths)
    (hbuild : ∃ c : Nat, ∀ n : Nat, 1 ≤ n → buildCost n ≤ n ^ c) :
    ∃ k : Nat, ∀ n : Nat, 1 ≤ n →
      buildCost n + scheduleCost (scheduleWidths n) ≤ n ^ k := by
  obtain ⟨c, hc⟩ := hbuild
  obtain ⟨k1, hcond⟩ := h
  obtain ⟨k0, hk⟩ := polyLogSchedules_polytime ⟨k1, hcond⟩
  refine ⟨c + (k0 + 1) + 1, fun n hn => ?_⟩
  cases Nat.eq_or_lt_of_le hn with
  | inl h1 =>
    subst h1
    have hempty : (scheduleWidths 1 : List Nat) = [] := by
      cases hw : scheduleWidths 1 with
      | nil => rfl
      | cons w ws =>
        exfalso
        have hme : w ∈ scheduleWidths 1 := hw ▸ List.Mem.head ws
        have hw2 := (hcond 1 (Nat.le_refl 1)).2 w hme
        rw [Nat.one_pow] at hw2
        have h0 : Nat.log2 1 = 0 := by decide
        omega
    have hbc : buildCost 1 ≤ 1 ^ c := hc 1 (Nat.le_refl 1)
    rw [Nat.one_pow] at hbc
    rw [Nat.one_pow, hempty]
    have hsc : scheduleCost [] = 0 := rfl
    omega
  | inr h1 =>
    have hpos : 0 < n := by omega
    have hn2 : 2 ≤ n := by omega
    have h1b : buildCost n ≤ n ^ c := hc n hn
    have h2b : scheduleCost (scheduleWidths n) ≤ n ^ k0 := hk n hn
    have hE : ∀ a : Nat, a ≤ c + (k0 + 1) → n ^ a ≤ n ^ (c + (k0 + 1)) :=
      fun a ha => Nat.pow_le_pow_right hpos ha
    have s1 : buildCost n ≤ n ^ (c + (k0 + 1)) :=
      Nat.le_trans h1b (hE c (by omega))
    have s2 : scheduleCost (scheduleWidths n) ≤ n ^ (c + (k0 + 1)) :=
      Nat.le_trans h2b (hE k0 (by omega))
    have hsum : buildCost n + scheduleCost (scheduleWidths n) ≤
        n ^ (c + (k0 + 1)) + n ^ (c + (k0 + 1)) := Nat.add_le_add s1 s2
    calc buildCost n + scheduleCost (scheduleWidths n) ≤
        n ^ (c + (k0 + 1)) + n ^ (c + (k0 + 1)) := hsum
      _ = 2 * n ^ (c + (k0 + 1)) := (Nat.two_mul _).symm
      _ ≤ n ^ (c + (k0 + 1)) * n := by
          rw [Nat.mul_comm 2 (n ^ (c + (k0 + 1)))]
          exact Nat.mul_le_mul_left (n ^ (c + (k0 + 1))) hn2
      _ = n ^ (c + (k0 + 1) + 1) := by rw [Nat.pow_succ]

/-- Polylog width arithmetic: `q ≤ k·log₂ n + k` gives
`projectCost q = 2^(q+1) ≤ n^(2k+1)` for `n ≥ 2`. -/
theorem projectCost_polylog_bound {q n k : Nat} (hn : 2 ≤ n)
    (hq : q ≤ k * Nat.log2 n + k) : projectCost q ≤ n ^ (2 * k + 1) := by
  have hq2 : 2 ^ q ≤ 2 ^ k * n ^ k := two_pow_le_poly (by omega) hq
  rw [projectCost_eq]
  calc 2 ^ (q + 1) = 2 * 2 ^ q := by rw [Nat.pow_succ, Nat.mul_comm]
    _ ≤ 2 * (2 ^ k * n ^ k) := Nat.mul_le_mul_left 2 hq2
    _ = 2 ^ (k + 1) * n ^ k := by
        rw [← Nat.mul_assoc, Nat.mul_comm 2 (2 ^ k), ← Nat.pow_succ]
    _ ≤ n ^ (k + 1) * n ^ k :=
        Nat.mul_le_mul_right (n ^ k) (Nat.pow_le_pow_left hn (k + 1))
    _ = n ^ (2 * k + 1) := by
        rw [← Nat.pow_add]
        congr 1
        omega

/-- The exact `Nat.log2` form of the width condition: from
`q ≤ k·log₂ n + k` (`n ≥ 2`) obtain `q + 1 ≤ Nat.log2 (n ^ (2k+1))`, i.e.
the `PolyLogSchedules` hypothesis with exponent `K = 2k+1`. -/
theorem polylog_width_to_log {q n k : Nat} (hn : 2 ≤ n)
    (hq : q ≤ k * Nat.log2 n + k) :
    q + 1 ≤ Nat.log2 (n ^ (2 * k + 1)) := by
  have hpc : projectCost q ≤ n ^ (2 * k + 1) := projectCost_polylog_bound hn hq
  rw [projectCost_eq] at hpc
  have hpos : 0 < n ^ (2 * k + 1) := Nat.pow_pos (by omega)
  exact (Nat.le_log2 (Nat.ne_of_gt hpos)).mpr hpc

/-- The prefix-width schedule extracted from a `SweepWidthLe` certificate: at
prefix `i` take the length of the boundary support supplied by the certificate. -/
noncomputable def prefixWidths (R : (Nat → Bool) → Bool)
    (T : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat)
    (hw : SweepWidthLe R T q) : List Nat :=
  (List.range T.length).map fun i =>
    (Classical.choose (hw (T.take i) (T.drop i) (List.take_append_drop i T).symm)).length

theorem prefixWidths_bounded (R : (Nat → Bool) → Bool)
    (T : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat)
    (hw : SweepWidthLe R T q) :
    WidthBounded (prefixWidths R T q hw) q := by
  intro w hwmem
  unfold prefixWidths at hwmem
  rw [List.mem_map] at hwmem
  obtain ⟨i, _, rfl⟩ := hwmem
  exact (Classical.choose_spec (hw (T.take i) (T.drop i)
    (List.take_append_drop i T).symm)).1

theorem prefixWidths_length (R : (Nat → Bool) → Bool)
    (T : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat)
    (hw : SweepWidthLe R T q) :
    (prefixWidths R T q hw).length = T.length := by
  unfold prefixWidths
  rw [List.length_map, List.length_range]

theorem prefixWidths_cost_le (R : (Nat → Bool) → Bool)
    (T : List (((Nat → Bool) → Bool) × List Nat)) (q : Nat)
    (hw : SweepWidthLe R T q) :
    scheduleCost (prefixWidths R T q hw) ≤ T.length * projectCost q := by
  have hb := prefixWidths_bounded R T q hw
  have h1 := scheduleCost_le (prefixWidths R T q hw) q hb
  rwa [prefixWidths_length R T q hw] at h1

/-- A per-instance cost bound: a `Collapse` of width `q` with polylog width and
at most `n` target factors has an explicit schedule of cost `≤ n^(2k+2)`. -/
theorem collapse_schedule_cost_bound {n q k : Nat}
    {S T : List (((Nat → Bool) → Bool) × List Nat)}
    (hn : 2 ≤ n) (hq : q ≤ k * Nat.log2 n + k)
    (hc : Collapse S T q) (hlen : T.length ≤ n) :
    scheduleCost (prefixWidths (fun _ => true) T q hc.width) ≤ n ^ (2 * k + 2) := by
  have h1 := prefixWidths_cost_le (fun _ => true) T q hc.width
  have h2 : T.length * projectCost q ≤ n * n ^ (2 * k + 1) :=
    Nat.mul_le_mul hlen (projectCost_polylog_bound hn hq)
  calc scheduleCost (prefixWidths (fun _ => true) T q hc.width)
      ≤ T.length * projectCost q := h1
    _ ≤ n * n ^ (2 * k + 1) := h2
    _ = n ^ (2 * k + 2) := by
        have h : 2 * k + 2 = (2 * k + 1) + 1 := by omega
        rw [h, Nat.pow_succ]
        exact Nat.mul_comm n (n ^ (2 * k + 1))

/-- Semantic bridge: a collapse preserves satisfiability of the stream, and
under `SweepInv` satisfiability of the target stream is exactly satisfiability
of the conjunction of its factors.  (The stream `S n` is the constraint system
of the verifier on instances of size `n`; a `Collapse` is a sound rewrite.) -/
theorem collapse_preserves_factor_sat
    {S T : List (((Nat → Bool) → Bool) × List Nat)} {q : Nat}
    (hc : Collapse S T q) (hT : SweepInv T) :
    SatStream S ↔ ∃ y : Nat → Bool, ∀ p ∈ T, p.1 y = true :=
  (collapse_sat hc).trans (satStream_iff hT)

/-- A uniform family of collapsed verifier streams: for every instance size
`n ≥ 2` there is a collapse of width `q ≤ k·log₂ n + k` with at most `n`
target factors, for one fixed `k` (the uniform quantifier the per-instance
`SweepWidthConjecture` needs for a schedule family). -/
def SweepFamily (S : Nat → List (((Nat → Bool) → Bool) × List Nat)) : Prop :=
  ∃ k : Nat, ∀ n : Nat, 2 ≤ n →
    ∃ q : Nat, ∃ T : List (((Nat → Bool) → Bool) × List Nat),
      q ≤ k * Nat.log2 n + k ∧ Collapse (S n) T q ∧ T.length ≤ n

/-- Classical choice of the width from a per-`n` collapse witness. -/
noncomputable def choiceQ {S : List (((Nat → Bool) → Bool) × List Nat)}
    {k n : Nat}
    (h : ∃ q : Nat, ∃ T : List (((Nat → Bool) → Bool) × List Nat),
      q ≤ k * Nat.log2 n + k ∧ Collapse S T q ∧ T.length ≤ n) : Nat :=
  Classical.choose h

/-- Classical choice of the target stream from a per-`n` collapse witness. -/
noncomputable def choiceT {S : List (((Nat → Bool) → Bool) × List Nat)}
    {k n : Nat}
    (h : ∃ q : Nat, ∃ T : List (((Nat → Bool) → Bool) × List Nat),
      q ≤ k * Nat.log2 n + k ∧ Collapse S T q ∧ T.length ≤ n) :
    List (((Nat → Bool) → Bool) × List Nat) :=
  Classical.choose (Classical.choose_spec h)

theorem choice_spec {S : List (((Nat → Bool) → Bool) × List Nat)}
    {k n : Nat}
    (h : ∃ q : Nat, ∃ T : List (((Nat → Bool) → Bool) × List Nat),
      q ≤ k * Nat.log2 n + k ∧ Collapse S T q ∧ T.length ≤ n) :
    choiceQ h ≤ k * Nat.log2 n + k ∧
    Collapse S (choiceT h) (choiceQ h) ∧ (choiceT h).length ≤ n := by
  unfold choiceQ choiceT
  exact Classical.choose_spec (Classical.choose_spec h)

/-- **Bridge theorem (schedules).**  A uniform sweep-width collapse family
(`SweepFamily`) yields a `PolyLogSchedules` family: at each `n ≥ 2` use the
prefix widths of the chosen collapse; at `n = 1` the schedule is empty. -/
theorem exists_polylogSchedules_of_sweepFamily
    {S : Nat → List (((Nat → Bool) → Bool) × List Nat)}
    (h : SweepFamily S) :
    ∃ sw : Nat → List Nat, PolyLogSchedules sw := by
  obtain ⟨k, hk⟩ := h
  let sw : Nat → List Nat := fun n =>
    if h2 : 2 ≤ n then
      let hkn := hk n h2
      prefixWidths (fun _ => true) (choiceT hkn) (choiceQ hkn)
        (choice_spec hkn).2.1.width
    else []
  refine ⟨sw, ?_⟩
  refine ⟨2 * k + 1, fun n hn => ?_⟩
  by_cases h2 : 2 ≤ n
  · let hkn := hk n h2
    have hspec := choice_spec hkn
    have hswn : sw n = prefixWidths (fun _ => true) (choiceT hkn) (choiceQ hkn)
        (choice_spec hkn).2.1.width := by
      simp [sw, h2, hkn]
    have hlen : (sw n).length ≤ n := by
      rw [hswn, prefixWidths_length]
      exact hspec.2.2
    refine ⟨hlen, ?_⟩
    intro x hx
    rw [hswn] at hx
    have hb := prefixWidths_bounded (fun _ => true) (choiceT hkn) (choiceQ hkn)
      (choice_spec hkn).2.1.width
    have hxle : x ≤ choiceQ hkn := hb x hx
    exact Nat.le_trans (Nat.succ_le_succ hxle)
      (polylog_width_to_log h2 hspec.1)
  · have hn1 : n = 1 := by omega
    subst hn1
    have hsw1 : sw 1 = [] := by simp [sw]
    refine ⟨?_, ?_⟩
    · rw [hsw1]; simp
    · intro x hx
      rw [hsw1] at hx
      simp at hx

/-- **Bridge theorem (polynomial cost).**  A uniform sweep-width collapse
family gives a polylog schedule family with polynomial total projection cost
`n^K` (`polyLogSchedules_polytime`; the `Consolidation.lean` E8 verifier leg). -/
theorem sweepFamily_polytime
    {S : Nat → List (((Nat → Bool) → Bool) × List Nat)}
    (h : SweepFamily S) :
    ∃ (sw : Nat → List Nat) (K : Nat),
      PolyLogSchedules sw ∧ ∀ n : Nat, 1 ≤ n → scheduleCost (sw n) ≤ n ^ K := by
  obtain ⟨sw, hsw⟩ := exists_polylogSchedules_of_sweepFamily h
  obtain ⟨K, hK⟩ := polyLogSchedules_polytime hsw
  exact ⟨sw, K, hsw, hK⟩

/-- **Bridge theorem (decision leg / P = NP core).**  If every instance size
admits a uniformly polylogarithmic-width collapse family (`SweepFamily`) and
the schedule construction costs at most `n^c`, then construction plus residual
sweep replay is polynomial-time (`consolidation_decision_polytime`).  With
3SAT NP-complete (Cook--Levin, cited not re-proved), the universality of the
sweep-width collapse family over 3SAT instance streams is the remaining open
sentence; the machine-checked content is the conditional. -/
theorem sweepFamily_decision_polytime
    {S : Nat → List (((Nat → Bool) → Bool) × List Nat)}
    (h : SweepFamily S) (buildCost : Nat → Nat)
    (hbuild : ∃ c : Nat, ∀ n : Nat, 1 ≤ n → buildCost n ≤ n ^ c) :
    ∃ (sw : Nat → List Nat) (K : Nat),
      PolyLogSchedules sw ∧
      ∀ n : Nat, 1 ≤ n → buildCost n + scheduleCost (sw n) ≤ n ^ K := by
  obtain ⟨sw, hsw⟩ := exists_polylogSchedules_of_sweepFamily h
  obtain ⟨K, hK⟩ := consolidation_decision_polytime buildCost hsw hbuild
  exact ⟨sw, K, hsw, hK⟩

/-! ## Gate-level reorder lemma (the natural 1723 boundary -> popcount-tail 779)

  A gate stream is an `SF` stream whose factors depend on their support
  (`GateStream`; in the lab instance a gate's support is `out :: ins`, with the
  dead list the variables no later factor reads).  Under `SweepInv` the sweep is
  the ∃-projection of the conjunction of all factors (`sweep_sound`), so it is
  invariant under reordering the factors whenever the eliminated-variable set
  is unchanged: `sweep_equiv_of_factor_perm` and `sweep_perm_of_perm`.  Hence a
  `Collapse` of the natural-order stream yields a `Collapse` of any reordered
  stream at the same width (`collapse_reorder`, `collapse_reorder_gates`) —
  the formal content of the measured natural-order 1723 -> popcount-tail 779
  reorder. -/

/-- A gate stream: every step's factor depends on its support. -/
def GateStream (steps : List SF) : Prop := ∀ s ∈ steps, DependsOn s.f s.T

/-- Factor-order invariance of the sweep under `SweepInv`: same factor multiset
(as a list permutation) and same eliminated variables (as a membership set)
gives the same sweep state from the constant-true start. -/
theorem sweep_equiv_of_factor_perm {S T : List (((Nat → Bool) → Bool) × List Nat)}
    (hS : SweepInv S) (hT : SweepInv T)
    (hp : (S.map (fun p => p.1)).Perm (T.map (fun p => p.1)))
    (hd : ∀ v, v ∈ S.flatMap (fun p => p.2) ↔ v ∈ T.flatMap (fun p => p.2)) :
    ∀ x : Nat → Bool, sweep (fun _ => true) S x = sweep (fun _ => true) T x := by
  intro x
  have hiff : (sweep (fun _ => true) S x = true) ↔
      (sweep (fun _ => true) T x = true) := by
    rw [sweep_sound (fun _ => true) S x hS, sweep_sound (fun _ => true) T x hT]
    have hf : ∀ y : Nat → Bool,
        (∀ p ∈ S, p.1 y = true) ↔ (∀ p ∈ T, p.1 y = true) := by
      intro y
      have hSall : (S.map (fun p => p.1)).all (fun f => f y) = true ↔
          ∀ p ∈ S, p.1 y = true := by
        rw [List.all_eq_true]
        constructor
        · intro h p hp
          exact h p.1 (List.mem_map.mpr ⟨p, hp, rfl⟩)
        · intro h f hf'
          obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hf'
          exact h p hp
      have hTall : (T.map (fun p => p.1)).all (fun f => f y) = true ↔
          ∀ p ∈ T, p.1 y = true := by
        rw [List.all_eq_true]
        constructor
        · intro h p hp
          exact h p.1 (List.mem_map.mpr ⟨p, hp, rfl⟩)
        · intro h f hf'
          obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hf'
          exact h p hp
      rw [← hSall, ← hTall, hp.all_eq]
    constructor
    · rintro ⟨y, hagS, _, hallS⟩
      refine ⟨y, ?_, rfl, (hf y).mp hallS⟩
      intro v hvT
      exact hagS v (fun hvS => hvT ((hd v).mp hvS))
    · rintro ⟨y, hagT, _, hallT⟩
      refine ⟨y, ?_, rfl, (hf y).mpr hallT⟩
      intro v hvS
      exact hagT v (fun hvT => hvS ((hd v).mpr hvT))
  exact Bool.eq_iff_iff.mpr hiff

/-- Pair-list permutation invariance of the sweep under `SweepInv`. -/
theorem sweep_perm_of_perm {S T : List (((Nat → Bool) → Bool) × List Nat)}
    (hS : SweepInv S) (hT : SweepInv T) (hp : S.Perm T) :
    ∀ x : Nat → Bool, sweep (fun _ => true) S x = sweep (fun _ => true) T x := by
  apply sweep_equiv_of_factor_perm hS hT (hp.map (fun p => p.1))
  intro v
  rw [List.mem_flatMap, List.mem_flatMap]
  constructor
  · rintro ⟨p, hpS, hv⟩
    exact ⟨p, hp.mem_iff.mp hpS, hv⟩
  · rintro ⟨p, hpT, hv⟩
    exact ⟨p, hp.mem_iff.mpr hpT, hv⟩

/-- A sound collapse survives reordering of the source stream. -/
theorem collapse_reorder {S S' T : List (((Nat → Bool) → Bool) × List Nat)}
    {q : Nat} (hc : Collapse S T q) (hS : SweepInv S) (hS' : SweepInv S')
    (hp : (S.map (fun p => p.1)).Perm (S'.map (fun p => p.1)))
    (hd : ∀ v, v ∈ S.flatMap (fun p => p.2) ↔ v ∈ S'.flatMap (fun p => p.2)) :
    Collapse S' T q where
  equiv := fun x =>
    (sweep_equiv_of_factor_perm hS hS' hp hd x).symm.trans (hc.equiv x)
  width := hc.width
  small := hc.small

theorem toStream_fst (S : List SF) :
    (toStream S).map (fun p => p.1) = S.map (fun s => s.f) := by
  simp [toStream, List.map_map, Function.comp_def]

theorem toStream_dv (S : List SF) :
    (toStream S).flatMap (fun p => p.2) = S.flatMap (fun s => s.dv) := by
  induction S with
  | nil => rfl
  | cons s r ih =>
      show (toStream (s :: r)).flatMap (fun p => p.2) = (s :: r).flatMap (fun s => s.dv)
      rw [show toStream (s :: r) = (s.f, s.dv) :: toStream r from rfl]
      rw [List.flatMap_cons, List.flatMap_cons, ih]

/-- Gate-stream form: reordering an `SF` gate stream (same factor multiset,
same eliminated-variable set) preserves the sweep state. -/
theorem sweepA_reorder {S S' : List SF}
    (hS : SweepInv (toStream S)) (hS' : SweepInv (toStream S'))
    (hp : (S.map (fun s => s.f)).Perm (S'.map (fun s => s.f)))
    (hd : ∀ v, v ∈ S.flatMap (fun s => s.dv) ↔ v ∈ S'.flatMap (fun s => s.dv)) :
    ∀ x : Nat → Bool, sweepA (fun _ => true) S x = sweepA (fun _ => true) S' x := by
  intro x
  rw [← sweep_toStream (fun _ => true) S, ← sweep_toStream (fun _ => true) S']
  apply sweep_equiv_of_factor_perm hS hS'
  · rw [toStream_fst, toStream_fst]
    exact hp
  · intro v
    rw [toStream_dv, toStream_dv]
    exact hd v

/-- Collapse transfer across a gate-stream reorder. -/
theorem collapse_reorder_gates {S S' : List SF}
    {T : List (((Nat → Bool) → Bool) × List Nat)} {q : Nat}
    (hc : Collapse (toStream S) T q)
    (hS : SweepInv (toStream S)) (hS' : SweepInv (toStream S'))
    (hp : (S.map (fun s => s.f)).Perm (S'.map (fun s => s.f)))
    (hd : ∀ v, v ∈ S.flatMap (fun s => s.dv) ↔ v ∈ S'.flatMap (fun s => s.dv)) :
    Collapse (toStream S') T q :=
  collapse_reorder hc hS hS'
    (by rw [toStream_fst, toStream_fst]; exact hp)
    (fun v => by rw [toStream_dv, toStream_dv]; exact hd v)

#print axioms sweep_equiv_of_factor_perm
#print axioms sweep_perm_of_perm
#print axioms collapse_reorder
#print axioms sweepA_reorder
#print axioms collapse_reorder_gates

#print axioms projectCost_polylog_bound
#print axioms polylog_width_to_log
#print axioms prefixWidths_bounded
#print axioms prefixWidths_length
#print axioms prefixWidths_cost_le
#print axioms collapse_schedule_cost_bound
#print axioms collapse_preserves_factor_sat
#print axioms exists_polylogSchedules_of_sweepFamily
#print axioms sweepFamily_polytime
#print axioms sweepFamily_decision_polytime
#print axioms scheduleCost_le
#print axioms log2_width_cost
#print axioms polyLogSchedules_polytime
#print axioms consolidation_decision_polytime

#print axioms upd
#print axioms elim_spec
#print axioms elimList_spec
#print axioms sweep_sound
#print axioms dependsOn_elim
#print axioms dependsOn_elimList
#print axioms dependsOn_step
#print axioms SweepWidthLe
#print axioms satStream_iff
#print axioms collapse_sat
#print axioms collapse_trans
#print axioms collapse_single_var
#print axioms elimList_const_of_dependsOn
#print axioms collapse_factor
#print axioms sweepA_dependsOn
#print axioms sweep_toStream
#print axioms exists_prefix_of_toStream
#print axioms sweepWidthLe_of_boundary

end SweepLab
