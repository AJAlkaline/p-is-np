def solve_no_branch(pos, neg, all_c, n, newton_steps=16, leaf_vars=16):
  """Algebraic + Newton probe without DPLL branching.
  Returns a satisfying assignment, False if proven UNSAT by linear/counting
  structure, or None if propagation + Newton stalls before completion."""
  eqs = recover_xors(pos, neg, all_c.bit_count())
  if counting_contradiction(pos, neg, all_c, n):
    return False

  all_v = (1 << n) - 1
  out = propagate(pos, neg, all_c, n, eqs, 0, 0, root=True)
  if out is None:
    return False

  known, vals, unsat = out
  if unsat == 0:
    return vals & known

  free = all_v & ~known
  if free.bit_count() <= leaf_vars:
    r = leaf(pos, neg, unsat, free, n)
    if r is not None:
      return (vals & known) | r

  if newton_steps:
    w = newton(pos, neg, all_c, n, known, vals, steps=newton_steps)
    if w is not None and sat_mask(pos, neg, w, n) == all_c:
      return w

  return None  # stalled before solving