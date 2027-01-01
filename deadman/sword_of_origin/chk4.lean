import Init
#check Bool.eq_iff_iff
#check Bool.eq_iff_eq_true
#check Bool.eq_true_iff_eq_true
#check eq_iff_iff
#check Bool.eq_iff_eq
example (a b : Bool) (h : (a = true) ? (b = true)) : a = b := by
  cases a <;> cases b <;> simp_all

theorem test_map_map {? ? ? : Type} (f : ? ? ?) (g : ? ? ?) (l : List ?) :
    (l.map g).map f = l.map (fun a => f (g a)) := by
  exact List.map_map f g l

structure SF where
  f : Nat
  dv : List Nat
def toStream (l : List SF) : List (Nat ? List Nat) := l.map (fun s => (s.f, s.dv))
theorem tfst (S : List SF) : (toStream S).map (fun p => p.1) = S.map (fun s => s.f) := by
  simp [toStream, List.map_map, Function.comp_def]
theorem tdv (S : List SF) : (toStream S).flatMap (fun p => p.2) = S.flatMap (fun s => s.dv) := by
  induction S with
  | nil => rfl
  | cons s r ih =>
      simp [toStream, ih]
      rfl
