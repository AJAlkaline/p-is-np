import Init

#check Bool.eq_iff_iff

example (a b : Bool) (h : (a = true) ? (b = true)) : a = b := by
  rw [Bool.eq_iff_iff]
  exact h

structure SF where
  f : (Nat ? Bool) ? Bool
  dv : List Nat

def toStream (l : List SF) : List (((Nat ? Bool) ? Bool) ? List Nat) :=
  l.map (fun s => (s.f, s.dv))

theorem tfst (S : List SF) :
    (toStream S).map (fun p => p.1) = S.map (fun s => s.f) := by
  simp [toStream, List.map_map, Function.comp_def]

theorem tdv (S : List SF) :
    (toStream S).flatMap (fun p => p.2) = S.flatMap (fun s => s.dv) := by
  induction S with
  | nil => rfl
  | cons s r ih =>
      simp [toStream, ih]
