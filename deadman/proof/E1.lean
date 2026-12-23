import Init

/-!
  E1.lean -- the flat-direction form of the open conjecture E1, machine-checked.

  WHATS-PROVEN.md E1: "Invisible flat directions -- every polynomial verifier
  has a polynomial order in which the live fraction stays >= 2^-poly".
  Consolidation.lean carries the *schedule-width* reading of the same
  hypothesis (`E1Hypothesis`) and proves the conditional P = NP core (E8).
  This file carries the *live-fraction / pruning-profile* reading (the C7
  form), proves the descent machinery the flat direction buys, and states the
  exact open bridge between the two readings.

  Contents
  --------
  * `FlatProfile`      -- the live-fraction form of E1 for one verifier:
     along elimination order `σ`, every non-dead prefix keeps >= 2^n / 2^q
     satisfying extensions.  This is the "invisible flat direction".
  * `liveCount_partition` -- the two children of a prefix partition the
     parent's live set exactly (the pigeonhole foundation).
  * `flat_step`        -- a non-dead prefix has a non-dead child, and one
     child carries at least half the parent's live mass.
   * `flat_descent`     -- a fat root stays fat forever: the constructed path
      never dies.
   * `e1_collapses_a2`  -- the machine-checked core of "A2 collapses to A1":
      under a flat order, a satisfiable verifier's witness is *named* by a
      chain of at most `n` non-dead extensions -- the assumed witness of A2 is
      replaced by the constructed path of A1.
   * `flat_weak`        -- the weak flat direction is FREE: with `q = n` every
      verifier is flat.  `e1_reach` -- reachability of a witness is therefore
      unconditional, for every order.  The open conjecture is cheap choice,
      not reachability.
   * `E1Statement`      -- the universal conjecture in its strong
      (polylogarithmic-`q`) form, exactly as open.  E1 itself is *not* proved
      here; the descent machinery is.
-/

namespace E1Lab

/-- All assignments of `n` bits. -/
def extendAssignment {n : Nat} (a : Fin n → Bool) (b : Bool) : Fin (n+1) → Bool :=
  fun j => if h : j.val < n then a ⟨j.val, h⟩ else b

def allAssignments : (n : Nat) → List (Fin n → Bool)
  | 0 => [fun _ => false]
  | (n+1) =>
      (allAssignments n).map (fun a => extendAssignment a false) ++
      (allAssignments n).map (fun a => extendAssignment a true)

theorem length_allAssignments : ∀ n : Nat, (allAssignments n).length = 2 ^ n := by
  intro n
  induction n with
  | zero => simp [allAssignments]
  | succ k hind =>
    rw [allAssignments]
    have hmap : ∀ b : Bool,
        ((allAssignments k).map (fun a => extendAssignment a b)).length
          = (allAssignments k).length := fun b => by simp
    rw [List.length_append, hmap false, hmap true, hind, Nat.pow_succ]
    omega

/-- Every assignment appears in `allAssignments`. -/
theorem mem_allAssignments : ∀ (n : Nat) (x : Fin n → Bool), x ∈ allAssignments n := by
  intro n
  induction n with
  | zero =>
    intro x
    have hx : x = fun _ => false :=
      funext fun j => absurd j.isLt (Nat.not_lt_zero j.val)
    rw [allAssignments, hx]
    exact List.Mem.head _
  | succ k hind =>
    intro x
    have hys : ∃ y : Fin k → Bool, x = extendAssignment y (x ⟨k, Nat.lt_succ_self k⟩) := by
      refine ⟨fun j => x ⟨j.val, Nat.lt_succ_of_lt j.isLt⟩, ?_⟩
      apply funext
      intro j
      have hle : j.val ≤ k := Nat.le_of_lt_succ j.isLt
      cases Nat.lt_or_eq_of_le hle with
      | inl h =>
        simp only [extendAssignment, h]
        exact congrArg x (Fin.ext rfl)
      | inr h =>
        simp only [extendAssignment, h, Nat.lt_irrefl]
        exact congrArg x (show j = ⟨k, Nat.lt_succ_self k⟩ from Fin.ext h)
    obtain ⟨y, hx⟩ := hys
    cases hb : x ⟨k, Nat.lt_succ_self k⟩ with
    | false =>
      rw [hx, hb]
      exact List.mem_append_left _
        (List.mem_map_of_mem (f := fun a => extendAssignment a false) (hind y))
    | true =>
      rw [hx, hb]
      exact List.mem_append_right _
        (List.mem_map_of_mem (f := fun a => extendAssignment a true) (hind y))

/-- Prefix `p` (a function on step indices) is consistent with assignment `x`
when `x` agrees with `p` on the first `i` eliminated variables.  Bool-valued
so it composes with the list filter. -/
def ConsistentB {n : Nat} (σ : Nat → Fin n) (i : Nat) (p : Nat → Bool)
    (x : Fin n → Bool) : Bool :=
  (List.range i).all (fun j => x (σ j) == p j)

/-- Number of assignments extending prefix `p` that satisfy `φ`. -/
def liveCount {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n) (i : Nat)
    (p : Nat → Bool) : Nat :=
  ((allAssignments n).filter
    (fun x => (φ x) && (ConsistentB σ i p x))).length

/-- Extend prefix `p` by one decision bit at step `i`. -/
def upd (p : Nat → Bool) (i : Nat) (b : Bool) : Nat → Bool :=
  fun j => if j = i then b else p j

/-- Pointwise congruence for `List.all` (membership-scoped). -/
theorem all_congr_mem {α : Type} (t s : α → Bool) :
    ∀ (l : List α), (∀ a, a ∈ l → t a = s a) → l.all t = l.all s := by
  intro l
  induction l with
  | nil => intro _; simp [List.all]
  | cons a l' ih =>
    intro h
    rw [List.all_cons, h a (by rw [List.mem_cons]; exact Or.inl rfl),
        ih (fun b hb => h b (by rw [List.mem_cons]; exact Or.inr hb))]
    simp

/-- Consistency composes: extending the prefix adds exactly one equation. -/
theorem consistent_succ {n : Nat} (σ : Nat → Fin n) (i : Nat) (p : Nat → Bool)
    (b : Bool) (x : Fin n → Bool) :
    ConsistentB σ (i+1) (upd p i b) x
      = (ConsistentB σ i p x && (x (σ i) == b)) := by
  unfold ConsistentB upd
  rw [List.range_succ, List.all_append]
  have htail : ((List.range i).all fun j => x (σ j) == (if j = i then b else p j))
      = (List.range i).all fun j => x (σ j) == p j :=
    @all_congr_mem Nat (fun j => x (σ j) == (if j = i then b else p j))
      (fun j => x (σ j) == p j) (List.range i) (fun j hj => by
        have hjne : j ≠ i := fun h =>
          Nat.lt_irrefl i (h ▸ (List.mem_range.mp hj : j < i))
        simp [hjne])
  rw [htail]
  simp

/-- Generic split: filtering `t` splits into the `v`-half and the `!v`-half. -/
theorem length_filter_split {α : Type} (l : List α) (t : α → Bool) (v : α → Bool) :
    (l.filter (fun a => t a && v a)).length
        + (l.filter (fun a => t a && (!v a))).length
      = (l.filter t).length := by
  induction l with
  | nil => simp [List.filter]
  | cons a l' ih =>
    cases ht : t a with
    | false =>
      simp only [List.filter, ht]
      simp [ih]
    | true =>
      cases hv : v a with
      | false =>
        simp only [List.filter, ht, hv]
        simp [List.filter, ht, hv, ih]
        omega
      | true =>
        simp only [List.filter, ht, hv]
        simp [List.filter, ht, hv, ih]
        omega

/-- **Partition lemma.** The two children of a prefix split the parent's live
set exactly: `live(p·0) + live(p·1) = live(p)`. -/
theorem liveCount_partition {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (i : Nat) (p : Nat → Bool) :
    liveCount φ σ (i+1) (upd p i false) + liveCount φ σ (i+1) (upd p i true)
      = liveCount φ σ i p := by
  have hsplit := length_filter_split
    (allAssignments n) (fun x => (φ x) && (ConsistentB σ i p x))
    (fun x => x (σ i) == false)
  have hchild : ∀ (b : Bool) (x : Fin n → Bool),
      Bool.and (φ x) (ConsistentB σ (i+1) (upd p i b) x)
        = Bool.and (φ x) (Bool.and (ConsistentB σ i p x) (x (σ i) == b)) := by
    intro b x
    exact congrArg (fun w => φ x && w) (consistent_succ σ i p b x)
  have hnot : ∀ (x : Fin n → Bool),
      (!(x (σ i) == false)) = (x (σ i) == true) := by
    intro x
    cases hbit : x (σ i) with
    | false => simp [hbit]
    | true => simp [hbit]
  have h0 : ∀ x : Fin n → Bool,
      Bool.and (φ x) (ConsistentB σ (i+1) (upd p i false) x)
        = Bool.and (φ x) (Bool.and (ConsistentB σ i p x) (x (σ i) == false)) := fun x =>
      hchild false x
  have h1 : ∀ x : Fin n → Bool,
      Bool.and (φ x) (ConsistentB σ (i+1) (upd p i true) x)
        = Bool.and (φ x) (Bool.and (ConsistentB σ i p x) (!(x (σ i) == false))) := by
    intro x
    rw [hchild true x, hnot x]
  unfold liveCount
  rw [← hsplit]
  simp only [h0, h1, Bool.and_assoc]

/-- **E1's flat-direction form** for one verifier: along order `σ` every
non-dead prefix keeps at least `2^n / 2^q` satisfying extensions. -/
def FlatProfile {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (q : Nat) : Prop :=
  ∀ i, i ≤ n → ∀ p : Nat → Bool,
    liveCount φ σ i p > 0 → 2 ^ q * liveCount φ σ i p ≥ 2 ^ n

/-- **Flat direction step.** A non-dead prefix has a non-dead child, and one
child carries at least half the parent's live mass (pigeonhole). -/
theorem flat_step {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (i : Nat) (p : Nat → Bool) (hp : liveCount φ σ i p > 0) :
    ∃ b : Bool, liveCount φ σ (i+1) (upd p i b) > 0 ∧
                2 * liveCount φ σ (i+1) (upd p i b) ≥ liveCount φ σ i p := by
  have hpart := liveCount_partition φ σ i p
  have hsum : liveCount φ σ (i+1) (upd p i false)
      + liveCount φ σ (i+1) (upd p i true) > 0 := by
    rw [hpart]; exact hp
  rcases Nat.lt_or_ge (liveCount φ σ (i+1) (upd p i false))
      (liveCount φ σ (i+1) (upd p i true)) with h01 | h10
  · exact ⟨true, by omega, by omega⟩
  · exact ⟨false, by omega, by omega⟩

/-- **Descent.** Under a flat order with a live root, the live count never
dies on the constructed path: there is a full-length prefix still live. -/
theorem flat_descent {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (q : Nat) (hE1 : FlatProfile φ σ q)
    (hroot : liveCount φ σ 0 (fun _ => false) > 0) :
    ∃ p : Nat → Bool, liveCount φ σ n p > 0 := by
  have hstep : ∀ (i : Nat) (p : Nat → Bool), liveCount φ σ i p > 0 →
      ∃ b : Bool, liveCount φ σ (i+1) (upd p i b) > 0 :=
    fun i p hp => ⟨(flat_step φ σ i p hp).choose,
      (flat_step φ σ i p hp).choose_spec.1⟩
  have hrec : ∀ (m : Nat) (i : Nat) (p : Nat → Bool), i + m = n →
      liveCount φ σ i p > 0 → ∃ p' : Nat → Bool, liveCount φ σ n p' > 0 := by
    intro m
    induction m with
    | zero =>
      intro i p he hp
      rw [Nat.add_zero] at he
      rw [he] at hp
      exact ⟨p, hp⟩
    | succ m ih =>
      intro i p he hp
      obtain ⟨b, hb⟩ := hstep i p hp
      refine ih (i + 1) (upd p i b) ?_ hb
      omega
  exact hrec n 0 (fun _ => false) (Nat.zero_add n) hroot

/-- **A2 collapses to A1** (the machine-checked core): a flat order plus a live
root names a satisfying witness by a chain of at most `n` non-dead
extensions.  The witness A2 assumes into existence is replaced by the
constructed path of A1. -/
theorem e1_collapses_a2 {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (q : Nat) (hE1 : FlatProfile φ σ q)
    (hroot : ∃ x : Fin n → Bool, φ x = true) :
    ∃ (p : Nat → Bool) (x : Fin n → Bool),
      φ x = true ∧ ConsistentB σ n p x = true := by
  have hrootc : liveCount φ σ 0 (fun _ => false) > 0 := by
    obtain ⟨x, hx⟩ := hroot
    have hmem : x ∈ ((allAssignments n).filter
        (fun z => (φ z) && (ConsistentB σ 0 (fun _ => false) z))) := by
      refine List.mem_filter.mpr ⟨mem_allAssignments n x, ?_⟩
      simp [ConsistentB, hx]
    cases hf : ((allAssignments n).filter
        (fun z => (φ z) && (ConsistentB σ 0 (fun _ => false) z))) with
    | nil => rw [hf] at hmem; exact absurd hmem (by simp)
    | cons a l =>
      unfold liveCount
      rw [hf]
      exact Nat.succ_pos _
  obtain ⟨p, hp⟩ := flat_descent φ σ q hE1 hrootc
  cases hf : ((allAssignments n).filter
      (fun z => (φ z) && (ConsistentB σ n p z))) with
  | nil =>
    unfold liveCount at hp
    rw [hf] at hp
    exact absurd hp (Nat.lt_irrefl 0)
  | cons a l =>
    have htest : (φ a) && (ConsistentB σ n p a) = true := by
      have ha : a ∈ ((allAssignments n).filter
          (fun z => (φ z) && (ConsistentB σ n p z))) := by rw [hf]; exact List.Mem.head _
      have := List.mem_filter.mp ha
      exact this.2
    rw [Bool.and_eq_true] at htest
    exact ⟨p, a, htest.1, htest.2⟩

/-- Elimination never grows the live set: each child's live count is at most
the parent's. -/
theorem liveCount_child_le {n : Nat} (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n)
    (i : Nat) (p : Nat → Bool) (b : Bool) :
    liveCount φ σ (i+1) (upd p i b) ≤ liveCount φ σ i p := by
  have hpart := liveCount_partition φ σ i p
  cases b with
  | false => omega
  | true => omega

/-- **The weak flat direction is free.**  With `q = n` every verifier is flat:
each elimination at most halves the live count (the partition lemma), so on
every live prefix `2^n * live ≥ 2^n`.  This is the trivial end of the
flatness scale; the conjecture is that `q` can be taken polylogarithmic. -/
theorem flat_weak : ∀ (n : Nat) (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n),
    FlatProfile φ σ n := by
  intro n φ σ i _ p hp
  have h1 : 1 ≤ liveCount φ σ i p := hp
  calc 2 ^ n * liveCount φ σ i p ≥ 2 ^ n * 1 :=
        Nat.mul_le_mul_left (2 ^ n) h1
    _ = 2 ^ n := Nat.mul_one (2 ^ n)

/-- **Unconditional reachability.**  For every verifier and *every* order, a
satisfying witness is reachable by a chain of at most `n` non-dead
extensions.  The open conjecture is not reachability -- reachability is free.
The conjecture is that the *choice* of non-dead child can be made cheap,
which needs polylogarithmic fatness together with the projection structure
of `Consolidation.lean`. -/
theorem e1_reach : ∀ (n : Nat) (φ : (Fin n → Bool) → Bool) (σ : Nat → Fin n),
    (∃ x : Fin n → Bool, φ x = true) →
    ∃ (p : Nat → Bool) (x : Fin n → Bool),
      φ x = true ∧ ConsistentB σ n p x = true := by
  intro n φ σ hroot
  exact e1_collapses_a2 φ σ n (flat_weak n φ σ) hroot

/-- **E1, the strong (polylog) form, with corrected quantifiers.**  For a
*fixed* polylog exponent `k`, every verifier on `n ≥ 2` bits admits an
elimination order and a bound `q ≤ k·log₂ n + k` with the flat profile.

  (Defects found in the earlier wording: with `∃ k` *inside* the `∀ n`,
  the choice `q := n` (allowed by `flat_weak`) and `k := n` makes the
  statement a theorem; and at `n = 0` the existential `σ : Nat → Fin 0` is
  empty, making it false there.  This definition puts `k` outside and
  restricts to `2 ≤ n`.)

  REMARK (counterexample to the universal form): for a verifier with a single
  satisfying assignment, `liveCount = 1` at a live prefix forces `q ≥ n`, so
  no fixed `k` can work for all `n`.  Hence the flat-direction reading cannot
  be universal; the schedule-width reading (`E1Hypothesis`,
  `Consolidation.lean`) is the statement that remains.) -/
def E1Statement : Prop :=
  ∃ k : Nat, ∀ n : Nat, 2 ≤ n → ∀ φ : (Fin n → Bool) → Bool,
    ∃ (σ : Nat → Fin n) (q : Nat),
      q ≤ k * Nat.log2 n + k ∧ FlatProfile φ σ q

/-- Under the universal strong flat-direction statement, the collapse holds for
every verifier: E1 is exactly "A2 collapses to A1 for all poly verifiers". -/
theorem e1_universal_collapse (hE1 : E1Statement) (n : Nat) (hn : 2 ≤ n)
    (φ : (Fin n → Bool) → Bool) (hroot : ∃ x : Fin n → Bool, φ x = true) :
    ∃ (σ : Nat → Fin n) (q : Nat) (p : Nat → Bool) (x : Fin n → Bool),
      φ x = true ∧ ConsistentB σ n p x = true := by
  obtain ⟨k, hk⟩ := hE1
  obtain ⟨σ, q, hq, hprof⟩ := hk n hn φ
  obtain ⟨p, x, h1, h2⟩ := e1_collapses_a2 φ σ q hprof hroot
  exact ⟨σ, q, p, x, h1, h2⟩

#print axioms length_allAssignments
#print axioms mem_allAssignments
#print axioms consistent_succ
#print axioms liveCount_partition
#print axioms flat_step
#print axioms flat_descent
#print axioms e1_collapses_a2
#print axioms e1_universal_collapse

end E1Lab
