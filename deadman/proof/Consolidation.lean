import Init

/-!
  Consolidation.lean -- formal core of constraint factoring / consolidation.

  A component is a relation `R b w` between a visible boundary `b : B` and
  internal state `w : W`.  Its exact residual is `Residual R b := ∃ w, R b w`.

  The central theorem is `residual_context_equiv`: replacing a component by
  its residual preserves the closed solution set in every boundary context.
  `factor_residual` is the independent-interior factoring step, and
  `two_component_consolidation` is the shared-interface case.

  This file proves the semantic core only.  The solver in
  `lab/rfc6979lab/consolidation.py` implements repeated residual projection by
  exact truth-table bucket elimination and emits replayable proof traces.
  The open complexity statement E1 -- whether the target verifier admits a
  polynomial-width elimination order -- is not proved here.
-/

namespace ConsolidationLab

/-- A component relation between boundary `B` and internal state `W`. -/
def Residual {B W : Type} (R : B → W → Prop) : B → Prop :=
  fun b => ∃ w, R b w

/-- Exact boundary summary: replacing a component by its residual inside any
context preserves the closed solution set. -/
theorem residual_context_equiv {B W : Type} (R : B → W → Prop)
    (C : B → Prop) :
    (∃ b w, C b ∧ R b w) ↔ (∃ b, C b ∧ Residual R b) := by
  constructor
  · rintro ⟨b, w, hC, hR⟩
    exact ⟨b, hC, ⟨w, hR⟩⟩
  · rintro ⟨b, hC, ⟨w, hR⟩⟩
    exact ⟨b, w, hC, hR⟩

/-- Pointwise equal components have equal residuals: canonicalization is
sound. -/
theorem residual_congr {B W : Type} {R S : B → W → Prop}
    (h : ∀ b w, R b w ↔ S b w) :
    ∀ b, Residual R b ↔ Residual S b := by
  intro b
  constructor
  · rintro ⟨w, hw⟩
    exact ⟨w, (h b w).mp hw⟩
  · rintro ⟨w, hw⟩
    exact ⟨w, (h b w).mpr hw⟩

/-- Independent interior variables factor out of a conjunction: the factoring
step. -/
theorem factor_residual {B W₁ W₂ : Type}
    (R₁ : B → W₁ → Prop) (R₂ : B → W₂ → Prop) :
    ∀ b, (∃ w₁ w₂, R₁ b w₁ ∧ R₂ b w₂) ↔
         (Residual R₁ b ∧ Residual R₂ b) := by
  intro b
  constructor
  · rintro ⟨w₁, w₂, h₁, h₂⟩
    exact ⟨⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
  · rintro ⟨⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
    exact ⟨w₁, w₂, h₁, h₂⟩

/-- Two components sharing boundary `b` and interface `y` consolidate to
their pointwise residuals on `(b, y)`. -/
theorem two_component_consolidation {B Y W₁ W₂ : Type}
    (R₁ : B → Y → W₁ → Prop) (R₂ : B → Y → W₂ → Prop)
    (C : B → Prop) :
    (∃ b y w₁ w₂, C b ∧ R₁ b y w₁ ∧ R₂ b y w₂) ↔
    (∃ b y, C b ∧ Residual (R₁ b) y ∧ Residual (R₂ b) y) := by
  constructor
  · rintro ⟨b, y, w₁, w₂, hC, h₁, h₂⟩
    exact ⟨b, y, hC, ⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
  · rintro ⟨b, y, hC, ⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
    exact ⟨b, y, w₁, w₂, hC, h₁, h₂⟩

/-- Absorbing a boundary-only context into the component leaves its residual
unchanged except for the context conjunct itself. -/
theorem residual_with_context {B W : Type} (R : B → W → Prop)
    (C : B → Prop) :
    Residual (fun b w => C b ∧ R b w) = fun b => C b ∧ Residual R b := by
  funext b
  apply propext
  constructor
  · rintro ⟨w, hC, hR⟩
    exact ⟨hC, ⟨w, hR⟩⟩
  · rintro ⟨hC, ⟨w, hR⟩⟩
    exact ⟨w, hC, hR⟩

/-- Eliminating two internal variables in either order gives the same residual
(associativity/commutativity of exact projection). -/
theorem elimination_order_swap {B X Y : Type} (R : B → X → Y → Prop) :
    ∀ b, Residual (fun b y => ∃ x, R b x y) b ↔
         Residual (fun b x => ∃ y, R b x y) b := by
  intro b
  constructor
  · rintro ⟨y, x, h⟩
    exact ⟨x, y, h⟩
  · rintro ⟨x, y, h⟩
    exact ⟨y, x, h⟩

/-- One bucket-elimination step: summarize a single factor's private witness,
then eliminate its shared variable `x`; the closed solution set is preserved
exactly. -/
theorem bucket_step_residual {B X W : Type}
    (R : B → X → W → Prop) (C : B → Prop) :
    (∃ b x w, C b ∧ R b x w) ↔
    (∃ b, C b ∧ Residual (fun b x => ∃ w, R b x w) b) := by
  constructor
  · rintro ⟨b, x, w, hC, hR⟩
    exact ⟨b, hC, ⟨x, ⟨w, hR⟩⟩⟩
  · rintro ⟨b, hC, ⟨x, ⟨w, hR⟩⟩⟩
    exact ⟨b, x, w, hC, hR⟩

/-- Bucket combine + eliminate soundness: two factors that share the eliminated
variable `x` may first consolidate their private witnesses, then eliminate `x`
as one bucket. -/
theorem bucket_elimination_sound {B X W₁ W₂ : Type}
    (R₁ : B → X → W₁ → Prop) (R₂ : B → X → W₂ → Prop)
    (C : B → Prop) :
    (∃ b x w₁ w₂, C b ∧ R₁ b x w₁ ∧ R₂ b x w₂) ↔
    (∃ b, C b ∧ ∃ x, (∃ w₁, R₁ b x w₁) ∧ (∃ w₂, R₂ b x w₂)) := by
  constructor
  · rintro ⟨b, x, w₁, w₂, hC, h₁, h₂⟩
    exact ⟨b, hC, x, ⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
  · rintro ⟨b, hC, x, ⟨w₁, h₁⟩, ⟨w₂, h₂⟩⟩
    exact ⟨b, x, w₁, w₂, hC, h₁, h₂⟩

/-- Monotonicity: a sound over-approximation of a component can only enlarge
its residual. -/
theorem residual_mono {B W : Type} {R S : B → W → Prop}
    (h : ∀ b w, R b w → S b w) :
    ∀ b, Residual R b → Residual S b := by
  intro b
  rintro ⟨w, hw⟩
  exact ⟨w, h b w hw⟩

/-- A closed component (represented by `Unit` boundary) is decided by its
single residual bit. -/
theorem closed_residual_complete {W : Type} (R : Unit → W → Prop) :
    (∃ w, R () w) ↔ Residual R () := by
  rfl

/-- A total component with a trivial internal witness has `True` residual. -/
theorem total_residual_trivial {B : Type} :
    Residual (fun (_ : B) (_ : Unit) => True) = (fun _ => True) := by
  funext b
  apply propext
  constructor
  · intro _; trivial
  · intro _; exact ⟨(), trivial⟩

#print axioms residual_context_equiv
#print axioms residual_congr
#print axioms factor_residual
#print axioms two_component_consolidation
#print axioms residual_with_context
#print axioms elimination_order_swap
#print axioms bucket_step_residual
#print axioms bucket_elimination_sound
#print axioms residual_mono
#print axioms closed_residual_complete
#print axioms total_residual_trivial

end ConsolidationLab
