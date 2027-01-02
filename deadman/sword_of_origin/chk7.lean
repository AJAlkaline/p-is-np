import Init
structure SF where
  f : (Nat → Bool) → Bool
  dv : List Nat
def toStream (l : List SF) : List (((Nat → Bool) → Bool) × List Nat) :=
  l.map (fun s => (s.f, s.dv))
theorem tdv (S : List SF) :
    (toStream S).flatMap (fun p => p.2) = S.flatMap (fun s => s.dv) := by
  induction S with
  | nil => rfl
  | cons s r ih =>
      show (toStream (s :: r)).flatMap (fun p => p.2) = (s :: r).flatMap (fun s => s.dv)
      rw [show toStream (s :: r) = (s.f, s.dv) :: toStream r from rfl]
      rw [List.flatMap_cons, List.flatMap_cons, ih]
      rfl