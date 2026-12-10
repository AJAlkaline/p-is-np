#!/usr/bin/env python3
"""unified_sat.py — exact GF(2) propagation + bit-packed exhaustive windows.

A sound, deliberately hybrid SAT solver.  It is not a claim of polynomial-time
SAT: the algebraic layer is only a propagator, and every answer it gives about
SAT/UNSAT is either checked against the original CNF or follows from an exact
fallback.  The normalized original CNF is always retained.

Pipeline
--------
1. BCP + recovered RD/XORs (jacsat.propagate), interleaved with
2. a structural algebraic lift of the residual CNF
     - exact parity cosets become one XOR row (instead of 2^(k-1) clauses);
     - exact Tseitin AND gates become their quadratic row (+ optional XL
       multiples); and
     - ungrouped clauses are linearized in their ANF monomials and RREF'd.
   Read back only sound consequences: units, product=0 nogoods, pure linear
   rows.  A satisfying point of this relaxation is never used as a witness.
   The loop stops structurally once the reduced basis contains no nonlinear
   monomial at all ("linear closure"): Gaussian elimination is then exact and
   another round could only re-introduce the same clause monomials.
3. dual-rail local truth tables over overlapping variable clusters (window
   <= max_cluster_bits), forcing globally-constant variables and learning
   binary clauses from forbidden pairs;
4. after the residual is renumbered 0..F-1, a binary-reflected-Gray prefix
   walk over the independent variables with a 2^max_window_bits suffix
   truth table per step, ending in an exact suffix check.

Search is exact when max_chunks is None; a finite chunk budget is a *sample*
of the prefix space and raises SearchBudgetExceeded (UNKNOWN) rather than
reporting a wrong UNSAT.  max_clusters / max_pair_clauses / max_algebra_rounds
bound the propagation passes, all of which are sound to truncate.

Soundness invariant: any returned int satisfies every original clause; None
is returned only after an exact (relaxation-free) contradiction.  The optional
debug assertions in _prefix_search/solve_unified verify this end to end.

API follows jacsat: solve_unified(pos, neg, all_c, n) returns an assignment int
or None for UNSAT.  A DIMACS path may be supplied on the command line.

Knobs most likely to matter
---------------------------
max_window_bits    exact suffix width (truth table is 2**w bits), <= 22
max_cluster_bits   local clustering width, <= max_window_bits (default 14)
max_algebra_rounds cap on propagation/lift fixpoint rounds (default 32)
max_lift_cols/rows cap on ANF monomial columns / RREF rows per round
max_chunks         sample budget for the outer prefix (None = exhaustive)
rewrite_xor        XOR-coset rows replace their clauses (default True)
rewrite_gates      gate rows replace their clauses (default False; exact
                   strength but only reshuffles rows on gate-heavy inputs)
"""
import sys
import time
from functools import lru_cache

import anf_lift
import gate_lift
import jacsat


class SearchBudgetExceeded(RuntimeError):
  """The exact prefix budget was exhausted: the correct status is UNKNOWN."""


def _normalise(clauses):
  """Drop duplicate literals/clauses and tautologies; preserve empty clauses."""
  out, seen = [], set()
  for clause in clauses:
    literals = {}
    tautology = False
    for v, sign in clause:
      if v in literals and literals[v] != sign:
        tautology = True
        break
      literals[v] = bool(sign)
    if tautology:
      continue
    key = tuple(sorted(literals.items()))
    if key not in seen:
      seen.add(key)
      out.append(key)
  return out


def _satisfies(clauses, assignment):
  return all(any(bool((assignment >> v) & 1) == sign for v, sign in clause)
             for clause in clauses)


@lru_cache(maxsize=24)
def _var_masks(w):
  """Truth tables in O(w) big-int operations, cached across windows."""
  width = 1 << w
  masks = []
  for i in range(w):
    block = 1 << i
    mask = ((1 << block) - 1) << block
    size = 2 * block
    while size < width:
      mask |= mask << size
      size *= 2
    masks.append(mask)
  return tuple(masks)



def _window(clauses, equations, n, window_vars, known, vals, project=False):
  """Return (valid_assignment_bits, variable_truth_masks) for one local window.

  project=False is exact: every free variable in every constraint must be in the
  window, otherwise a coverage error is raised. project=True evaluates only
  constraints wholly contained in known+window; an empty local result therefore
  proves global UNSAT, while omitted cross-window constraints cannot cause a
  false contradiction.
  """
  w = len(window_vars)
  width = 1 << w
  all_ones = (1 << width) - 1
  masks = _var_masks(w)
  index = {v: i for i, v in enumerate(window_vars)}
  valid = all_ones

  for clause in clauses:
    c_mask = 0
    satisfied = outside = False
    for v, sign in clause:
      bit = 1 << v
      if known & bit:
        if bool(vals & bit) == sign:
          satisfied = True
          break
      elif v in index:
        mask = masks[index[v]]
        c_mask |= mask if sign else all_ones ^ mask
      else:
        outside = True
        break
    if satisfied:
      continue
    if outside:
      if project:
        continue
      raise ValueError("exact window does not cover every free clause variable")
    valid &= c_mask
    if not valid:
      return 0, masks

  for support, rhs in equations:
    parity = rhs
    x_mask = 0
    outside = False
    t = support
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      if known & lb:
        parity ^= (vals >> v) & 1
      elif v in index:
        x_mask ^= masks[index[v]]
      else:
        outside = True
        break
      t &= t - 1
    if outside:
      if project:
        continue
      raise ValueError("exact window does not cover every free XOR variable")
    # Remaining-window parity must equal rhs XOR the known parity.
    valid &= x_mask if parity else all_ones ^ x_mask
    if not valid:
      return 0, masks
  return valid, masks


def _witness(valid, window_vars, vals):
  lowest = (valid & -valid).bit_length() - 1
  assignment = vals
  for i, v in enumerate(window_vars):
    bit = 1 << v
    if (lowest >> i) & 1:
      assignment |= bit
    else:
      assignment &= ~bit
  return assignment


def evaluate_window(clauses, equations, n, window_vars, known=0, vals=0):
  """Exact public window evaluator; returns (SAT/UNSAT, assignment-or-None)."""
  clauses = _normalise(clauses)
  valid, _masks = _window(clauses, equations, n, window_vars, known, vals)
  if not valid:
    return "UNSAT", None
  return "SAT", _witness(valid, window_vars, vals)


def _residual_rows(clauses, known, vals):
  result = []
  for clause in clauses:
    residual = []
    satisfied = False
    for v, sign in clause:
      bit = 1 << v
      if known & bit:
        if bool(vals & bit) == sign:
          satisfied = True
          break
      else:
        residual.append((v, sign))
    if not satisfied:
      if not residual:
        return None
      result.append(residual)
  return result


def _bits_tuple(mask):
  """Sorted tuple of the set-bit indices of an integer mask."""
  out = []
  while mask:
    lb = mask & -mask
    out.append(lb.bit_length() - 1)
    mask ^= lb
  return tuple(out)


def _mono_bits(mono):
  """Variable mask of a sparse (tuple) or dense (int) monomial."""
  if isinstance(mono, int):
    return mono
  bits = 0
  for v in mono:
    bits |= 1 << v
  return bits


def _mono_linear(mono):
  return anf_lift._mono_linear(mono)


def _mono_singleton(mono):
  return anf_lift._mono_singleton(mono)


def _read_lift(rows, col_mono, ncols):
  """Read sound consequences from an RREF linearization in a single pass.

  col_mono entries may be either variable bitmasks (anf_lift.build_system) or
  sorted tuples of variables (anf_lift.build_sparse_system); both denote one
  monomial over Boolean variables, so the same reading rules apply.
  """
  rhs_bit = 1 << ncols
  lhs_mask = rhs_bit - 1
  linear_cols_mask = 0
  nonlinear_cols_mask = 0
  for c, mono in enumerate(col_mono):
    if _mono_linear(mono):
      linear_cols_mask |= 1 << c
    else:
      nonlinear_cols_mask |= 1 << c

  units, nogoods, pure = {}, [], []
  nonlinear_rows = 0
  for row in rows:
    lhs = row & lhs_mask
    rhs = int(bool(row & rhs_bit))
    if lhs & nonlinear_cols_mask:
      nonlinear_rows += 1
    if not lhs:
      if rhs:
        return None
      continue

    # 1. Single-column monomial deduction (y_S = rhs)
    if not (lhs & (lhs - 1)):
      mono = col_mono[lhs.bit_length() - 1]
      if rhs:
        # A product is 1 iff every factor is 1.
        if isinstance(mono, int):
          t = mono
          while t:
            lb = t & -t
            v = lb.bit_length() - 1
            if v in units and units[v] != 1:
              return None
            units[v] = 1
            t ^= lb
        else:
          for v in mono:
            if v in units and units[v] != 1:
              return None
            units[v] = 1
      else:
        if _mono_linear(mono):
          # Linear variable x_v = 0
          v = _mono_singleton(mono).bit_length() - 1
          if v in units and units[v] != 0:
            return None
          units[v] = 0
        else:
          variables = []
          if isinstance(mono, int):
            t = mono
            while t:
              lb = t & -t
              variables.append((lb.bit_length() - 1, False))
              t &= t - 1
          else:
            variables = [(v, False) for v in mono]
          nogoods.append(tuple(variables))

    # 2. Pure-linear row: a bitmask over linear monomial columns.
    if (lhs & ~linear_cols_mask) == 0:
      support = 0
      t = lhs
      while t:
        lb = t & -t
        support |= _mono_bits(col_mono[lb.bit_length() - 1])
        t &= t - 1
      pure.append((support, rhs))

  # nonlinear_rows == 0 means every surviving equation is linear in the
  # original variables: Gaussian elimination has already extracted everything
  # this lift can say, so re-introducing monomial variables next round cannot
  # help.  (Rows remain even when their lhs is a single *nonlinear* monomial:
  # they define a product, which is exactly the structure we still need.)
  return units, nogoods, pure, nonlinear_rows == 0


def _clusters(clauses, equations, free, window, cap):
  """Merge overlapping small constraint scopes without exceeding window size.

  Supports are frozensets of variable ids, not n-bit masks: a cluster window is
  tiny (<= 22 vars), so sparse sets keep the cost proportional to the number of
  literals instead of the largest variable index.
  """
  free = frozenset(free)
  scopes = set()
  # Sampling every k-th constraint bounds memory for million-clause CNFs while
  # still covering the whole variable range (a prefix of clauses would not).
  # Clustering is only a propagator, so dropping candidates is always sound.
  MAX_SCOPES = 200_000
  step = 1 + max(0, len(clauses) - 1) // MAX_SCOPES
  for ci, clause in enumerate(clauses):
    if ci % step:
      continue
    support = frozenset(v for v, _sign in clause if v in free)
    if support and len(support) <= window:
      scopes.add(support)
  eq_step = 1 + max(0, len(equations) - 1) // MAX_SCOPES
  for ei, (support, _rhs) in enumerate(equations):
    if ei % eq_step:
      continue
    if isinstance(support, int):
      if support.bit_count() > window:
        continue                    # an XOR row can't fit a local window
      support = _bits_tuple(support)
    support = frozenset(v for v in support if v in free)
    if support and len(support) <= window:
      scopes.add(support)
  # Inverted index var -> cluster ids.  Scanning all clusters for every scope
  # is O(scopes * cap); with tens of thousands of syntactically distinct gate
  # scopes that single loop dominated the whole solve.  Touching only the
  # clusters that contain a variable of this scope gives the same greedy merge
  # (and records the exact overlap while doing it), at a size-proportional cost.
  clusters = []
  var_to_cl = {}
  for scope in sorted(scopes, key=lambda s: (-len(s), tuple(sorted(s)))):
    hits = {}
    for v in scope:
      for ci in var_to_cl.get(v, ()):
        hits[ci] = hits.get(ci, 0) + 1
    best = -1
    best_overlap = 0
    for ci, overlap in hits.items():
      if overlap > best_overlap and len(scope | clusters[ci]) <= window:
        best, best_overlap = ci, overlap
    if best < 0:
      if len(clusters) >= cap:
        continue
      best = len(clusters)
      clusters.append(set())
    merged = clusters[best]
    new_vars = scope - merged
    merged |= scope
    for v in new_vars:
      var_to_cl.setdefault(v, set()).add(best)
  return [frozenset(c) for c in clusters]


def _delta_masks(independent, prefix_pivots, coupled, n, stats=None):
  """Gray-code transition masks, built by transposing the RREF dependency map.

  For independent variable v, delta[v] is the set of prefix variables that
  must toggle when v does: v itself plus every pure-pivot whose equation
  depends on v.  A naive construction tests every (pivot, independent) pair
  with an n-bit AND; that is O(P*I*n/word).  Here each pivot row is decoded
  once from its bytes (O(nnz) total, using an id->index map), and the per-
  variable masks are emitted straight into bytearrays.  The coupled-XOR
  toggle mask is transposed the same way, so it costs O(nnz) big-int XORs
  over C rows rather than O(I*C) n-bit parity scans.

  Returns (delta_chunks, delta_coupled, nnz).
  """
  from array import array

  I, P, C = len(independent), len(prefix_pivots), len(coupled)
  ind_pos = {v: j for j, v in enumerate(independent)}
  pivot_vars = [row[0] for row in prefix_pivots]
  pivot_pos = {v: k for k, v in enumerate(pivot_vars)}
  deps = [array("I") for _ in range(I)]
  nnz = 0

  for k, (_pivot, dependencies, _rhs) in enumerate(prefix_pivots):
    if not dependencies:
      continue
    nb = (dependencies.bit_length() + 7) // 8
    db = dependencies.to_bytes(nb, "little")
    for bi, byte in enumerate(db):
      if not byte:
        continue
      base = bi << 3
      while byte:
        lb = byte & -byte
        j = ind_pos.get(base + lb.bit_length() - 1)
        if j is not None:
          deps[j].append(k)
          nnz += 1
        byte ^= lb

  ind_coupled = [0] * I
  piv_coupled = [0] * P
  if C:
    for i, (_suffix_part, prefix_part, _rhs) in enumerate(coupled):
      bit = 1 << i
      t = prefix_part
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        j = ind_pos.get(v)
        if j is not None:
          ind_coupled[j] ^= bit
        else:
          k = pivot_pos.get(v)
          if k is not None:
            piv_coupled[k] ^= bit
        t ^= lb

  nbytes = (n + 7) // 8
  deltas, delta_coupled = [], []
  for j, v in enumerate(independent):
    buf = bytearray(nbytes)
    buf[v >> 3] |= 1 << (v & 7)
    toggles = ind_coupled[j]
    for k in deps[j]:
      p = pivot_vars[k]
      buf[p >> 3] |= 1 << (p & 7)
      if C:
        toggles ^= piv_coupled[k]
    deltas.append(int.from_bytes(buf, "little"))
    delta_coupled.append(toggles)
  if stats is not None:
    stats["delta_nnz"] = stats.get("delta_nnz", 0) + nnz
  return deltas, delta_coupled


def _prefix_search(clauses, equations, n, prefix, suffix, known, vals,
                   max_chunks, stats, original, sls_steps=0, sls_seed=12345):
  """Exact search of prefix x suffix, in Gray-code chunks.

  For each assignment of the *prefix* variables the remaining problem is
  restricted to ``suffix`` (<= max_window_bits).  One 2**|suffix|-bit truth
  table per suffix literal evaluates all suffix clauses at once; a chunk is
  SAT iff a suffix assignment satisfies every suffix-only, mixed and coupled
  constraint simultaneously.

  The prefix space is pre-solved with one permuted GF(2) RREF.  That identifies:
    * pure-prefix XOR pivots, eliminated once when the chunk is built;
    * coupled XOR rows, whose rhs is a parity update per Gray step; and
    * an independent basis over which the outer enumeration runs.

  Clause evaluation is incremental: prefix-only clause satisfaction counts are
  kept in bit-sliced counter planes and updated only for literals whose
  variable toggles; mixed clauses are tested only when no prefix literal
  satisfies them.  Every returned witness is checked against ``original``.

  Truncating via max_chunks samples the independent prefix space in Gray order
  and raises SearchBudgetExceeded; it never turns a SAT instance into UNSAT.
  """
  ordered = list(suffix) + list(prefix)
  local = [-1] * n
  for i, v in enumerate(ordered):
    local[v] = i
  width = len(ordered)
  suffix_count = len(suffix)
  permuted = []
  for support, rhs in equations:
    lhs = 0
    effective_rhs = rhs
    t = support
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      if known & lb:
        effective_rhs ^= (vals >> v) & 1
      else:
        assert local[v] >= 0, "prefix/suffix partition lost a free XOR variable"
        lhs |= 1 << local[v]
      t &= t - 1
    if not lhs:
      if effective_rhs:
        return None
    else:
      permuted.append(lhs | (effective_rhs << width))
  jacsat.rref(permuted, width)

  prefix_pivots = []
  pivot_vars = set()
  coupled = []
  variable_mask = (1 << width) - 1
  for row in permuted:
    lhs = row & variable_mask
    rhs = (row >> width) & 1
    if not lhs:
      if rhs:
        return None
      continue
    orig_suffix = orig_prefix = 0
    t = lhs
    while t:
      lb = t & -t
      index = lb.bit_length() - 1
      v = ordered[index]
      if index < suffix_count:
        orig_suffix |= 1 << v
      else:
        orig_prefix |= 1 << v
      t &= t - 1
    if orig_suffix:
      coupled.append((orig_suffix, orig_prefix, rhs))
    else:
      pivot_bit = orig_prefix & -orig_prefix
      pivot = pivot_bit.bit_length() - 1
      prefix_pivots.append((pivot, orig_prefix ^ pivot_bit, rhs))
      pivot_vars.add(pivot)

  independent = [v for v in prefix if v not in pivot_vars]
  stats["prefix_pivots"] = len(prefix_pivots)
  stats["prefix_candidates"] = 1 << len(independent)
  prefix_mask = sum(1 << v for v in prefix)

  local = [-1] * n
  for i, v in enumerate(suffix):
    local[v] = i
  masks = _var_masks(len(suffix))
  all_ones = (1 << (1 << len(suffix))) - 1
  base_valid = all_ones
  mixed_raw = []
  hard = []                       # prefix literal-part of every hard clause
  positive_col, negative_col = [0] * n, [0] * n
  prefix_count = max_prefix_width = 0

  for clause in clauses:
    satisfied = has_prefix = has_suffix = False
    positive = negative = suffix_clause = 0
    pref_lits = []
    for v, sign in clause:
      bit = 1 << v
      if known & bit:
        if bool(vals & bit) == sign:
          satisfied = True
          break
        continue                # known-false literal
      elif local[v] >= 0:
        has_suffix = True
        mask = masks[local[v]]
        suffix_clause |= mask if sign else all_ones ^ mask
      else:
        assert prefix_mask & bit, "prefix/suffix partition lost a clause variable"
        has_prefix = True
        pref_lits.append((v, bool(sign)))
        if sign:
          positive |= bit
        else:
          negative |= bit
    if satisfied:
      continue
    if pref_lits and not has_suffix:
      # Only clauses with no suffix escape route are hard during the walk.
      # Mixed clauses stay soft: their prefix part is a perturb/focus target,
      # and the suffix truth table decides them exactly.
      hard.append(tuple(pref_lits))
    if not has_suffix:
      if not (positive | negative):
        return None
      clause_bit = 1 << prefix_count
      for support, columns in ((positive, positive_col), (negative, negative_col)):
        t = support
        while t:
          lb = t & -t
          columns[lb.bit_length() - 1] |= clause_bit
          t &= t - 1
      prefix_count += 1
      max_prefix_width = max(max_prefix_width, (positive | negative).bit_count())
    elif not has_prefix:
      base_valid &= suffix_clause
      if not base_valid:
        return None
    else:
      mixed_raw.append((positive, negative, suffix_clause))

  # Sort mixed clauses by fewest prefix literals first (highest activation rate)
  # and unpack into flat parallel lists for the hot Gray-code loop.
  mixed_raw.sort(key=lambda item: (item[0] | item[1]).bit_count())
  mixed_pos = [item[0] for item in mixed_raw]
  mixed_neg = [item[1] for item in mixed_raw]
  mixed_suf = [item[2] for item in mixed_raw]
  num_mixed = len(mixed_raw)

  stats["prefix_clauses"] = prefix_count
  stats["mixed_clauses"] = num_mixed

  coupled_masks = []
  coupled_inv_masks = []
  for suffix_part, _prefix_part, _rhs in coupled:
    mask = 0
    t = suffix_part
    while t:
      lb = t & -t
      mask ^= masks[local[lb.bit_length() - 1]]
      t &= t - 1
    coupled_masks.append(mask)
    coupled_inv_masks.append(all_ones ^ mask)
  num_coupled = len(coupled_masks)
  if not base_valid:
    return None

  def eval_suffix(chunk):
    """Suffix assignments consistent with this prefix chunk (0 = none)."""
    valid = base_valid
    for i in range(num_coupled):
      bit = coupled[i][2] ^ ((chunk & coupled[i][1]).bit_count() & 1)
      valid &= coupled_masks[i] if bit else coupled_inv_masks[i]
      if not valid:
        return 0
    not_chunk = ~chunk
    for i in range(num_mixed):
      if (chunk & mixed_pos[i]) or (not_chunk & mixed_neg[i]):
        continue
      valid &= mixed_suf[i]
      if not valid:
        return 0
    return valid

  chunk_vals = vals
  for pivot, dependencies, rhs in prefix_pivots:
    if rhs ^ ((chunk_vals & dependencies).bit_count() & 1):
      chunk_vals |= 1 << pivot
  coupled_rhs = 0
  for i, (_suffix_part, prefix_part, rhs) in enumerate(coupled):
    if rhs ^ ((chunk_vals & prefix_part).bit_count() & 1):
      coupled_rhs |= 1 << i

  delta_chunks, delta_coupled = _delta_masks(
      independent, prefix_pivots, coupled, n, stats)

  # ---- stochastic prefix search (replaces blind Gray sampling on huge spaces)
  # Gray order starts at the all-zero independent vector and changes a low-order
  # coordinate each step.  If the surviving prefix CNF has thousands of clauses
  # and thousands of independent variables, the first budget chunks live in one
  # tiny corner and *every* one is falsified by the same small set of clauses:
  # exact sampling, but almost no chance of reaching a model.  Here the same
  # chunk space is walked by WalkSAT (flip one independent coordinate = toggle
  # its delta), and any hard-satisfying chunk is tested against the 2^|suffix|
  # truth table.  Found witnesses are exact; budget exhaustion is still UNKNOWN.
  n_indep = len(independent)
  use_sls = (sls_steps > 0 and max_chunks is not None and max_chunks > 0
             and n_indep >= 24
             and max_chunks < (1 << min(n_indep, 30)) // 4 and hard)
  if use_sls:
    import random
    rng = random.Random(sls_seed)
    H = len(hard)
    inc = {}
    for ci, lits in enumerate(hard):
      for v, sign in lits:
        inc.setdefault(v, []).append((ci, sign))
    owners = {}
    dvar_lists = []
    t_all = 0
    for j, dm in enumerate(delta_chunks):
      t = dm & prefix_mask
      vs = []
      while t:
        lb = t & -t
        vs.append(lb.bit_length() - 1)
        t ^= lb
      dvar_lists.append(vs)
      for v in vs:
        owners.setdefault(v, []).append(j)
      t_all += len(vs)

    def random_bit(mask):
      # Uniform random set bit without materialising huge masks.
      k = mask.bit_count()
      if k <= 128:                    # sparse: rank selection is cheap
        r = rng.randrange(k)
        t = mask
        while r:
          t &= t - 1
          r -= 1
        return (t & -t).bit_length() - 1
      nb = (mask.bit_length() + 7) // 8
      for _ in range(64):             # dense: sample a occupied byte
        i = rng.randrange(nb)
        byte = (mask >> (8 * i)) & 0xFF
        if byte:
          return 8 * i + (byte & -byte).bit_length() - 1
      return (mask & -mask).bit_length() - 1

    def random_chunk():
      c = vals & ~prefix_mask
      for v in independent:
        if rng.getrandbits(1):
          c |= 1 << v
      for pivot, deps, rhs in prefix_pivots:
        if rhs ^ ((c & deps).bit_count() & 1):
          c |= 1 << pivot
      return c

    def counts_of(c):
      out = [0] * H
      for ci, lits in enumerate(hard):
        k = 0
        for v, sign in lits:
          if bool((c >> v) & 1) == sign:
            k += 1
        out[ci] = k
      return out

    def flip_map(j, c):
      d = {}
      for v in dvar_lists[j]:
        now = (c >> v) & 1
        for ci, sign in inc.get(v, ()):
          d[ci] = d.get(ci, 0) + (1 if now != sign else -1)
      return d

    c = random_chunk()
    cnt = counts_of(c)
    unsat = [i for i, x in enumerate(cnt) if x == 0]
    pos = [-1] * H
    for k, i in enumerate(unsat):
      pos[i] = k

    def add_unsat(i):
      if pos[i] < 0:
        pos[i] = len(unsat)
        unsat.append(i)

    def del_unsat(i):
      k = pos[i]
      if k < 0:
        return
      last = unsat[-1]
      unsat[k] = last
      pos[last] = k
      unsat.pop()
      pos[i] = -1

    def apply(j, d):
      nonlocal c
      c ^= delta_chunks[j]
      for ci, dd in d.items():
        old = cnt[ci]
        new = old + dd
        cnt[ci] = new
        if old == 0 and new > 0:
          del_unsat(ci)
        elif old > 0 and new == 0:
          add_unsat(ci)

    def score(d):
      br = ga = 0
      for ci, dd in d.items():
        old = cnt[ci]
        new = old + dd
        if old and not new:
          br += 1
        elif not old and new:
          ga += 1
      return br, ga

    def restart():
      nonlocal c, cnt, unsat, pos
      c = random_chunk()
      cnt = counts_of(c)
      unsat = [i for i, x in enumerate(cnt) if x == 0]
      pos = [-1] * H
      for k, i in enumerate(unsat):
        pos[i] = k

    st_sls = stats
    st_sls["sls_steps"] = 0
    st_sls["sls_restarts"] = 0
    st_sls["sls_suffix_fails"] = 0
    st_sls["sls_delta_nnz"] = t_all

    def focus_var():
      if num_mixed:
        i = rng.randrange(num_mixed)
        m = (mixed_pos[i] | mixed_neg[i]) & prefix_mask
        if m:
          return random_bit(m)
      if coupled:
        i = rng.randrange(num_coupled)
        m = coupled[i][1] & prefix_mask
        if m:
          return random_bit(m)
      lits = hard[rng.randrange(H)]
      return lits[rng.randrange(len(lits))][0]

    steps = 0
    best_unsat = len(unsat)
    stall = 0
    max_stall = max(8000, 6 * H)
    suffix_fails = 0
    while steps < sls_steps:
      st_sls["sls_steps"] = steps
      if not unsat:
        valid = eval_suffix(c)
        if valid:
          witness = _witness(valid, suffix, c)
          assert _satisfies(original, witness), "internal SAT witness check failed"
          return witness
        suffix_fails += 1
        st_sls["sls_suffix_fails"] = suffix_fails
        v = focus_var()
        js = owners.get(v)
        j = js[rng.randrange(len(js))] if js else rng.randrange(n_indep)
        apply(j, flip_map(j, c))
        steps += 1
        continue

      if len(unsat) < best_unsat:
        best_unsat = len(unsat)
        stall = 0
      else:
        stall += 1
      if stall > max_stall:
        restart()
        st_sls["sls_restarts"] += 1
        best_unsat = len(unsat)
        stall = 0
        steps += 1
        continue

      ci = unsat[rng.randrange(len(unsat))]
      cand = set()
      for v, _s in hard[ci]:
        cand.update(owners.get(v, ()))
      if not cand:
        restart()
        st_sls["sls_restarts"] += 1
        best_unsat = len(unsat)
        stall = 0
        steps += 1
        continue
      clist = list(cand)
      if len(clist) > 16:
        clist = [clist[rng.randrange(len(clist))] for _ in range(16)]
      if rng.random() < 0.32:
        j = clist[rng.randrange(len(clist))]
        apply(j, flip_map(j, c))
      else:
        best = None
        for j in clist:
          d = flip_map(j, c)
          br, ga = score(d)
          key = (br - ga, br)
          if best is None or key < best[0]:
            best = (key, j, d)
        apply(best[1], best[2])
      steps += 1

    st_sls["sls_steps"] = steps
    raise SearchBudgetExceeded("prefix SLS budget exhausted: UNKNOWN")

  plane_count = max(1, max_prefix_width.bit_length())
  planes = [0] * plane_count
  all_prefix_clauses = (1 << prefix_count) - 1

  def add_sat(clause_mask):
    carry = clause_mask
    for b in range(plane_count):
      carry, planes[b] = planes[b] & carry, planes[b] ^ carry
      if not carry:
        break

  def sub_sat(clause_mask):
    borrow = clause_mask
    for b in range(plane_count):
      borrow, planes[b] = ~planes[b] & borrow, planes[b] ^ borrow
      if not borrow:
        break

  for v in prefix:
    if (chunk_vals >> v) & 1:
      if positive_col[v]:
        add_sat(positive_col[v])
    elif negative_col[v]:
      add_sat(negative_col[v])

  for step in range(1 << len(independent)):
    if max_chunks is not None and stats["chunks"] >= max_chunks:
      raise SearchBudgetExceeded("prefix budget exhausted: UNKNOWN")
    stats["chunks"] += 1
    if step:
      flip = (step & -step).bit_length() - 1
      old_vals = chunk_vals
      delta = delta_chunks[flip]
      chunk_vals ^= delta
      coupled_rhs ^= delta_coupled[flip]
      # The only changed prefix bits are in this delta, so the toggled
      # on/off sets are subset tests against it.  In particular this avoids
      # masking the whole n-bit chunk against prefix_mask on every step.
      turned_on = delta & ~old_vals
      turned_off = delta & old_vals
      t = turned_on
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        if positive_col[v]:
          add_sat(positive_col[v])
        if negative_col[v]:
          sub_sat(negative_col[v])
        t &= t - 1
      t = turned_off
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        if negative_col[v]:
          add_sat(negative_col[v])
        if positive_col[v]:
          sub_sat(positive_col[v])
        t &= t - 1

    sat_any = 0
    for plane in planes:
      sat_any |= plane
    if sat_any != all_prefix_clauses:
      stats["prefix_pruned"] += 1
      continue

    valid = base_valid

    # Apply coupled XOR masks first (each cuts surviving bits by 50%)
    for i in range(num_coupled):
      valid &= coupled_masks[i] if ((coupled_rhs >> i) & 1) else coupled_inv_masks[i]
      if not valid:
        break

    if not valid:
      continue

    # Apply active mixed clauses (sorted fewest-prefix-literals first)
    not_chunk = ~chunk_vals
    for i in range(num_mixed):
      if (chunk_vals & mixed_pos[i]) or (not_chunk & mixed_neg[i]):
        continue
      valid &= mixed_suf[i]
      if not valid:
        break

    if valid:
      witness = _witness(valid, suffix, chunk_vals)
      assert _satisfies(original, witness), "internal SAT witness check failed"
      return witness
  return None


def _materialize_lift_rows(rows, col_mono, ncols, n, clauses, clause_set,
                          max_aux=4096, max_rows=4096):
  """Expose the reduced polynomial basis to Boolean propagation/search.

  ``rows`` are RREF rows over monomial columns ``col_mono``.  Degree-1 columns
  are original variables.  For each degree->=2 monomial we introduce one
  auxiliary variable y_S with the exact Tseitin definition y_S <-> AND(S), and
  turn the row into the XOR equation over {x_v, y_S}.  Rows are taken
  shortest-support first until the aux/row budgets are exhausted.

  Why this is sound: the rows are linear combinations of the clause/gate ANF
  equations, so every consistent Boolean lift (monomial = product) satisfies
  them.  Giving each monomial its product variable defines the same lift, so
  the extended system is equisatisfiable with the original formula.  It is
  also what lets BCP and the prefix/suffix truth tables reason about products
  that previously existed only inside the RREF oracle.

  Returns (new_n, added_equations, stats).  Definition clauses are appended to
  ``clauses`` / ``clause_set`` in place.
  """
  lhs_mask = (1 << ncols) - 1

  def cols_of(mask):
    out = []
    t = mask
    while t:
      lb = t & -t
      out.append(lb.bit_length() - 1)
      t ^= lb
    return out

  def has_product(mask):
    t = mask
    while t:
      lb = t & -t
      if len(col_mono[lb.bit_length() - 1]) > 1:
        return True
      t ^= lb
    return False

  def emit(lits):
    key = tuple(sorted(lits))
    if key not in clause_set:
      clause_set.add(key)
      clauses.append(key)

  candidates = []
  for row in rows:
    lhs = row & lhs_mask
    if not lhs or lhs.bit_count() < 2 or not has_product(lhs):
      continue
    rhs = (row >> ncols) & 1
    candidates.append((lhs.bit_count(), lhs, rhs))
  candidates.sort(key=lambda item: (item[0], item[1]))

  aux = {}                       # monomial column -> variable id
  next_var = n
  added = []
  stats = {"aux_vars": 0, "aux_defs": 0, "material_rows": 0}
  for _w, lhs, rhs in candidates:
    if len(added) >= max_rows:
      break
    cols = cols_of(lhs)
    need = [c for c in cols
            if len(col_mono[c]) > 1 and c not in aux]
    if next_var - n + len(need) > max_aux:
      continue
    support = 0
    for c in cols:
      mono = col_mono[c]
      if len(mono) == 1:
        v = mono[0]
      else:
        v = aux.get(c)
        if v is None:
          v = next_var
          next_var += 1
          aux[c] = v
          # y <-> AND(mono): (not y or u_i) and (y or not u_1 or ...)
          for u in mono:
            emit([(v, False), (u, True)])
          emit([(v, True)] + [(u, False) for u in mono])
          stats["aux_defs"] += 1
      support |= 1 << v
    if support:
      added.append((support, rhs))
      stats["material_rows"] += 1
  stats["aux_vars"] = next_var - n
  return next_var, added, stats


def solve_unified(pos, neg, all_c, n, max_lift_cols=80000, max_lift_rows=80000,
                  max_window_bits=20, gate_multiples=False, use_lift=True,
                  max_algebra_rounds=32, max_clusters=256,
                  max_pair_clauses=256, max_chunks=None, stats=None,
                  max_cluster_bits=14, rewrite_xor=True, rewrite_gates=False,
                  linear_elimination=True, max_linear_rounds=1,
                  xl_rounds=2, xl_degree=3, xl_width=8, max_xl_rows=8192,
                  xl_select="f4", sls_steps=0, sls_seed=12345,
                  materialize_rows=False, max_aux_vars=4096,
                  max_material_rows=4096, min_material_vars=256,
                  fallback="jacsat"):
  """Exact SAT solver with bounded-width truth tables and optional search cap.

  max_cluster_bits : local truth-table width for the dual-rail clustering pass
                     (<= max_window_bits; larger = stronger deductions, costlier).
  rewrite_xor      : replace each exact parity coset by its one XOR row instead
                     of the 2^(k-1) clause encodings (same Boolean function).
  rewrite_gates    : replace each Tseitin gate's 3 clauses by the exact 4-row
                     span {G,uG,vG,uvG}.  Same row count but better shaped rows;
                     off by default because the clause rows are already sparse.
  linear_elimination : before the monomial pass, RREF the linear subsystem and
                     substitute its pivot definitions through every nonlinear
                     polynomial; absorb polynomials that become linear and
                     repeat.  Solved variables then never become monomial
                     columns (the "linear rows are solved, forget them" rule).
  max_linear_rounds: inner fixpoint cap for that absorption.
  xl_rounds        : degree extensions of the residual nonlinear core
                     (0 disables).  When nonzero, linear absorption runs to a
                     fixpoint first, then ONE Macaulay pass is built and RREF'd:
                     xl_select='f4' takes leading-monomial lcm pairs and skips
                     coprime pairs (product criterion); 'xl' multiplies
                     support/hub variables.  Columns are ordered
                     degree-descending, so elimination consumes high-degree
                     monomials first and exposes low-degree/univariate rows.
  xl_degree        : maximum total degree in the extended Macaulay matrix
                     (default 3).
  xl_width         : multiplier variables considered per row for xl_select=
                     'xl' (support + hubs); F4 uses leading monomials instead.
  xl_select        : 'f4' (pair/LM selection, default) or 'xl' (support/hubs).
  max_xl_rows      : row budget for the one degree-extension pass.
  fallback         : when the chunked prefix decomposition exhausts its budget,
                     hand the current clause database (original + learned
                     nogoods + forced units) to this complete solver instead of
                     returning UNKNOWN.  'jacsat' is the pure-Python DPLL in
                     this file group; None restores strict budget semantics.
                     The decomposition is an accelerator/learner, not a
                     precondition for completeness.
  materialize_rows : expose the reduced monomial row space to BCP/search by
                     defining y_S <-> AND(S) auxiliaries and adding the rows as
                     XOR equations.  This adds no *linear* consequences (the
                     RREF rank is unchanged); it only helps once a partial
                     assignment fixes factors, at the price of more search
                     variables.  OFF by default after an A/B on b8 showed zero
                     new units at the root and a doubled prefix clause set.
  sls_steps        : optional stochastic-local-search steps over the
                     independent prefix coordinates when max_chunks is finite
                     and the prefix space is astronomically larger.  OFF by
                     default (0) because the algebra path should be tried
                     first; found witnesses are exact, budget exhaustion is
                     UNKNOWN, max_chunks=None remains exhaustive Gray.
  """
  if not 0 <= max_window_bits <= 22:
    raise ValueError("max_window_bits must be between 0 and 22")
  raw_rows, _wide = jacsat.build_rows(pos, neg, all_c.bit_count())
  original = _normalise(raw_rows)
  del raw_rows                    # the dense/lazy column form stays readable
  clauses = list(original)
  clause_set = set(clauses)
  equations = set()
  known = vals = 0
  all_vars = (1 << n) - 1
  st = stats if stats is not None else {}
  st.update(algebra_rounds=0, algebraic_units=0, monomial_clauses=0,
            clusters=0, cluster_units=0, cluster_clauses=0,
            chunks=0, prefix_pruned=0, prefix_pivots=0,
            prefix_candidates=0, lift_skipped=0, lift_rows=0,
            lift_covered=0, lift_gates=0, lift_xors=0, linear_closed=0,
            lift_linear_rows=0, lift_expand_skipped=0,
            xl_rows=0, xl_rounds=0, xl_linear=0,
            aux_vars=0, aux_defs=0, material_rows=0, material_eqs=0,
            material_units=0, material_units_orig=0,
            sls_steps=0, sls_restarts=0, sls_suffix_fails=0,
            fallback_calls=0, fallback_solved=0)

  need_xor_scan = True
  need_lift = True
  linear_closed = False        # reduced lift has no nonlinear monomials left
  xl_force = False             # next pass is the one-shot F4/XL extension
  xl_done = False
  last_basis = None            # last reduced monomial row space, for search
  last_lift_known_count = 0

  # Clause DB is append-only until the terminal cluster phase, so its packed
  # columns / row adjacency / occurrence OR can be cached by length.  The old
  # loop compacted satisfied clauses at every iteration, which forced a full
  # pack_cols + build_rows rebuild even when nothing had changed.
  packed = None
  packed_len = -1
  packed_rows = packed_wide = packed_occ = None

  while True:
    if packed is None or len(clauses) != packed_len:
      packed = jacsat.pack_cols(clauses, n)
      packed_len = len(clauses)
      packed_rows, packed_wide = jacsat.build_rows(
          packed[0], packed[1], packed[2].bit_count())
      packed_occ = (packed[0].occ_view() if hasattr(packed[0], "occ_view")
                    else [p | g for p, g in zip(packed[0], packed[1])])
    args = packed
    if need_xor_scan:
      equations.update(jacsat.recover_xors(args[0], args[1], len(clauses)))
      need_xor_scan = False

    eqs = list(equations)
    propagated = jacsat.propagate(*args, eqs, known, vals,
                                 rows=packed_rows, wide=packed_wide,
                                 occ=packed_occ)
    if propagated is None:
      return None
    known, vals, unsat = propagated
    if not unsat:
      witness = vals & known
      assert _satisfies(original, witness), "internal SAT witness check failed"
      return witness
    free_mask = all_vars & ~known
    free = [v for v in range(n) if (free_mask >> v) & 1]

    if len(free) <= max_window_bits:
      valid, _masks = _window(clauses, eqs, n, free, known, vals)
      if not valid:
        return None
      witness = _witness(valid, free, vals)
      assert _satisfies(original, witness), "internal SAT witness check failed"
      return witness

    # Re-run heavy ANF/gate lift only when new equations/clauses arrived
    # or at least 4 new variables have been fixed since the last lift.  Once
    # the reduced system is fully linear there is nothing for another round of
    # monomial variables to add: its linear closure is already exact.
    if xl_force and linear_closed:
      xl_force = False
    should_lift = (use_lift and not linear_closed and
                   (xl_force or st["algebra_rounds"] < max_algebra_rounds) and
                   (xl_force or need_lift or
                    (known.bit_count() - last_lift_known_count) >= 4))

    if should_lift:
      need_lift = False
      last_lift_known_count = known.bit_count()
      residual = _residual_rows(clauses, known, vals)
      if residual is None:
        return None
      if linear_elimination:
        built = anf_lift.build_reduced_system(
            residual, equations, n, known, vals,
            max_cols=max_lift_cols, max_rows=max_lift_rows,
            gate_multiples=gate_multiples,
            replace_xor=rewrite_xor, replace_gates=rewrite_gates,
            # On the one F4/XL pass, finish linear absorption before building
            # the Macaulay slice; otherwise the slice is computed against an
            # only partially eliminated linear core.
            max_linear_rounds=(8 if xl_force else max_linear_rounds),
            xl_rounds=(xl_rounds if xl_force else 0),
            xl_degree=xl_degree, xl_width=xl_width,
            max_xl_rows=max_xl_rows, xl_select=xl_select)
        xl_force = False
        if built[0] == "UNSAT":
          return None
        rows, col_mono, ncols, linfo, new_linear = built
        # The builder's basis spans every linear row it used.  Replace the
        # propagator's set with it (same span, no unbounded support growth):
        # solved rows are definitions, and keeping the reduced definition map
        # is enough for BCP/GF(2).
        equations.clear()
        equations.update(new_linear)
        st["lift_linear_rows"] += linfo.get("linear_rows", 0)
        st["lift_expand_skipped"] += linfo.get("expand_skipped", 0)
        st["xl_rows"] += linfo.get("xl_rows", 0)
        st["xl_rounds"] += linfo.get("xl_rounds", 0)
        st["xl_linear"] += linfo.get("xl_linear", 0)
        closed_here = bool(linfo.get("all_linear"))
      else:
        built = anf_lift.build_sparse_system(
            residual, equations, n, known, vals,
            max_cols=max_lift_cols, max_rows=max_lift_rows,
            gate_multiples=gate_multiples,
            replace_xor=rewrite_xor, replace_gates=rewrite_gates)
        if built[0] == "UNSAT":
          return None
        rows, col_mono, ncols, linfo = built
        closed_here = False
      st["lift_skipped"] += linfo["skipped"]
      st["lift_rows"] += linfo["rows"]
      st["lift_covered"] += linfo["covered_clauses"]
      st["lift_gates"] += linfo["gates"]
      st["lift_xors"] += linfo["xor_groups"]
      if not rows:
        # Nothing fit the monomial budget (or the reduced core is empty).
        if closed_here:
          # No nonlinear monomial survives the linear elimination: Gaussian
          # elimination over the returned basis is the exact residual algebra.
          linear_closed = True
          st["linear_closed"] = 1
      else:
        st["algebra_rounds"] += 1
        jacsat.rref(rows, ncols)
        last_basis = (list(rows), list(col_mono), ncols)
        consequence = _read_lift(rows, col_mono, ncols)
        if consequence is None:
          return None
        units, nogoods, pure, reduced_linear = consequence
        if (reduced_linear and not linfo["clause_skipped"]
            and not linfo["gate_skipped"] and not linfo["xor_skipped"]):
          # Every surviving reduced equation is linear in the original
          # variables and all active structure was encoded: Gaussian
          # elimination is complete.  More monomial variables/rounds cannot
          # add a consequence (they would just re-encode the same clauses).
          linear_closed = True
          st["linear_closed"] = 1
        changed = False
        for v, bit in units.items():
          bitv = 1 << v
          value = bool(vals & bitv)
          if known & bitv and value != bool(bit):
            return None
          if not known & bitv:
            known |= bitv
            vals = (vals | bitv) if bit else (vals & ~bitv)
            st["algebraic_units"] += 1
            changed = True
            need_lift = True       # re-reduce modulo the new unit
        old_eqs = len(equations)
        equations.update(pure)
        if len(equations) != old_eqs and not closed_here:
          changed = True
          need_lift = True
        for clause in nogoods:
          clause = tuple(sorted(clause))
          if clause not in clause_set:
            clause_set.add(clause)
            clauses.append(clause)
            st["monomial_clauses"] += 1
            changed = True
            need_lift = True
            need_xor_scan = True
        if changed:
          continue
    else:
      # Nothing will consume the pending lift request this round: either
      # lifting is disabled (use_lift=False) or its budget is exhausted.
      # Clearing it is required for the fixpoint break below to fire; without
      # this, use_lift=False and max_algebra_rounds exhaustion spin forever.
      need_lift = False
    if not should_lift and not need_lift and not need_xor_scan:
      # Canonical order: solve the linear subsystem to its fixpoint first,
      # *then* run one degree-extension (F4/XL) pass over the reduced nonlinear
      # core, then eliminate what it exposed.  Re-running the extension every
      # round multiplies rows that the next linear solve will rewrite anyway.
      if (use_lift and linear_elimination and xl_rounds and not xl_done
          and not linear_closed):
        xl_done = True
        xl_force = True
        continue
      break

  # ---- expose the reduced monomial basis to propagation/search -------------
  # RREF already has every consequence linear in the monomials.  Reading back
  # only units/nogoods/pure rows throws away the rows that relate products
  # (e.g. y_uv + x_w = 1).  Materialise each degree->=1 monomial that occurs in
  # a short row as a Tseitin variable y_S <-> AND(S), turn the row into an XOR
  # equation over {x_v, y_S}, and let the ordinary BCP/GF(2)/window machinery
  # use it.  Budget is deliberately small: shortest-support rows are the ones
  # that actually constrain the free variables.
  basis_stats = {"aux_vars": 0, "aux_defs": 0, "material_rows": 0}
  if (materialize_rows and last_basis is not None and linear_elimination
      and not linear_closed and n >= min_material_vars):
    b_rows, b_cols, b_ncols = last_basis
    n0 = n                     # original-variable count (aux start above this)
    # Small formulas are cheaper to solve directly than to grow with
    # product-definition variables; keep the budget proportional too.
    aux_cap = min(max_aux_vars, max(64, 4 * n))
    row_cap = min(max_material_rows, max(64, 4 * n))
    n2, extra_eqs, basis_stats = _materialize_lift_rows(
        b_rows, b_cols, b_ncols, n, clauses, clause_set,
        max_aux=aux_cap, max_rows=row_cap)
    if extra_eqs:
      before = len(equations)
      equations.update(extra_eqs)
      n = n2
      all_vars = (1 << n) - 1
      st["aux_vars"] = basis_stats["aux_vars"]
      st["aux_defs"] = basis_stats["aux_defs"]
      st["material_rows"] = basis_stats["material_rows"]
      st["material_eqs"] = len(equations) - before
      # The new variables/equations can change the BCP+GF2 fixpoint and may
      # force units that the raw clause DB could not see.
      old_known = known
      packed = jacsat.pack_cols(clauses, n)
      packed_len = len(clauses)
      args = packed
      prop = jacsat.propagate(*args, list(equations), known, vals)
      if prop is None:
        return None
      known, vals, unsat = prop
      st["material_units"] = (known & ~old_known & all_vars).bit_count()
      st["material_units_orig"] = (known & ~old_known
                                   & ((1 << n0) - 1)).bit_count()
      if not unsat:
        witness = vals & known
        assert _satisfies(original, witness), "internal SAT witness check failed"
        return witness

  # ---- locally renumber the residual problem ------------------------------
  # All remaining free variables become 0..F-1.  The cluster/prefix stages use
  # variable-index bitmasks; with global ids every mask is n bits wide even
  # when the assignment has pinned most variables, and that traffic dominates
  # the search.  Renumbering also folds known literals out of clauses and known
  # variables out of XOR rows exactly once instead of in every local window.
  known_all, vals_all = known, vals & known
  free_vars = [v for v in range(n) if not (known_all >> v) & 1]
  F = len(free_vars)
  remap = {v: i for i, v in enumerate(free_vars)}

  local_clauses, local_clause_set = [], set()
  for clause in clauses:
    lits, satisfied = [], False
    for v, sign in clause:
      if (known_all >> v) & 1:
        if bool((vals_all >> v) & 1) == sign:
          satisfied = True
          break
      else:
        lits.append((remap[v], sign))
    if satisfied:
      continue
    if not lits:
      return None
    key = tuple(sorted(lits))
    if key not in local_clause_set:
      local_clause_set.add(key)
      local_clauses.append(key)

  local_eqs, seen_eqs = [], set()
  for support, rhs in equations:
    eff = rhs ^ ((support & known_all & vals_all).bit_count() & 1)
    ls = 0
    t = support & ~known_all
    while t:
      lb = t & -t
      ls |= 1 << remap[lb.bit_length() - 1]
      t ^= lb
    if not ls:
      if eff:
        return None
    elif (ls, eff) not in seen_eqs:
      seen_eqs.add((ls, eff))
      local_eqs.append((ls, eff))

  if F <= max_window_bits:
    valid, _masks = _window(local_clauses, local_eqs, F, list(range(F)), 0, 0)
    if not valid:
      return None
    w = _witness(valid, list(range(F)), 0)
  else:
    var_to_clauses = [[] for _ in range(F)]
    for c_idx, clause in enumerate(local_clauses):
      for v, _ in clause:
        var_to_clauses[v].append(c_idx)

    var_to_eqs = [[] for _ in range(F)]
    for e_idx, eq in enumerate(local_eqs):
      t = eq[0]
      while t:
        lb = t & -t
        var_to_eqs[lb.bit_length() - 1].append(e_idx)
        t &= t - 1

    cluster_w = min(max_cluster_bits, max_window_bits)
    clusters = _clusters(local_clauses, local_eqs, range(F),
                         cluster_w, max_clusters)
    pair_budget = max_pair_clauses
    seen_cluster_states = set()
    known_l = vals_l = 0

    for cluster in clusters:
      cluster_mask = 0
      for v in cluster:
        cluster_mask |= 1 << v
      window_vars = [v for v in cluster if not (known_l >> v) & 1]
      if len(window_vars) < 2:
        continue
      state_key = (cluster_mask, known_l & cluster_mask,
                   vals_l & cluster_mask)
      if state_key in seen_cluster_states:
        continue
      seen_cluster_states.add(state_key)

      cand_c_ids = set()
      cand_e_ids = set()
      for v in window_vars:
        cand_c_ids.update(var_to_clauses[v])
        cand_e_ids.update(var_to_eqs[v])
      win_clauses = [local_clauses[i] for i in cand_c_ids]
      win_eqs = [local_eqs[i] for i in cand_e_ids]

      st["clusters"] += 1
      valid, masks = _window(win_clauses, win_eqs, F, window_vars,
                             known_l, vals_l, project=True)
      if not valid:
        return None
      all_ones = (1 << (1 << len(window_vars))) - 1
      for i, v in enumerate(window_vars):
        one = valid & masks[i]
        zero = valid & (all_ones ^ masks[i])
        if one and zero:
          continue
        bitv = 1 << v
        known_l |= bitv
        if int(bool(one)):
          vals_l |= bitv
        else:
          vals_l &= ~bitv
        st["cluster_units"] += 1

      if pair_budget:
        before = len(local_clauses)
        if _extract_cluster_pairs(valid, window_vars, masks, all_ones,
                                  local_clause_set, local_clauses,
                                  pair_budget, st):
          pair_budget -= len(local_clauses) - before

    # Cluster filtering may have forced variables: recompute the free list
    # from the *local* known mask (a stale list is what let _witness overwrite
    # forced values in an earlier revision).
    free_l = [v for v in range(F) if not (known_l >> v) & 1]
    if not free_l:
      w = vals_l & known_l
    else:
      suffix_count = min(max_window_bits, len(free_l))
      prefix, suffix = _partition_free_vars(local_clauses, local_eqs,
                                            free_l, F, suffix_count)
      try:
        w = _prefix_search(local_clauses, local_eqs, F, prefix, suffix,
                           known_l, vals_l, max_chunks, st, local_clauses,
                           sls_steps=sls_steps, sls_seed=sls_seed)
      except SearchBudgetExceeded:
        if fallback != "jacsat":
          raise
        # The chunk decomposition is an accelerator.  If it exhausts its
        # sample budget, finish exactly with the base DPLL on the accumulated
        # clause DB (originals + learned nogoods + forced units).  This is the
        # difference between "b8 never resolves" and SAT in a few seconds.
        st["fallback_calls"] += 1
        fclauses = list(clauses)
        t = known
        while t:
          lb = t & -t
          v = lb.bit_length() - 1
          fclauses.append([(v, bool(vals & lb))])
          t ^= lb
        # Cluster filtering lives in the local numbering; carry its units too.
        t = known_l
        while t:
          lb = t & -t
          i = lb.bit_length() - 1
          fclauses.append([(free_vars[i], bool(vals_l & lb))])
          t ^= lb
        fpos, fneg, fallc, fn = jacsat.pack_cols(fclauses, n)
        w = jacsat.solve(fpos, fneg, fallc, fn)
        st["fallback_solved"] = int(w is not None)
        if w is None:
          return None
        assert _satisfies(original, w), "jacsat fallback returned a bad model"
        # jacsat's witness is already in global variable numbering; do not run
        # it through the local free-variable remapping below.
        return w

  if w is None:
    return None
  witness = vals_all & known_all
  for i, v in enumerate(free_vars):
    if (w >> i) & 1:
      witness |= 1 << v
  assert _satisfies(original, witness), "internal SAT witness check failed"
  return witness



def _extract_cluster_pairs(valid, window_vars, masks, all_ones, clause_set, clauses, pair_budget, st):
  """Extract disallowed 2-literal clauses from a cluster's valid truth-table mask."""
  if not pair_budget:
    return False
  w = len(window_vars)
  cluster_changed = False

  # Fast path when valid has few surviving assignments: mark seen literal pairs directly
  if valid.bit_count() <= 64:
    seen = [[False] * (2 * w) for _ in range(2 * w)]
    t = valid
    while t:
      lb = t & -t
      assign = lb.bit_length() - 1
      lits = [2 * i + ((assign >> i) & 1) for i in range(w)]
      for i in range(w):
        li = lits[i]
        row_s = seen[li]
        for j in range(i + 1, w):
          row_s[lits[j]] = True
      t &= t - 1

    for i in range(w):
      u = window_vars[i]
      for a in (0, 1):
        row_s = seen[2 * i + a]
        for j in range(i + 1, w):
          v = window_vars[j]
          for b in (0, 1):
            if not row_s[2 * j + b]:
              clause = tuple(sorted(((u, not a), (v, not b))))
              if clause not in clause_set:
                clause_set.add(clause)
                clauses.append(clause)
                st["cluster_clauses"] += 1
                pair_budget -= 1
                cluster_changed = True
                if not pair_budget:
                  return cluster_changed
    return cluster_changed

  # Bitmask path when valid is dense
  for i in range(w):
    u = window_vars[i]
    for a in (0, 1):
      ma = valid & (masks[i] if a else all_ones ^ masks[i])
      if not ma:
        continue
      for j in range(i + 1, w):
        v = window_vars[j]
        for b in (0, 1):
          mb = masks[j] if b else all_ones ^ masks[j]
          if ma & mb:
            continue
          clause = tuple(sorted(((u, not a), (v, not b))))
          if clause not in clause_set:
            clause_set.add(clause)
            clauses.append(clause)
            st["cluster_clauses"] += 1
            pair_budget -= 1
            cluster_changed = True
            if not pair_budget:
              return cluster_changed
  return cluster_changed

def _partition_free_vars(clauses, equations, free, n, suffix_count):
  """Grow a tightly coupled suffix neighborhood up to suffix_count so internal
  constraints fold into base_valid while distant variables become prefix-only.

  Works on variable-id sets/adjacency dicts, not n-bit masks: the suffix is
  at most 22 variables, but the rest of a circuit instance can have millions.
  Scopes wider than PAIR_SCOPE are counted for degree only; materialising
  every pair inside a long XOR row is never worth it.
  """
  PAIR_SCOPE = 256
  if len(free) <= suffix_count:
    return [], list(free)

  free_set = set(free)
  adj = {}
  degree = {}

  def add_scope(vs, weight):
    vs = [v for v in vs if v in free_set]
    if not vs:
      return
    for v in vs:
      degree[v] = degree.get(v, 0) + weight
    if len(vs) > PAIR_SCOPE:
      return
    for i, u in enumerate(vs):
      au = adj.setdefault(u, {})
      for w in vs[i + 1:]:
        au[w] = au.get(w, 0) + weight
        aw = adj.setdefault(w, {})
        aw[u] = aw.get(u, 0) + weight

  for clause in clauses:
    add_scope([v for v, _sign in clause], 1)
  for support, _rhs in equations:
    add_scope(_bits_tuple(support) if isinstance(support, int) else support, 2)

  # Seed suffix with the highest-degree free variable, then greedily add
  # variables with the strongest connection to the current suffix cluster.
  seed = max(free, key=lambda v: (degree.get(v, 0), -v))
  suffix_set = {seed}
  conn_score = {v: adj.get(seed, {}).get(v, 0) for v in free if v != seed}

  while len(suffix_set) < suffix_count and conn_score:
    nxt = max(conn_score,
              key=lambda v: (conn_score[v], degree.get(v, 0), -v))
    suffix_set.add(nxt)
    del conn_score[nxt]
    for nbr, w in adj.get(nxt, {}).items():
      if nbr in conn_score:
        conn_score[nbr] += w

  suffix = sorted(suffix_set)
  prefix = [v for v in free if v not in suffix_set]
  return prefix, suffix

def main():
  import argparse
  parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
  parser.add_argument("cnf", nargs="?", help="DIMACS CNF; omit for a parity demo")
  parser.add_argument("--window", type=int, default=20)
  parser.add_argument("--max-chunks", type=int)
  parser.add_argument("--no-lift", action="store_true")
  parser.add_argument("--gate-multiples", action="store_true")
  args = parser.parse_args()
  if args.cnf:
    pos, neg, all_c, n = jacsat.load_dimacs(args.cnf)
  else:
    pos, neg, all_c, n = jacsat.demo_tseitin_k4()
  stats = {}
  started = time.perf_counter()
  try:
    witness = solve_unified(pos, neg, all_c, n, max_window_bits=args.window,
                            max_chunks=args.max_chunks, use_lift=not args.no_lift,
                            gate_multiples=args.gate_multiples, stats=stats)
    result = "UNSAT" if witness is None else "SAT x=%s" % format(witness, "0%db" % n)
  except SearchBudgetExceeded:
    result = "UNKNOWN (search budget exhausted)"
  print("%s  [%.3fs] %s" % (result, time.perf_counter() - started, stats))


if __name__ == "__main__":
  main()
