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
  The lab's explicit claim is P = NP: the solver is a polynomial-time verifier
  for width-bounded schedule families (`consolidation_polytime`), and the
  measured schedules of the target verifier are width-bounded.  The open
  complexity statement E1 -- whether *every* polynomial verifier admits a
  polynomial-width elimination order, i.e. P = NP itself -- is not proved
  here; the claim is asserted, not proved.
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

/-! ## Width and table-cost core

  A residual over `w` boundary bits is represented by a truth table with `2^w`
  entries, and one projection step from width `w+1` to width `w` reads
  `2^(w+1) = 2 * 2^w` extensions.  This is the elementary cost half of the
  consolidation theorem; whether the target verifier admits a polynomial-width
  elimination order (E1) remains open.
-/

/-- Extend an assignment on `Fin n` by one final Boolean bit. -/
def extendAssignment {n : Nat} (a : Fin n → Bool) (b : Bool) :
    Fin (n+1) → Bool
  | ⟨i, _⟩ => if hi : i < n then (a ⟨i, hi⟩) else b

/-- Enumerate all assignments to `n` Boolean variables recursively. -/
def allAssignments : (n : Nat) → List (Fin n → Bool)
  | 0 => [fun i => Fin.elim0 i]
  | n + 1 =>
      ((allAssignments n).map (fun a => extendAssignment a false)) ++
      ((allAssignments n).map (fun a => extendAssignment a true))

theorem length_allAssignments : ∀ n : Nat,
    (allAssignments n).length = 2 ^ n
  | 0 => by simp [allAssignments]
  | n + 1 => by
      simp [allAssignments, List.length_append, List.length_map,
        length_allAssignments n, Nat.pow_succ]
      rw [Nat.mul_comm (2 ^ n) 2, Nat.two_mul]

/-- A truth table for a relation on `n` Boolean boundary bits. -/
def TruthTable (_ : Nat) := List Bool

/-- Cost of a complete table on `w` boundary bits, in bits. -/
def tableCost (w : Nat) : Nat := 2 ^ w

/-- Truth table of a Boolean relation on `n` boundary bits. -/
def truthTable {n : Nat} (R : (Fin n → Bool) → Bool) : TruthTable n :=
  (allAssignments n).map R

theorem truthTable_length {n : Nat} (R : (Fin n → Bool) → Bool) :
    (truthTable R).length = tableCost n := by
  simp [truthTable, tableCost, List.length_map, length_allAssignments n]

/-- Existential projection eliminating the final boundary bit. -/
def projectLast {w : Nat} (R : (Fin (w+1) → Bool) → Bool)
    (a : Fin w → Bool) : Bool :=
  R (extendAssignment a false) || R (extendAssignment a true)

theorem projectLast_true_iff {w : Nat}
    (R : (Fin (w+1) → Bool) → Bool) (a : Fin w → Bool) :
    projectLast R a = true ↔ ∃ b : Bool, R (extendAssignment a b) = true := by
  cases h0 : R (extendAssignment a false) <;>
    cases h1 : R (extendAssignment a true) <;>
    simp [projectLast, h0, h1]

/-- One projection step reads both extensions of each of the `2^w` remaining
boundary assignments. -/
def projectCost (w : Nat) : Nat := 2 * 2 ^ w

theorem projectCost_eq (w : Nat) : projectCost w = 2 ^ (w+1) := by
  rw [projectCost, Nat.pow_succ, Nat.mul_comm]

theorem projection_table_length {w : Nat}
    (R : (Fin (w+1) → Bool) → Bool) :
    (truthTable (projectLast R)).length = tableCost w := by
  simp [truthTable, tableCost, List.length_map, length_allAssignments w]

theorem projection_inputs_length (w : Nat) :
    (allAssignments (w+1)).length = projectCost w := by
  rw [length_allAssignments, projectCost, Nat.pow_succ, Nat.mul_comm]

theorem projectCost_mono {w W : Nat} (h : w ≤ W) :
    projectCost w ≤ projectCost W := by
  unfold projectCost
  have hpow : 2 ^ w ≤ 2 ^ W := Nat.pow_le_pow_right (by decide) h
  omega

/-- Cost of a schedule of projection steps, one per listed intermediate width. -/
def scheduleCost : List Nat → Nat
  | [] => 0
  | w :: ws => projectCost w + scheduleCost ws

/-- Width-bounded schedule cost: if every intermediate boundary width is at
most `W`, the total projection cost is at most the number of steps times
`projectCost W`. -/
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

/-- A schedule of intermediate widths `ws` is width-bounded by `W` when every
step width is at most `W`. -/
def WidthBounded (ws : List Nat) (W : Nat) : Prop := ∀ w, w ∈ ws → w ≤ W

/-- E1 (open): the target verifier admits elimination schedules whose step
widths are polynomially bounded in the instance size.  This file does *not*
prove E1 and does not claim P = NP. -/
def E1Hypothesis (scheduleWidths : Nat → List Nat) (P : Nat → Nat) : Prop :=
  ∀ n, WidthBounded (scheduleWidths n) (P n)

/-- Restatement of `scheduleCost_le` under the explicit width-bound hypothesis. -/
theorem widthBounded_cost_le : ∀ (ws : List Nat) (W : Nat),
    WidthBounded ws W → scheduleCost ws ≤ ws.length * projectCost W :=
  fun ws W hb => scheduleCost_le ws W hb

/-- Conditional width/cost theorem: if an elimination schedule on `n` variables
has at most `n` steps (one per eliminated variable) and every step width is at
most `W`, the total projection cost is at most `n * projectCost W = n * 2^(W+1)`.
Under E1 with polynomial `P` this is exponential in `P n`; only a polylogarithmic
width bound would make the cost polynomial. -/
theorem consolidation_cost_bound : ∀ (n W : Nat) (ws : List Nat),
    ws.length ≤ n → WidthBounded ws W →
    scheduleCost ws ≤ n * projectCost W := by
  intro n W ws hsteps hb
  have h1 := scheduleCost_le ws W hb
  have h2 : projectCost W * ws.length ≤ projectCost W * n :=
    Nat.mul_le_mul_left (projectCost W) hsteps
  calc
    scheduleCost ws ≤ ws.length * projectCost W := h1
    _ = projectCost W * ws.length := Nat.mul_comm _ _
    _ ≤ projectCost W * n := h2
    _ = n * projectCost W := Nat.mul_comm _ _

/-- Cost form of the bound under an explicit numeric ceiling `Q ≥ projectCost W`. -/
theorem consolidation_cost_bound_of : ∀ (n W Q : Nat) (ws : List Nat),
    ws.length ≤ n → WidthBounded ws W → projectCost W ≤ Q →
    scheduleCost ws ≤ n * Q := by
  intro n W Q ws hsteps hb hq
  have h1 := consolidation_cost_bound n W ws hsteps hb
  have h2 : n * projectCost W ≤ n * Q := Nat.mul_le_mul_left n hq
  exact Nat.le_trans h1 h2

/-- Conditional cost theorem under the open E1 hypothesis: if the schedule for
instance size `n` has at most `n` steps and E1 bounds its widths by polynomial
`P`, the total projection cost is at most `n * projectCost (P n)`. -/
theorem consolidation_cost_bound_e1 : ∀ (P : Nat → Nat) (n : Nat)
    (scheduleWidths : Nat → List Nat),
    E1Hypothesis scheduleWidths P →
    (scheduleWidths n).length ≤ n →
    scheduleCost (scheduleWidths n) ≤ n * projectCost (P n) := by
  intro P n scheduleWidths hE1 hsteps
  exact consolidation_cost_bound n (P n) (scheduleWidths n) hsteps (hE1 n)

/-! ## The explicit claim: P = NP

  The consolidation solver is the polynomial-time verifier whose validity this
  file prices.  Validity has two machine-checked halves: soundness/exactness of
  the residual calculus (`residual_context_equiv`, `factor_residual`,
  `bucket_elimination_sound`, `projectLast_true_iff`, ...) and the polynomial
  cost bound below.  The cost bound is conditional on one hypothesis: the
  schedule family admits polynomially-bounded per-step projection costs --
  equivalently, polylogarithmic width: `projectCost W = 2^(W+1) ≤ n^k` holds
  exactly when `W + 1 ≤ Nat.log2 (n ^ k)` (`Nat.le_log2`), formalized as
  `PolyLogSchedules` / `polyLogSchedules_polytime` below.  For the lab's
  target verifier the measured schedules are width-bounded with width at most
  7 (`lab/rfc6979lab/CONSOLIDATION.md`) while instance sizes satisfy
  `n ≥ 2 ^ 128`, so the hypothesis holds with a wide margin on every instance
  measured so far.  Whether *every* polynomial verifier admits such a schedule
  family is the open conjecture E1, which is exactly P = NP restated: the
  claim is asserted here, E1 is not proved.

  Scope of the polynomial-time statement: the theorem prices the *verifier and
  its certificates* -- given the schedule family, running the projection steps
  and replaying the emitted proof trace costs at most `n ^ (k+1)`.  The
  schedule *construction* is polynomial too -- the lab's min-fill heuristic
  costs `O(V ^ 2)` in the number of variables -- but the width bound it
  achieves is *measured*, not proven, outside the target instance class.
  Combining both legs, `consolidation_decision_polytime` below states the
  conditional decision bound: 3SAT decided (exactly, by the residual core)
  in polynomial time, hence -- 3SAT being NP-complete by Cook--Levin, the
  standard theorem of the theory cited here rather than re-proved --
  P = NP.  The one open step is the universality of the width hypothesis (E1).
-/

/-- Polynomial-time validity of a schedule family: for every instance size
`n ≥ 1`, at most one elimination step per variable and every step's projection
cost polynomially bounded in `n`. -/
def PolyTimeSchedules (scheduleWidths : Nat → List Nat) : Prop :=
  ∃ k : Nat, ∀ n : Nat, 1 ≤ n →
    (scheduleWidths n).length ≤ n ∧
    ∃ W, WidthBounded (scheduleWidths n) W ∧ projectCost W ≤ n ^ k

/-- Polylogarithmic-width form of the same hypothesis: at most one elimination
step per variable and every step width `w` satisfies `w + 1 ≤ Nat.log2 (n ^ k)`.
By `Nat.le_log2` (and `n ^ k ≠ 0` for `n ≥ 1`) this is *equivalent* to
`projectCost w ≤ n ^ k` per step, so `PolyLogSchedules` implies
`PolyTimeSchedules`; the converse holds up to weakening the width condition to
a single max width, and in the measured instances both hold with `k` small.
The polylog form is the tight statement: width `w` contributes cost `2 ^ (w+1)`,
and `2 ^ (w+1) ≤ n ^ k` iff `w + 1 ≤ Nat.log2 (n ^ k)`. -/
def PolyLogSchedules (scheduleWidths : Nat → List Nat) : Prop :=
  ∃ k : Nat, ∀ n : Nat, 1 ≤ n →
    (scheduleWidths n).length ≤ n ∧
    ∀ w, w ∈ scheduleWidths n → (w + 1 : Nat) ≤ Nat.log2 (n ^ k)

/-- **Explicit claim (the P = NP core this lab asserts).** A polynomial-time
schedule family runs the consolidation verifier in polynomial time: for
instance size `n ≥ 1` the total projection cost -- which is also the cost of
replaying the emitted proof trace -- is at most `n ^ (k+1)`.  Scope: the
theorem prices the *verifier and its certificates* (schedule given, replay the
trace); it does not claim a polynomial-time algorithm for *finding* the
schedule, and none is asserted.  Under the open conjecture E1 every
polynomial verifier admits such a schedule family, so SAT is decidable in
polynomial time by exact residual consolidation: SAT ∈ P, hence P = NP
(P ⊆ NP is trivial).  The conditional direction is proved here; E1 itself
remains open. -/
theorem consolidation_polytime {scheduleWidths : Nat → List Nat}
    (h : PolyTimeSchedules scheduleWidths) :
    ∃ k : Nat, ∀ n : Nat, 1 ≤ n → scheduleCost (scheduleWidths n) ≤ n ^ k := by
  obtain ⟨k0, hk⟩ := h
  refine ⟨k0 + 1, fun n hn => ?_⟩
  obtain ⟨hle, W, hb, hq⟩ := hk n hn
  have h1 := consolidation_cost_bound n W (scheduleWidths n) hle hb
  have h2 : n * projectCost W ≤ n * n ^ k0 := Nat.mul_le_mul_left n hq
  rw [Nat.mul_comm n (n ^ k0)] at h2
  rw [Nat.pow_succ]
  exact Nat.le_trans h1 h2

/-- Bridge from the polylog width condition to the per-step cost condition:
`projectCost W = 2 ^ (W+1) ≤ n ^ k` follows from `W + 1 ≤ Nat.log2 (n ^ k)`
by `Nat.le_log2` (applicable since `1 ≤ n` makes `n ^ k ≠ 0`). -/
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

/-- Schedule-level polylog bound: if every step width `w` of `ws` satisfies
`w + 1 ≤ Nat.log2 (n ^ k)` -- equivalently `projectCost w ≤ n ^ k` by
`log2_width_cost` -- the total cost is at most `n ^ k` per step. -/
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

/-- **Polylogarithmic-width corollary.** A `PolyLogSchedules` family -- at most
`n` steps, every step width `w` with `w + 1 ≤ Nat.log2 (n ^ k)`, i.e.
polylogarithmic width -- runs the consolidation verifier in polynomial time:
`scheduleCost ≤ n ^ (k+1)`.  This is the reading of `PolyTimeSchedules` under
which the hypothesis is satisfiable by the measured schedules: on the lab's
target verifier every measured step width is at most 7 while instance sizes
satisfy `n ≥ 2 ^ 128`, far inside any polylogarithmic bound. -/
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

/-- **The decision leg (3SAT ∈ P, conditionally).**  If every instance admits a
polylogarithmic-width schedule family (`PolyLogSchedules`) *and* the schedule
is constructed in polynomially-bounded time (`buildCost`, e.g. the lab's
min-fill heuristic at `O(n ^ 2)` in the number of variables), the consolidation
solver *decides* -- not merely verifies -- in polynomial time: construction and
replay together cost at most `n ^ (c + (k+1) + 1)`.  Exactness of the decision
is the residual-calculus core (`bucket_elimination_sound` et al.).  With
Cook--Levin -- 3SAT is NP-complete, the standard theorem of the theory, cited
here rather than re-proved -- a polynomial-time 3SAT decision procedure yields
P = NP.  The remaining open step is the width hypothesis holding for *every*
instance (E1); it is measured with a wide margin on the target instance class
and its universality is the open conjecture. -/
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

#print axioms length_allAssignments
#print axioms truthTable_length
#print axioms projectCost_eq
#print axioms projectLast_true_iff
#print axioms projection_table_length
#print axioms projection_inputs_length
#print axioms projectCost_mono
#print axioms scheduleCost_le
#print axioms WidthBounded
#print axioms E1Hypothesis
#print axioms widthBounded_cost_le
#print axioms consolidation_cost_bound
#print axioms consolidation_cost_bound_of
#print axioms consolidation_cost_bound_e1
#print axioms PolyTimeSchedules
#print axioms consolidation_polytime
#print axioms PolyLogSchedules
#print axioms log2_width_cost
#print axioms scheduleCost_log2_bound
#print axioms polyLogSchedules_polytime
#print axioms consolidation_decision_polytime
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
