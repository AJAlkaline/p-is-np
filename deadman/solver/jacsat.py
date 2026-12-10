"""jacsat — a GF(2) Jacobian SAT solver in pure Python (no dependencies;
if numpy is installed, wide GF(2) eliminations dispatch to a bit-packed
vectorized path that is row-for-row identical to the pure fallback).

    python jacsat.py instance.cnf      # or run with no args for a demo

Clauses live in column-major bitmasks: pos[v] / neg[v] are m-bit ints whose
bit c says variable v appears positively / negatively in clause c, so every
clause is tested at once per bitwise operation. (Past a memory budget,
pack_cols() swaps the dense lists for a sparse-truth lazy column store —
identical values through the same list-like interface.) On top of that:

  1. XOR recovery  — clause groups whose falsifying patterns form a parity
     coset are literally one GF(2) equation (Tseitin collapses to pure
     linear algebra; XOR gates in circuits are recovered exactly).
  1b. Counting     — disjoint all-positive clauses are lower bounds and
     all-negative binary-clause cliques are upper bounds; when the sums
     telescope to a contradiction the instance is UNSAT by pure integer
     counting (a cutting-planes fragment — this cracks pigeonhole).
  2. Propagation   — bit-parallel unit propagation plus Gaussian elimination
     over the recovered linear subsystem (full elimination at the root,
     cheap equation scans below it), interleaved to a fixpoint.
  3. Newton probe  — the clause-satisfaction map is linearized over GF(2)
     (prefix/suffix ORs give the exact Boolean differences); steps solve
     J·dx = y, with sparse nullspace-equivalent steps scored by the exact
     residual when the linearization stalls.
  4. Search        — DPLL on the most-constraining free variable, closed
     out by a bit-parallel truth-table leaf solver.
"""


def recover_xors(pos, neg, m):
  """Group clauses by variable support; a group of 2^(k-1) clauses over k
  vars whose falsifying patterns share one parity class is exactly the
  GF(2) equation XOR(support) = 1 ^ parity. Sound by construction."""
  sup = {}
  for v in range(len(pos)):
    t = pos[v] | neg[v]
    while t:
      lb = t & -t
      sup[lb.bit_length() - 1] = sup.get(lb.bit_length() - 1, 0) | (1 << v)
      t &= t - 1
  groups = {}
  for c, s in sup.items():
    groups.setdefault(s, []).append(c)
  eqs = []
  for s, cs in groups.items():
    k = s.bit_count()
    if not k or len(cs) != 1 << (k - 1):
      continue
    pats = set()
    for c in cs:
      cb = 1 << c
      i = p = 0
      t = s
      while t:  # falsifying pattern: bit i set iff var i appears negated
        lb = t & -t
        if neg[lb.bit_length() - 1] & cb:
          p |= 1 << i
        i += 1
        t &= t - 1
      pats.add(p)
    pars = {p.bit_count() & 1 for p in pats}
    if len(pats) == len(cs) and len(pars) == 1:
      eqs.append((s, 1 ^ pars.pop()))
  return eqs


def xor_basis(eqs, n):
  """One-shot Gauss-Jordan consolidation of the recovered XOR system into
  reduced row-echelon form: fewer, denser rows spanning the same space,
  with higher-weight derived XORs surfaced by the elimination itself.
  (Unioning the raw rows back in was measured and rejected: more rows,
  more commit-ripple cost, no forcing benefit.) Returns (masks,
  rhs_bits, col, k): masks[i] is the variable bigint of row i, rhs_bits
  the row-indexed rhs bigint, col[v] the bigint of rows containing v
  (the transposed storage the forcing loop works on), and k the exact
  counter-plane count (2^k exceeds every row width). Returns None if
  elimination produces 0 = 1: UNSAT by pure linear algebra."""
  rows = [em | (rhs << n) for em, rhs in eqs]
  rref(rows, n)
  masks, rhs_bits, col = [], 0, [0] * n
  width = 0
  for row in rows:
    lhs = row & ((1 << n) - 1)
    if lhs == 0:
      if (row >> n) & 1:
        return None
      continue
    width = max(width, lhs.bit_count())
    i = len(masks)
    masks.append(lhs)
    if (row >> n) & 1:
      rhs_bits |= 1 << i
    t = lhs
    while t:
      lb = t & -t
      col[lb.bit_length() - 1] |= 1 << i
      t &= t - 1
  return masks, rhs_bits, col, max(1, width.bit_length())


def counting_contradiction(pos, neg, all_c, n):
  """Integer (not GF(2)) linear structure, recovered from the clauses:
  disjoint all-positive clauses give lower bounds Sigma >= 1, cliques of
  all-negative binary clauses give upper bounds Sigma <= 1. If a disjoint
  lower bounds and b disjoint upper bounds cover exactly the same variables
  and a > b, summing yields a <= Sigma x <= b < a: UNSAT by pure counting
  (a small fragment of cutting planes — this is what cracks pigeonhole).
  Sound by construction: every check is verified exactly."""
  m = all_c.bit_count()
  sup = [0] * m
  cnt_pos = [0] * m
  cnt_neg = [0] * m
  for v in range(n):
    bv = 1 << v
    for col, cnt in ((pos[v], cnt_pos), (neg[v], cnt_neg)):
      t = col
      while t:
        lb = t & -t
        c = lb.bit_length() - 1
        sup[c] |= bv
        cnt[c] += 1
        t &= t - 1

  # At-least-one constraints, greedily filtered to a disjoint family
  alo = []
  covered = 0
  for c in range(m):
    if cnt_neg[c] == 0 and cnt_pos[c] >= 1 and not sup[c] & covered:
      alo.append(sup[c])
      covered |= sup[c]

  # At-most-one constraints: exclusion cliques from all-negative 2-clauses
  adj = [0] * n
  for c in range(m):
    if cnt_pos[c] == 0 and cnt_neg[c] == 2:
      s = sup[c]
      lb = s & -s
      u, v = lb.bit_length() - 1, (s ^ lb).bit_length() - 1
      adj[u] |= 1 << v
      adj[v] |= 1 << u
  cliques = set()
  for v in range(n):
    if not adj[v]:
      continue
    cand = (1 << v) | adj[v]
    t = cand
    ok = True
    while t:  # verify every member excludes every other member
      lb = t & -t
      if (adj[lb.bit_length() - 1] | lb) & cand != cand:
        ok = False
        break
      t &= t - 1
    if ok:
      cliques.add(cand)

  amo = []
  covered = 0
  for cand in sorted(cliques):
    if not cand & covered:
      amo.append(cand)
      covered |= cand

  cov_l = cov_u = 0
  for s in alo:
    cov_l |= s
  for s in amo:
    cov_u |= s
  return bool(alo) and bool(amo) and cov_l == cov_u and len(alo) > len(amo)


try:  # optional: bit-packed numpy acceleration (pure fallback below)
  import numpy as _np
except ImportError:
  _np = None

_NP_MIN_ROWS = 256  # below this the packing conversion is not worth it


def _rref_np(rows, n):
  """rref body on bit-packed uint64 blocks (rows x ceil((n+1)/64)).
  Identical pivot order, identical row XORs, identical output as the
  pure-bigint loop; the per-pivot scans and eliminations run as
  vectorized column ops. `live` is kept as a SUPERSET (updated with the
  pivot row's bits, cleared on demand): a dead candidate bit fails its
  column test and is cleared, and each of the <=n bits dies at most
  once, so staleness costs O(n) column tests overall."""
  R = len(rows)
  W = (n + 1 + 63) // 64
  A = _np.empty((R, W), dtype=_np.uint64)
  for r, row in enumerate(rows):
    A[r] = _np.frombuffer(row.to_bytes(W * 8, "little"), dtype=_np.uint64)
  varmask = (1 << n) - 1
  live = 0
  for row in rows:
    live |= row
  live &= varmask
  one = _np.uint64(1)
  pivots = {}
  pr = 0
  while live and pr < R:
    b = live & -live
    v = b.bit_length() - 1
    wc, off = v >> 6, v & 63
    nz = _np.nonzero((A[pr:, wc] >> off) & one)[0]
    if nz.size == 0:
      live &= ~b  # dead superset bit; each bit dies at most once
      continue
    sel = pr + int(nz[0])
    if sel != pr:
      A[[pr, sel]] = A[[sel, pr]]
    prow = A[pr]
    holders = nz[1:] + pr  # absolute row indices below the pivot
    if holders.size:
      A[holders] ^= prow
    if pr:
      na = _np.nonzero((A[:pr, wc] >> off) & one)[0]
      if na.size:
        A[na] ^= prow
    pivots[v] = pr
    pr += 1
    live |= int.from_bytes(prow.tobytes(), "little") & varmask
    live &= ~b
  for r in range(R):
    rows[r] = int.from_bytes(A[r].tobytes(), "little")
  return pivots


def rref(rows, n):
  """In-place Gauss-Jordan over GF(2); a row holds variable bits plus the
  rhs at bit n. Pivots are taken in increasing variable order, so the
  pivot search costs O(#rows) per pivot instead of O(n x #rows) overall.
  Each pivot round is ONE fused pass over the remaining rows: find the
  first row holding the pivot bit, collect the other holders, and
  accumulate the next liveness mask from the rows that stay (holders are
  OR-ed in after their XOR, so `live` is exact and costs no extra pass).
  Returns {pivot_var: row_index}."""
  if _np is not None and len(rows) >= _NP_MIN_ROWS:
    return _rref_np(rows, n)  # bit-packed vectorized path (same math)
  pivots = {}
  pr = 0
  R = len(rows)
  varmask = (1 << n) - 1  # the rhs column is not a pivot candidate
  live = 0
  for row in rows:
    live |= row
  live &= varmask
  while live and pr < R:
    b = live & -live
    v = b.bit_length() - 1
    sel = -1
    holders = []
    live = 0
    for r in range(pr, R):
      row = rows[r]
      if row & b:
        if sel < 0:
          sel = r
        else:
          holders.append(r)
      else:
        live |= row
    if sel < 0:
      continue  # unreachable while live is exact; kept as a guard
    rows[pr], rows[sel] = rows[sel], rows[pr]
    prow = rows[pr]
    for r in holders:  # remaining rows below the pivot
      rows[r] ^= prow
      live |= rows[r]
    for r in range(pr):  # pivot rows above still holding b (full GJ)
      if rows[r] & b:
        rows[r] ^= prow
    pivots[v] = pr
    pr += 1
    live &= varmask
  return pivots


def sat_mask(pos, neg, x, n):
  """m-bit mask of clauses satisfied by assignment x."""
  s = 0
  for v in range(n):
    s |= pos[v] if (x >> v) & 1 else neg[v]
  return s


def residual(pos, neg, all_c, n, x):
  """Number of clauses falsified by assignment x."""
  return (all_c ^ sat_mask(pos, neg, x, n)).bit_count()


def format_trace(event):
  """One human-readable line for a structured solve(trace=callback) event."""
  kind = event.get("kind", "event")
  depth = event.get("depth")
  prefix = "d%-3s " % depth if depth is not None else ""
  names = {
      "start": "START", "node": "ENTER", "force": "FORCE",
      "bcp_stall": "BCP STALL", "propagate_stall": "PROPAGATION STALL",
      "newton_enter": "NEWTON", "newton_step": "NEWTON STEP",
      "newton_stall": "NEWTON STALL", "newton_solved": "NEWTON SOLVED",
      "branch": "DPLL BRANCH", "conflict": "CONFLICT",
      "backtrack": "BACKTRACK", "exhausted": "SUBTREE DEAD", "leaf_enter": "LEAF",
      "leaf_stall": "LEAF STALL", "solved": "SAT", "finished": "FINISH",
      "lift_stall": "ANF STALL", "lift_forced": "ANF FORCE",
  }
  ignored = {"kind", "depth"}
  parts = []
  for key, value in event.items():
    if key in ignored or value is None:
      continue
    if key == "vars" and isinstance(value, (list, tuple)):
      value = ",".join("x%d" % v for v in value)
    if key == "reason":
      value = str(value).replace("_", " ")
    parts.append("%s=%s" % (key, value))
  return prefix + names.get(kind, kind.upper()) + (" " + " ".join(parts) if parts else "")


def planes_apply(occ, unsat, new_k, planes):
  """Parallel decrement of every unsatisfied clause holding a newly
  assigned variable; one pass over the batch (O(|new_k|) bigint ops).
  occ[v] = pos[v]|neg[v] precomputed by the caller; vars occurring in
  no unsatisfied clause (lit == 0) add nothing and are skipped."""
  c0, c1, ovf = planes
  t = new_k
  while t:
    lb = t & -t
    lit = occ[lb.bit_length() - 1] & unsat
    if lit:
      b1 = lit & ~c0
      c0 ^= lit
      b2 = b1 & ~c1
      c1 ^= b1
      ovf ^= b2
    t &= t - 1
  return c0, c1, ovf


def linear_step(masks, rhs_bits, known, vals, n):
  """Full elimination over the basis rows reduced by the current
  assignment (root only — catches forced units that no single row shows
  on its own). Returns (forced_known, forced_vals) or None on 0 = 1."""
  rows = []
  for ri in range(len(masks)):
    em = masks[ri]
    un = em & ~known
    if un == 0:
      if ((em & vals).bit_count() & 1) != (rhs_bits >> ri) & 1:
        return None
    else:
      r = ((rhs_bits >> ri) & 1) ^ ((em & known & vals).bit_count() & 1)
      rows.append(un | (r << n))
  rref(rows, n)
  fk = fv = 0
  for row in rows:
    lhs = row & ((1 << n) - 1)
    if lhs == 0:
      if (row >> n) & 1:
        return None
    elif lhs & (lhs - 1) == 0:
      fk |= lhs
      if (row >> n) & 1:
        fv |= lhs
  return fk, fv


def _propagate(pos, neg, all_c, n, lin, occ, known, vals, st, rows, root, wide=0, ctx=None, pb=None, trace=None, depth=0):
  """Stateful fixpoint of bit-parallel BCP and GF(2) linear forcing.
  st = [sat, c0, c1, ovf, known, vals, lin_seen] caches the counter
  planes across search nodes (st[0] < 0 => cold start): a node pays
  O(#newly assigned) instead of rebuilding the planes in O(n) on every
  call; lin_seen is the known-mask at the last lazy basis scan (-1 =
  never scanned), which makes that scan delta-driven too. Per-clause
  free-literal counts live in 3 bit-planes: count = c0 + 2*c1 + 4*ovf,
  exact for widths 0..7; wider clauses (mask `wide`) are checked
  explicitly each round via `rows` since their counts would saturate.
  `rows` (clause -> literal list) lets the unit scan iterate only the
  unit clauses instead of all variables. Linear forcing runs as a lazy
  scan over the consolidated XOR basis lin = (masks, rhs_bits, col, k)
  whenever BCP stalls. Returns (known, vals, unsat) or None on conflict;
  callers snapshot st and restore on backtrack. When ctx (a dict with
  trail/lvl/reason/level/confl) is given, forced variables record their
  forcing clause as the reason, assignments are appended to the trail,
  and ctx['confl'][0] receives the conflicting clause id (-1 for a
  linear contradiction, which has no clause)."""
  masks, rhs_bits, col = lin[0], lin[1], lin[2]
  all_v = (1 << n) - 1
  narrow = all_c & ~wide
  if st[0] < 0:  # cold: build sat mask and counter planes from scratch
    sat = 0
    t = known
    while t:
      lb = t & -t
      v = lb.bit_length() - 1
      sat |= pos[v] if vals & lb else neg[v]
      t &= t - 1
    unsat = all_c ^ sat
    if unsat == 0:
      st[0], st[4], st[5] = sat, known, vals
      return known, vals, unsat
    c0 = c1 = ovf = 0
    if hasattr(pos, "store") and rows is not None:
      # lazy columns: row-wise plane build — O(literals) scalar ops
      # instead of streaming all n column materializations through the
      # LRU. Counts free literals per unsatisfied narrow clause; this
      # equals the column ripple's per-VAR counts only because
      # pack_cols normalizes same-sign duplicate literals away
      # (dupscan.py: 608 in the pubkey-union formula before the fix —
      # they desynced this build from planes_apply's per-var
      # decrements and stalled the fixpoint).
      ub = (unsat & narrow).to_bytes((all_c.bit_length() + 7) // 8, "little")
      kb = known.to_bytes((n + 7) // 8, "little")
      b0 = bytearray(len(ub))
      b1 = bytearray(len(ub))
      bo = bytearray(len(ub))
      for c, clause in enumerate(rows):
        if not (ub[c >> 3] >> (c & 7)) & 1:
          continue
        cnt = 0
        for v, sgn in clause:
          if not (kb[v >> 3] >> (v & 7)) & 1:
            cnt += 1
        if cnt & 1:
          b0[c >> 3] |= 1 << (c & 7)
        if cnt & 2:
          b1[c >> 3] |= 1 << (c & 7)
        if cnt & 4:
          bo[c >> 3] |= 1 << (c & 7)
      c0 = int.from_bytes(b0, "little")
      c1 = int.from_bytes(b1, "little")
      ovf = int.from_bytes(bo, "little")
    else:
      t = all_v & ~known
      while t:
        lb = t & -t
        lit = (occ[lb.bit_length() - 1]) & unsat & narrow
        carry = c0 & lit
        c0 ^= lit
        carry2 = c1 & carry
        c1 ^= carry
        ovf |= carry2
        t &= t - 1
    st[0], st[1], st[2], st[3], st[4], st[5] = sat, c0, c1, ovf, known, vals
  else:
    sat, c0, c1, ovf = st[0], st[1], st[2], st[3]
    delta = known & ~st[4]
    if delta:  # assignments since the planes were cached: apply incrementally
      pre = (all_c ^ sat) & narrow  # unsatisfied before the delta batch
      t = delta
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        sat |= pos[v] if vals & lb else neg[v]
        t &= t - 1
      c0, c1, ovf = planes_apply(occ, pre, delta, (c0, c1, ovf))
      st[0], st[1], st[2], st[3], st[4], st[5] = sat, c0, c1, ovf, known, vals
    unsat = all_c ^ sat

  while True:
    if unsat == 0:
      st[0], st[1], st[2], st[3], st[4], st[5] = sat, c0, c1, ovf, known, vals
      return known, vals, unsat
    if (unsat & narrow) & ~(c0 | c1 | ovf):
      if ctx is not None:
        ctx['confl'][0] = ((unsat & narrow) & ~(c0 | c1 | ovf)).bit_length() - 1
      return None  # empty clause (narrow)
    new_k = new_v = 0
    t = unsat & wide  # wide clauses: exact free-literal check, no planes
    while t:
      lb = t & -t
      wc = lb.bit_length() - 1
      cnt = 0
      for v, sgn in rows[wc]:
        if known >> v & 1:
          continue
        cnt += 1
        if cnt > 1:
          break
        fv, fs = v, sgn
      if cnt == 0:
        if ctx is not None:
          ctx['confl'][0] = wc
        return None  # empty clause (wide)
      if cnt == 1:
        if new_k >> fv & 1:
          if bool(new_v >> fv & 1) != fs:
            if ctx is not None:
              ctx['confl'][0] = wc
              ctx['lvl'][fv] = ctx['level'][0]
            return None
        else:
          new_k |= 1 << fv
          if fs:
            new_v |= 1 << fv
          if ctx is not None:
            ctx['reason'][fv] = wc
      t &= t - 1
    units = (unsat & narrow) & c0 & ~c1 & ~ovf
    if units and rows is not None:  # walk unit clauses, not all variables
      t = units
      while t:
        lb = t & -t
        uc = lb.bit_length() - 1
        for v, sgn in rows[uc]:
          if known >> v & 1:
            continue
          if new_k >> v & 1:
            if bool(new_v >> v & 1) != sgn:
              if ctx is not None:
                ctx['confl'][0] = uc
                ctx['lvl'][v] = ctx['level'][0]
              return None
            break
          new_k |= 1 << v
          if sgn:
            new_v |= 1 << v
          if ctx is not None:
            ctx['reason'][v] = uc
          break
        t &= t - 1
    elif units:
      t = all_v & ~known
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        fp, fn = pos[v] & units, neg[v] & units
        if fp and fn:
          if ctx is not None:
            ctx['confl'][0] = (fp & -fp).bit_length() - 1
            ctx['reason'][v] = (fn & -fn).bit_length() - 1
            ctx['lvl'][v] = ctx['level'][0]
          return None
        if fp:
          if new_k & lb and not new_v & lb:
            if ctx is not None:
              ctx['confl'][0] = (fp & -fp).bit_length() - 1
              ctx['lvl'][v] = ctx['level'][0]
            return None
          new_k |= lb
          new_v |= lb
          if ctx is not None:
            ctx['reason'][v] = (fp & -fp).bit_length() - 1
        elif fn:
          if new_k & lb and new_v & lb:
            if ctx is not None:
              ctx['confl'][0] = (fn & -fn).bit_length() - 1
              ctx['lvl'][v] = ctx['level'][0]
            return None
          new_k |= lb
          if ctx is not None:
            ctx['reason'][v] = (fn & -fn).bit_length() - 1
        t &= t - 1
    source = "bcp"
    if new_k == 0:  # BCP stalled -> linear forcing
      if trace is not None:
        trace("bcp_stall", depth=depth, known=known.bit_count(),
              free=(all_v & ~known).bit_count(), unsat=unsat.bit_count())
      if root:  # full re-elimination over the substituted basis rows
        source = "gf2_root"
        out = linear_step(masks, rhs_bits, known, vals, n)
        if out is None:
          if ctx is not None:
            ctx['confl'][0] = -1  # GF(2) contradiction: no single clause
          return None
        new_k, new_v = out
        if ctx is not None:
          t = new_k
          while t:  # GF(2)-forced variables have no clausal reason
            lb = t & -t
            ctx['reason'][lb.bit_length() - 1] = -2
            t &= t - 1
      else:  # lazy scan of the basis rows (deep: elimination is too dear)
        source = "gf2_lazy"
        # Incremental: a row's free support em & ~known can only have
        # shrunk if the row holds a variable assigned since the last
        # scan, so visit only rows touched by the delta (transposed
        # index col[v] = rows holding v). st[6] is the known-mask at the
        # last scan (-1 = never: full scan — weight-1 rows must fire).
        # Unaffected rows kept their free support, hence are still
        # non-unit and non-contradicted: the fired set is identical.
        if st[6] < 0:
          aff = (1 << len(masks)) - 1
        else:
          aff = 0
          t = known & ~st[6]
          while t:
            lb = t & -t
            aff |= col[lb.bit_length() - 1]
            t &= t - 1
        st[6] = known
        t = aff
        while t:
          lb = t & -t
          ri = lb.bit_length() - 1
          em = masks[ri]
          un = em & ~known
          if un == 0:
            if ((em & vals).bit_count() & 1) != (rhs_bits >> ri) & 1:
              if ctx is not None:
                ctx['confl'][0] = -1  # GF(2) contradiction: no single clause
              return None
          elif un & (un - 1) == 0:
            need = ((rhs_bits >> ri) & 1) ^ ((em & known & vals).bit_count() & 1)
            if new_k & un and bool(new_v & un) != bool(need):
              if ctx is not None:
                ctx['confl'][0] = -1  # two rows force the same var both ways
              return None
            new_k |= un
            if need:
              new_v |= un
            if ctx is not None:
              ctx['reason'][un.bit_length() - 1] = -2  # no clausal reason
          t &= t - 1
      if new_k == 0 and pb is not None:
        # stalled even after linear forcing: pseudo-Boolean plugin
        # (integer column reasoning BCP cannot see through carries)
        source = "pb"
        pres = pb(known, vals)
        if pres is None:
          if ctx is not None:
            ctx['confl'][0] = -3  # PB contradiction: no single clause
          return None
        new_k, new_v = pres
        if new_k & known:
          return None  # plugin re-forced a known var: caller bug, stop
      if new_k == 0:
        if trace is not None:
          trace("propagate_stall", depth=depth, reason="bcp_gf2_pb_exhausted",
                known=known.bit_count(), free=(all_v & ~known).bit_count(),
                unsat=unsat.bit_count(), gf2_rows=len(masks), pb=pb is not None)
        st[0], st[1], st[2], st[3], st[4], st[5] = sat, c0, c1, ovf, known, vals
        return known, vals, unsat

    if trace is not None:
      shown = []
      t = new_k
      while t and len(shown) < 12:
        lb = t & -t
        shown.append(lb.bit_length() - 1)
        t &= t - 1
      trace("force", depth=depth, source=source, count=new_k.bit_count(),
            vars=shown, more=max(0, new_k.bit_count() - len(shown)))
    if ctx is not None:
      t = new_k
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        ctx['trail'].append(v)
        ctx['lvl'][v] = ctx['level'][0]
        ctx['phase'][v] = bool(new_v & lb)
        t &= t - 1
    known |= new_k
    vals = (vals & ~new_k) | (new_v & new_k)
    t = new_k
    while t:  # clauses satisfied by the batch
      lb = t & -t
      v = lb.bit_length() - 1
      sat |= pos[v] if new_v & lb else neg[v]
      t &= t - 1
    c0, c1, ovf = planes_apply(occ, unsat & narrow, new_k, (c0, c1, ovf))
    st[0], st[1], st[2], st[3], st[4], st[5] = sat, c0, c1, ovf, known, vals
    unsat = all_c ^ sat


def build_rows(pos, neg, m):
  """Clause -> [(var, sign)] adjacency plus the wide-clause mask
  (width > 7 would saturate the 3-plane counters in _propagate)."""
  if hasattr(pos, "rows_view"):  # lazy column store: rows ARE the truth
    return pos.rows_view()
  rows = [[] for _ in range(m)]
  for v in range(len(pos)):
    t = pos[v]
    while t:
      lb = t & -t
      rows[lb.bit_length() - 1].append((v, True))
      t &= t - 1
    t = neg[v]
    while t:
      lb = t & -t
      rows[lb.bit_length() - 1].append((v, False))
      t &= t - 1
  wide = 0
  for c, lits in enumerate(rows):
    if len(lits) > 7:
      wide |= 1 << c
  return rows, wide


def propagate(pos, neg, all_c, n, eqs, known, vals, pb=None,
              rows=None, wide=None, occ=None):
  """One-shot fixpoint (stateless wrapper kept for callers that verify
  encodings by planting assignments). Returns (known, vals, unsat).
  pb: optional pseudo-Boolean plugin — callable(known, vals) returning
  (forced_known, forced_vals) or None on PB-level contradiction.
  rows/wide/occ: optional caches for callers that propagate the same clause
  database repeatedly.  They depend only on (pos, neg, all_c), never on the
  assignment; recompute them whenever the clause set changes."""
  lin = xor_basis(eqs, n)
  if lin is None:
    return None
  if rows is None or wide is None:
    rows, wide = build_rows(pos, neg, all_c.bit_count())
  if occ is None:
    occ = pos.occ_view() if hasattr(pos, "occ_view") else [p | g for p, g in zip(pos, neg)]
  return _propagate(pos, neg, all_c, n, lin, occ, known, vals, [-1, 0, 0, 0, 0, 0, -1], rows, False, wide, pb=pb)


def solve_null(J, y, n):
  """Solve J·dx = y over GF(2) from column masks; returns the particular
  solution (free variables = 0) plus a nullspace basis. Rows are built by
  transposing the columns: total work is O(#ones in J), not O(|act|*n)."""
  act = y
  for v in range(n):
    act |= J[v]
  rowmap = {}
  for v in range(n):
    t = J[v] & act
    while t:
      lb = t & -t
      rowmap[lb.bit_length() - 1] = rowmap.get(lb.bit_length() - 1, 0) | (1 << v)
      t &= t - 1
  rows = []
  t = act
  while t:
    lb = t & -t
    r_idx = lb.bit_length() - 1
    row = rowmap.get(r_idx, 0)
    if (y >> r_idx) & 1:
      row |= 1 << n
    rows.append(row)
    t &= t - 1
  pivots = rref(rows, n)
  dx = 0
  for v, r in pivots.items():
    if (rows[r] >> n) & 1:
      dx |= 1 << v
  nulls = []
  for f in range(n):
    if f not in pivots:
      w = 1 << f
      for v, r in pivots.items():
        if (rows[r] >> f) & 1:
          w |= 1 << v
      nulls.append(w)
  return dx, nulls


def newton(pos, neg, all_c, n, known, vals, steps=6, rows=None, occ=None, trace=None, depth=0):
  """GF(2) Newton descent. The Jacobian is the exact Boolean difference of
  the clause-satisfaction map (prefix/suffix ORs in O(n)); each candidate
  step — the particular solution and its sparsest nullspace-equivalent
  alternatives — is scored by the exact residual, and a step is taken only
  if it strictly improves. First stall aborts the probe. Probes whose
  eliminated row count exceeds NEWTON_ACT_BUDGET are refused up front.
  When rows/occ are given, candidate scoring is an exact delta over the
  clauses touching the flipped variables (full residual when the touched
  set is large). Optional trace events explain every early exit."""
  free = ((1 << n) - 1) & ~known
  x = vals & known
  m = all_c.bit_count()

  def score(d, base):
    if rows is None:
      return residual(pos, neg, all_c, n, x ^ d)
    touched = 0
    t = d
    while t:
      lb = t & -t
      touched |= occ[lb.bit_length() - 1]
      t &= t - 1
    if touched.bit_count() > m // 4:
      return residual(pos, neg, all_c, n, x ^ d)
    xd = x ^ d
    delta = 0  # newly satisfied minus newly falsified inside touched
    t = touched
    while t:
      lb = t & -t
      before = after = False
      for v, sgn in rows[lb.bit_length() - 1]:
        if bool((x >> v) & 1) == sgn:
          before = True
        if bool((xd >> v) & 1) == sgn:
          after = True
        if before and after:
          break
      delta += after - before
      t &= t - 1
    return base - delta

  for iteration in range(steps):
    act = [pos[v] if (x >> v) & 1 else neg[v] for v in range(n)]
    pre = [0] * (n + 1)
    for v in range(n):
      pre[v + 1] = pre[v] | act[v]
    y = all_c ^ pre[n]
    if y == 0:
      if trace is not None:
        trace("newton_solved", depth=depth, iteration=iteration)
      return x
    suf = 0
    J = [0] * n
    for v in range(n - 1, -1, -1):
      other = pre[v] | suf
      J[v] = (other | pos[v]) ^ (other | neg[v])
      suf |= act[v]
    if not any(J):
      if trace is not None:
        trace("newton_stall", depth=depth, reason="flat_jacobian",
              residual=y.bit_count())
      return None  # flat Jacobian: no linearization can move
    act = y
    for v in range(n):
      act |= J[v]
    if act.bit_count() > NEWTON_ACT_BUDGET:
      if trace is not None:
        trace("newton_stall", depth=depth, reason="activity_budget",
              active=act.bit_count(), budget=NEWTON_ACT_BUDGET,
              residual=y.bit_count())
      return None  # elimination cost exceeds what the probe can earn
    dx, nulls = solve_null(J, y, n)
    dx &= free
    nulls.sort(key=int.bit_count)
    base = y.bit_count()  # residual of x: the FIXED scoring reference
    best_d = None
    best_e = base
    candidates = [dx] + [(dx ^ w) & free for w in nulls[:12]]
    for d in candidates:
      e = score(d, base)
      if e < best_e:
        best_d, best_e = d, e
    if best_d is None:
      if trace is not None:
        trace("newton_stall", depth=depth, reason="no_strict_residual_improvement",
              residual=base, candidates=len(candidates), nullity=len(nulls),
              rank=n - len(nulls))
      return None  # non-linear barrier: no strictly improving step
    if trace is not None:
      trace("newton_step", depth=depth, iteration=iteration, residual=base,
            next_residual=best_e, flips=best_d.bit_count(),
            candidates=len(candidates), nullity=len(nulls))
    x ^= best_d
    if best_e == 0:
      if trace is not None:
        trace("newton_solved", depth=depth, iteration=iteration)
      return x
  if trace is not None:
    trace("newton_stall", depth=depth, reason="step_budget", steps=steps)
  return None


def leaf(pos, neg, unsat, free, n):
  """Exact bit-parallel truth-table sweep over <= ~16 free variables:
  every candidate assignment is one bit in a giant integer."""
  total = 1 << free.bit_count()
  alive = (1 << total) - 1
  tt = {}
  i = 0
  t = free
  while t:
    lb = t & -t
    stride = 1 << i
    m = ((1 << stride) - 1) << stride
    span = stride * 2
    while span < total:
      m |= m << span
      span *= 2
    tt[lb.bit_length() - 1] = m
    i += 1
    t &= t - 1
  t = unsat
  while t and alive:
    cb = t & -t
    cm = 0
    u = free
    while u:
      lb = u & -u
      v = lb.bit_length() - 1
      if pos[v] & cb:
        cm |= tt[v]
      elif neg[v] & cb:
        cm |= alive & ~tt[v]
      u &= u - 1
    alive &= cm
    t &= t - 1
  if not alive:
    return None
  u = (alive & -alive).bit_length() - 1
  x = 0
  i = 0
  t = free
  while t:
    lb = t & -t
    if (u >> i) & 1:
      x |= lb
    i += 1
    t &= t - 1
  return x


USE_ROWS = True  # debug switch: fall back to the all-variable unit scan
# Newton probes are gated on eliminated-row count: rref cost grows
# quadratically in rows, and profiling showed one huge root probe eating
# ~80% of an ecdsa8 solve and failing. Probes bigger than the budget cost
# more than they earn (measured: every family was faster with them off).
NEWTON_ACT_BUDGET = 512
LEARN_HOOK = None  # test hook: called with each learned clause (debug only)
# BRANCH_HOOK: fn(free, known, vals, unsat, depth, ctx) -> bitmask of preferred
# branch variables; the volume scorer then argmaxes over free & boost (falling
# back to free when the hook is silent or disjoint). Guidance only — which free
# variable to branch on never affects soundness or completeness, so a bad hook
# costs time, never correctness. circprobe.py hangs a circuit-Jacobian voter
# here; ships None (byte-identical search behavior).
BRANCH_HOOK = None
# DECIDE_HOOK: fn(bv, depth) called with each chosen branch variable.
# Pure instrumentation (cf. stats); None ships inert.
DECIDE_HOOK = None
PHASE_SAVE = True  # False: decisions always try True first (pre-v3 polarity)
# LIN_DEPTH: run the FULL GF(2) linear step (substitute known into the
# basis and re-eliminate — finds cross-row forced units the lazy per-row
# scan cannot see) at depth < LIN_DEPTH, instead of at the root only.
# 1 = root only (shipped behavior). >1 is an experiment made affordable
# by the numpy rref; strictly more forcing per node, strictly more cost.
LIN_DEPTH = 1
# CHB-lite: conflict-history branching WITHOUT learning (learning-free
# activity scoring, the CDCL branch heuristic stripped of the clause
# database). On every conflict, bump act[v] for the conflict clause's
# vars (or the decision stack for GF(2)/leaf contradictions); halve all
# activities every CHB_DECAY conflicts; branch on max activity over the
# sample candidate set instead of max volume. No learned clauses, no
# backjump protocol, no plane invalidation: monotone by construction.
# Ships OFF (default path byte-identical).
CHB = False
CHB_DECAY = 256
# LOOKAHEAD: failed-literal probing (march-style), one deduction level
# deeper than the fixpoint. At depth < LOOKAHEAD_DEPTH, probe both
# polarities of the top-LOOKAHEAD_K volume candidates with warm-clone
# propagates (delta = one bit, so probes are cheap): a polarity that
# conflicts proves the opposite value — forced like a unit, then
# re-propagate; both dead = conflict at this node. Survivors are ranked
# by the product of known-bit gains (march diff). Ships OFF (0).
LOOKAHEAD_DEPTH = 0
LOOKAHEAD_K = 32
# PURE_JW branch heuristic: measured and REMOVED — lost on every family
# (46x on rand150 UNSAT), volume scoring with phase saving stays.
# Clause learning: shelved. Measured a net loss on every family (storms on
# easy instances, no wins on hard ones) and it fights the design: the counter
# planes want a static clause set, GF(2)-forced vars have no clausal reason
# for conflict analysis, and the backjump protocol added the only wrong
# verdicts the solver has ever produced. The code stays behind the flag as a
# research artifact; LEARN=True is experimental and NOT trusted.
LEARN = False  # no clause database — monotone DPLL + GF(2) search
BACKJUMP = True  # (only consulted when LEARN=True)
# MEMO: veto-only nogood cache — learning without the parts that hurt.
# On each conflict the responsible cut (1UIP via analyze(); the decision
# stack for GF(2)/leaf contradictions, which have no conflict clause) is
# cached as (mask, values): any node whose assignment CONTAINS a cached
# dead pattern retreats chronologically before branching. The clause set,
# counter planes and basis are never touched — no re-propagation of
# learned clauses, no backjumping, no reason bookkeeping beyond what the
# trail already keeps: monotone by construction. Ships OFF.
#
# MEASURED (ab_memo.py): veto-only NEVER fires — 0 hits on rand3 (2571
# entries), b8 (73), b12 (621). Dead patterns do not recur as completed
# assignments; CDCL's power is learned clauses firing as UNITS on
# all-but-one matches. MEMO_FORCE adds exactly that half: an entry with
# exactly one unmatched bit forces it away from the dead value, then
# propagation resumes (the ANF-style continue). Still no clause
# appending, no plane invalidation, no backjumping.
MEMO = False
MEMO_FORCE = False  # requires MEMO; almost-match entries force the last bit
MEMO_MAX = 4096  # FIFO cap; oldest dead patterns evicted first
# ANF monomial lift: a SOUND extra propagator (see anf_lift.py). Each clause
# becomes one exact GF(2) equation over the monomials of its own variables;
# RREF of the residual system forces units and detects contradictions that
# BCP + the parity basis miss. It strictly dominates recover_xors on
# refutation power (measured on small randoms: recover_xors proved 0/1136
# UNSAT, the lift proved 631, +1 XL round 1130). Degree-bounded, so it never
# claims completeness and degrades to "forces nothing", never to a wrong
# answer (oracle-checked: verdict/witness parity with the lift off over
# thousands of instances).
#
# MEASURED, unplanted random 3-SAT at threshold: a NET LOSS as a per-node
# propagator and it does NOT remove search. The node savings are marginal
# (rand3-20: 14->10 nodes; rand3-30: 8->6) and the per-node RREF costs more
# than it saves; one XL round is catastrophic (rand3-30: 16 s for the same
# 6 nodes). This is the Omega(n) polynomial-calculus-degree wall for random
# 3-SAT, not a tuning problem — no bounded-degree lift refutes this family,
# so search stays fundamental here. Documented, like PURE_JW and LEARN.
#
# Its real home is the ROOT: one sound refutation + unit-forcing pass that
# strengthens recover_xors + counting_contradiction on STRUCTURED families
# (Tseitin mixed with nonlinearities, crafted, crypto). Ships OFF; the hook
# runs unconditionally at depth 0 and, below depth 0, only on a small
# residual (just above leaf_vars, where it is affordable). XL stays available
# but is expensive and experimental — leave it at 0 unless measuring.
ANF_LIFT = False        # run the lift (root pass + budgeted deep nodes)
ANF_LIFT_XL = 0         # XL multiplication rounds (0 = native clause degree)
ANF_LIFT_MAXFREE = 20   # below root, only fire when <= this many free vars
ANF_LIFT_MAXCOLS = 8192  # hard monomial cap per call: bail ("TOOBIG"), never grind
_anf_lift = None        # lazily imported module handle (see solve())


def solve(pos, neg, all_c, n, newton_steps=6, leaf_vars=16, stats=None,
          use_xor=True, pb=None, trace=None):
  """Full pipeline: XOR recovery -> one-shot Gauss-Jordan consolidation
  of the linear system -> BCP + lazy basis-row scan on every stall ->
  Newton probe -> DPLL search -> truth-table leaves.

  The search threads one mutable propagation state (counter planes
  cached between nodes, snapshotted and restored on backtrack), so a
  node costs O(#newly assigned) instead of an O(n) plane rebuild. The
  branch heuristic scores free variables against a <=64-clause sample
  of the unsatisfied mask, with phase saving on polarity. Conflict-
  driven learning machinery (1UIP analyze, backjumping, restarts)
  remains behind the LEARN/BACKJUMP flags but ships disabled: measured
  a net loss on every family, and its backjump protocol produced the
  only wrong verdicts this solver has ever returned.

  stats: optional dict; when given, filled with {nodes, max_depth,
  newton_calls, leaf_calls} — pure instrumentation, no behavior change.
  pb: optional pseudo-Boolean propagation plugin (see propagate()); runs
  only when BCP and linear forcing both stall. None = default path,
  byte-identical behavior.
  trace: None (off, no event construction), True (readable events on
  stderr), or callable receiving one structured event dict per event.
  Tracing explains stalls, DPLL choices, conflicts, and backtracking;
  it never changes search decisions."""
  import sys

  emit = None
  if trace is True:
    def emit(kind, **fields):
      print(format_trace(dict(kind=kind, **fields)), file=sys.stderr, flush=True)
  elif callable(trace):
    def emit(kind, **fields):
      trace(dict(kind=kind, **fields))

  global _anf_lift
  if ANF_LIFT and _anf_lift is None:
    import anf_lift as _anf_lift
  sys.setrecursionlimit(max(sys.getrecursionlimit(), 2 * n + 1000))
  if stats is not None:
    stats.update(nodes=0, max_depth=0, newton_calls=0, leaf_calls=0,
                 lift_calls=0, lift_forced=0, lift_unsat=0,
                 memo_learned=0, memo_hits=0, memo_forced=0,
                 look_probes=0, look_forced=0, look_dead=0)
  if isinstance(pos, list):  # never mutate inputs (lazy stores are
    pos, neg = pos[:], neg[:]  # read-only by construction anyway)
  m0 = all_c.bit_count()
  lin = (xor_basis(recover_xors(pos, neg, m0), n)
         if use_xor else ([], 0, [0] * n, 1))
  # use_xor=0: fat arithmetic circuits (e.g. a full EC scalar-mul CNF)
  # where the recoverable XOR basis scales O(rows x n) beyond feasibility;
  # BCP/counting/Newton/search are unaffected. Default path unchanged.
  if lin is None:
    if emit is not None:
      emit("finished", result="UNSAT", reason="gf2_contradiction")
    return None  # 0 = 1 under GF(2): UNSAT by pure linear algebra
  if counting_contradiction(pos, neg, all_c, n):
    if emit is not None:
      emit("finished", result="UNSAT", reason="counting_contradiction")
    return None  # UNSAT by pure integer counting (e.g. pigeonhole)
  if emit is not None:
    emit("start", vars=n, clauses=m0, gf2_rows=len(lin[0]),
         newton_steps=newton_steps, leaf_vars=leaf_vars, use_xor=use_xor)
  all_v = (1 << n) - 1
  orig = (1 << m0) - 1  # learned clauses never enter the bit columns
  rows, wide0 = build_rows(pos, neg, m0)
  occ = pos.occ_view() if hasattr(pos, "occ_view") else [pos[v] | neg[v] for v in range(n)]  # clause-touch sets (delta scoring)
  ac = [all_c]  # clause mask grows as learned clauses are appended
  wide_m = [wide0]
  trail, lvl, reason, confl, cur = [], [-1] * n, [-1] * n, [-1], [0]
  decs = []
  phase = [True] * n  # last assigned polarity per variable (phase saving)
  act = [0.0] * n   # CHB activity: conflict participation, no learning
  chb_n = [0]       # bumps since solve start (drives the decay schedule)

  def chb_bump(vs):
    chb_n[0] += 1
    for v in vs:
      act[v] += 1.0
    if chb_n[0] % CHB_DECAY == 0:
      for i in range(n):
        act[i] *= 0.5

  ctx = {'trail': trail, 'lvl': lvl, 'reason': reason, 'level': cur,
         'confl': confl, 'phase': phase}
  conf = [0]  # conflicts since solve start; geometric restart budget
  budget = [200]

  # Veto-only nogood cache (MEMO): (mask, values) pairs; a node whose
  # assignment contains one is dead. Local to this solve() call.
  from collections import deque
  memo = deque(maxlen=MEMO_MAX)

  def memo_learn(lits):
    """lits: a learned clause as (var, sgn); the dead pattern falsifies
    every literal (v = not sgn)."""
    m = v = 0
    for var, sgn in lits:
      m |= 1 << var
      if not sgn:
        v |= 1 << var
    for em, ev in memo:
      if em == m and ev == v:
        return
    memo.append((m, v))
    if stats is not None:
      stats['memo_learned'] += 1

  def memo_dead(known, vals):
    for m, v in memo:
      if not (m & ~known) and (vals & m) == v:
        return True
    return False

  def memo_probe(known, vals):
    """Almost-match forcing (MEMO_FORCE): an entry whose known bits all
    match the dead pattern and which has exactly ONE unknown bit forces
    that bit away from the dead value (the asserting-unit behavior of a
    learned clause, from the side table). Returns (fk, fv); None on a
    force/force conflict (node is dead)."""
    fk = fv = 0
    for m, v in memo:
      mk = m & known
      if (vals & mk) != (v & mk):
        continue  # a known bit already escapes the pattern
      un = m & ~known
      if not un or un & (un - 1):
        continue  # dead (veto path) or not unit
      fv_bit = 0 if v & un else un
      if fk & un and bool(fv & un) != bool(fv_bit):
        return None  # two entries force the same var both ways
      fk |= un
      fv |= fv_bit
    return fk, fv

  def learn(clause):
    if LEARN_HOOK:
      LEARN_HOOK(clause)
    c = len(rows)
    rows.append(list(clause))
    for v, sgn in clause:  # real bit columns: sat tracks learned clauses too
      (pos if sgn else neg)[v] |= 1 << c
    wide_m[0] |= 1 << c
    ac[0] |= 1 << c

  def analyze(confl_c):
    """First-UIP: resolve the conflict clause against forcing reasons
    until one current-level literal remains. Returns (clause, backlevel):
    backlevel is the deepest level among the other literals (0 if none).
    Variables with no clausal reason (decisions, GF(2)-forced) are not
    resolvable; if they are all that remains, the walk stops and the
    weakened clause is kept — sound, just less aggressive."""
    clause = {}
    for v, sgn in rows[confl_c]:
      clause[v] = sgn
    level = cur[0]
    cnt = sum(1 for v in clause if lvl[v] == level)
    lvl_start = len(trail)  # first trail index of the current level
    while lvl_start > 0 and lvl[trail[lvl_start - 1]] == level:
      lvl_start -= 1
    i = len(trail)
    while cnt > 1 and i > lvl_start:
      i -= 1
      v = trail[i]
      if v not in clause or lvl[v] != level or reason[v] < 0:
        continue
      del clause[v]
      cnt -= 1
      for u, sgn in rows[reason[v]]:
        if u != v and u not in clause:
          clause[u] = sgn
          if lvl[u] == level:
            cnt += 1
    if not clause or cnt == 0:  # nothing resolvable: decision nogood
      return [(v, not b) for v, b in decs], level - 1
    top = max(lvl[v] for v in clause)
    bl = max([lvl[v] for v in clause if lvl[v] < top] or [0])
    return list(clause.items()), bl

  next_node = [1]

  def search(known, vals, st, depth, node_id=0, parent=None,
             branch_var=None, branch_value=None):
    if emit is not None:
      emit("node", node=node_id, parent=parent, depth=depth,
           branch_var=branch_var, branch_value=branch_value)
    if stats is not None:
      stats['nodes'] += 1
      stats['max_depth'] = max(stats['max_depth'], depth)
    while True:
      cur[0] = depth
      confl[0] = -2  # sentinel: no conflict seen yet
      out = _propagate(
          pos, neg, ac[0], n, lin, occ, known, vals, st,
          rows if USE_ROWS else None, depth < LIN_DEPTH, wide_m[0], ctx,
          pb, emit, depth,
      )
      if out is None:
        why = ("clause" if confl[0] >= 0 else "gf2" if confl[0] == -1
               else "pb" if confl[0] == -3 else "unknown")
        if emit is not None:
          emit("conflict", node=node_id, depth=depth, reason=why,
               clause=confl[0] if confl[0] >= 0 else None,
               target=max(0, depth - 1))
        if depth == 0:
          return None  # conflict at the root: UNSAT
        if MEMO:
          if confl[0] >= 0:
            mc, _ = analyze(confl[0])
          else:  # GF(2) contradiction: no conflict clause — decision nogood
            mc = [(v, not b) for v, b in decs]
          memo_learn(mc)
        if CHB:  # conflict participation: clause vars, else the decisions
          if confl[0] >= 0:
            chb_bump([v for v, _sgn in rows[confl[0]]])
          else:
            chb_bump([v for v, _b in decs])
        if not LEARN:
          return ("BJ", depth - 1)  # no clause database: chronological retreat
        if confl[0] >= 0:
          clause, bl = analyze(confl[0])
          if not BACKJUMP:
            bl = depth - 1  # same learned clause, chronological retreat
        else:  # linear contradiction: no clause; blame the decisions
          clause, bl = [(v, not b) for v, b in decs], depth - 1
        learn(clause)
        conf[0] += 1
        if conf[0] >= budget[0]:  # restart: learned clauses + phases survive
          budget[0] += budget[0] // 2 + 100
          return ("BJ", 0)
        return ("BJ", bl)
      known, vals, unsat = out
      if unsat == 0:
        if emit is not None:
          emit("solved", node=node_id, depth=depth, source="propagation")
        return vals & known
      if MEMO and memo and memo_dead(known, vals):
        if stats is not None:
          stats['memo_hits'] += 1
        if depth == 0:
          return None
        return ("BJ", depth - 1)  # cached dead pattern: cheap retreat
      if MEMO and MEMO_FORCE and memo:
        mp = memo_probe(known, vals)
        if mp is None:  # force/force conflict from cached patterns
          if depth == 0:
            return None
          return ("BJ", depth - 1)
        fk, fv = mp
        if fk:
          if stats is not None:
            stats['memo_forced'] += fk.bit_count()
          t = fk
          while t:  # record like any forced var: trail, no clausal reason
            lb = t & -t
            vv = lb.bit_length() - 1
            trail.append(vv)
            lvl[vv] = depth
            reason[vv] = -2
            phase[vv] = bool(fv & lb)
            t &= t - 1
          known |= fk
          vals = (vals & ~fk) | (fv & fk)
          continue  # re-propagate: _propagate picks up the delta
      free = all_v & ~known
      if ANF_LIFT and (depth == 0 or free.bit_count() <= ANF_LIFT_MAXFREE):
        if stats is not None:
          stats['lift_calls'] = stats.get('lift_calls', 0) + 1
        lf = _anf_lift.lift_forced(pos, neg, orig, n, known, vals,
                                   ANF_LIFT_XL, ANF_LIFT_MAXCOLS)
        if lf is None:  # linear-system contradiction: sound conflict
          if emit is not None:
            emit("conflict", node=node_id, depth=depth, reason="anf_gf2",
                 target=max(0, depth - 1))
          if stats is not None:
            stats['lift_unsat'] = stats.get('lift_unsat', 0) + 1
          if depth == 0:
            return None
          confl[0] = -1  # no single clause: a GF(2)-style contradiction
          if not LEARN:
            return ("BJ", depth - 1)
          learn([(v, not b) for v, b in decs])
          conf[0] += 1
          if conf[0] >= budget[0]:
            budget[0] += budget[0] // 2 + 100
            return ("BJ", 0)
          return ("BJ", depth - 1)
        if lf == "TOOBIG":
          if emit is not None:
            emit("lift_stall", node=node_id, depth=depth,
                 reason="monomial_budget", cap=ANF_LIFT_MAXCOLS)
        else:
          fk, fv = lf
          fk &= ~known  # only genuinely new forced literals
          if fk:
            if emit is not None:
              emit("lift_forced", node=node_id, depth=depth, count=fk.bit_count())
            if stats is not None:
              stats['lift_forced'] = stats.get('lift_forced', 0) + fk.bit_count()
            t = fk
            while t:  # record like any forced var: trail entry, no clausal reason
              lb = t & -t
              v = lb.bit_length() - 1
              trail.append(v)
              lvl[v] = depth
              reason[v] = -2
              phase[v] = bool(fv & lb)
              t &= t - 1
            known |= fk
            vals = (vals & ~fk) | (fv & fk)
            continue  # re-propagate: _propagate picks up the delta next round
          if emit is not None:
            emit("lift_stall", node=node_id, depth=depth, reason="no_new_units")
      if newton_steps and (depth == 0 or (unsat & orig).bit_count() <= 24):
        if emit is not None:
          emit("newton_enter", node=node_id, depth=depth,
               free=free.bit_count(), residual=(unsat & orig).bit_count())
        if stats is not None:
          stats['newton_calls'] += 1
        w = newton(pos, neg, orig, n, known, vals, newton_steps, rows, occ,
                   emit, depth)
        if w is not None:
          if emit is not None:
            emit("solved", node=node_id, depth=depth, source="newton")
          return w
      if free.bit_count() <= leaf_vars:
        if emit is not None:
          emit("leaf_enter", node=node_id, depth=depth, free=free.bit_count(),
               residual=(unsat & orig).bit_count(),
               assignments=1 << free.bit_count())
        if stats is not None:
          stats['leaf_calls'] += 1
        r = leaf(pos, neg, unsat & orig, free, n)
        if r is not None:
          if emit is not None:
            emit("solved", node=node_id, depth=depth, source="leaf")
          return (vals & known) | r
        if emit is not None:
          emit("leaf_stall", node=node_id, depth=depth,
               reason="exhaustive_no_witness", free=free.bit_count())
        if depth == 0:
          return None
        if MEMO:
          memo_learn([(v, not b) for v, b in decs])  # decision nogood
        if CHB:
          chb_bump([v for v, _b in decs])  # leaf contradictions have no clause
        if not LEARN:
          return ("BJ", depth - 1)
        learn([(v, not b) for v, b in decs])
        conf[0] += 1
        if conf[0] >= budget[0]:
          budget[0] += budget[0] // 2 + 100
          return ("BJ", 0)
        return ("BJ", depth - 1)
      sample = 0  # <=64 unsatisfied clauses stand in for the full mask
      t = unsat & orig
      for _ in range(64):
        if not t:
          break
        sample |= t & -t
        t &= t - 1
      cand = free
      if BRANCH_HOOK:
        boost = BRANCH_HOOK(free, known, vals, unsat & orig, depth, ctx)
        if boost:
          cand = free & boost or free
      elif sample:
        # Only vars occurring in the sample clauses can score > 0, and
        # every unsatisfied clause holds >= 1 free var, so cand never
        # empties. Same winner, same tie-break (lowest index, strict >),
        # but ~200 scored vars instead of every free var.
        sv = 0
        t = sample
        while t:
          lb = t & -t
          for sv_v, _sgn in rows[lb.bit_length() - 1]:
            sv |= 1 << sv_v
          t &= t - 1
        cand = free & sv
      best, score = 0, -1
      heuristic = "custom_hook" if BRANCH_HOOK else "volume"
      t = cand
      while t:
        lb = t & -t
        v = lb.bit_length() - 1
        s = ((pos[v] | neg[v]) & sample).bit_count()
        if s > score:
          best, score = lb, s
        t &= t - 1
      if LOOKAHEAD_DEPTH and depth < LOOKAHEAD_DEPTH and not BRANCH_HOOK:
        heuristic = "lookahead"
        # Failed-literal probing over the top-K volume candidates. Warm
        # probe clones (delta = one bit) keep each probe cheap; a dead
        # polarity forces the opposite value like a unit, both dead is a
        # conflict at this node, and survivors are ranked by the product
        # of known-bit gains (march diff). CHB is skipped on nodes where
        # lookahead runs: the reduction pick carries stronger signal.
        kth = []
        t = cand
        while t:
          lb = t & -t
          v = lb.bit_length() - 1
          kth.append((((pos[v] | neg[v]) & sample).bit_count(), lb))
          t &= t - 1
        kth.sort(key=lambda sv: (-sv[0], sv[1]))
        fk = fv = 0
        red_score = -1
        for _s, lb in kth[:LOOKAHEAD_K]:
          dead = 0
          gains = [0, 0]
          for pi, bval in enumerate((True, False)):
            stp = st[:]  # warm probe clone; the node state is untouched
            po = _propagate(pos, neg, ac[0], n, lin, occ, known | lb,
                            (vals | lb) if bval else (vals & ~lb), stp,
                            rows if USE_ROWS else None, False, wide_m[0],
                            None, pb)
            if stats is not None:
              stats['look_probes'] += 1
            if po is None:
              dead |= 1 << pi
            else:
              gains[pi] = (po[0] & ~known).bit_count()
          if dead == 3:
            if stats is not None:
              stats['look_dead'] += 1
            if depth == 0:
              return None
            return ("BJ", depth - 1)  # both polarities die here: retreat
          if dead:
            fk |= lb
            if dead == 2:  # False-branch dead -> force True (else False)
              fv |= lb
            if stats is not None:
              stats['look_forced'] += 1
          else:
            rd = (gains[0] + 1) * (gains[1] + 1)
            if rd > red_score:
              best, red_score = lb, rd
        if fk:
          t = fk
          while t:  # record like any forced var: trail, no clausal reason
            lb = t & -t
            v = lb.bit_length() - 1
            trail.append(v)
            lvl[v] = depth
            reason[v] = -2
            phase[v] = bool(fv & lb)
            t &= t - 1
          known |= fk
          vals = (vals & ~fk) | (fv & fk)
          continue  # re-propagate: _propagate picks up the delta
        score = red_score
      elif CHB:
        heuristic = "chb"
        best, score = 0, -1.0
        t = cand
        while t:
          lb = t & -t
          a = act[lb.bit_length() - 1]
          if a > score:
            best, score = lb, a
          t &= t - 1
      snap = st[:]
      tlen = len(trail)
      bv = best.bit_length() - 1
      if DECIDE_HOOK:
        DECIDE_HOOK(bv, depth)
      polarities = ((phase[bv], not phase[bv]) if PHASE_SAVE else (True, False))
      for alternative, bval in enumerate(polarities):
        child = next_node[0]
        next_node[0] += 1
        if emit is not None:
          emit("branch", node=node_id, child=child, depth=depth,
               branch_var=bv, branch_value=int(bval), alternative=alternative,
               heuristic=heuristic, score=score, candidates=cand.bit_count(),
               sample_clauses=sample.bit_count(), free=free.bit_count(),
               residual=(unsat & orig).bit_count())
        trail.append(bv)
        lvl[bv] = depth + 1
        reason[bv] = -1
        phase[bv] = bval
        decs.append((bv, bval))
        r = search(
            known | best, (vals | best) if bval else (vals & ~best), st, depth + 1,
            child, node_id, bv, int(bval),
        )
        decs.pop()
        while len(trail) > tlen:  # unwind this child's assignments
          u = trail.pop()
          lvl[u] = reason[u] = -1
        if isinstance(r, int):
          return r
        st[:] = snap
        if emit is not None:
          emit("backtrack", node=node_id, child=child, depth=depth,
               target=None if r is None else r[1], reason="subtree_dead")
        if r is None:
          return None
        if r[1] < depth:
          return r  # backjump target is above this frame
        if LEARN:
          break  # re-propagate: the learned clause asserts at this level
      # r[1] == depth without learning: this polarity's subtree is dead.
      # Both polarities dead => the whole frame is dead; retreat one level.
      if emit is not None:
        emit("exhausted", node=node_id, depth=depth,
             reason="both_polarities_dead")
      return None if depth == 0 else ("BJ", depth - 1)

  r = search(0, 0, [-1, 0, 0, 0, 0, 0, -1], 0)
  while isinstance(r, tuple):  # learned unit clause: restart at the root
    if emit is not None:
      emit("backtrack", depth=0, target=0, reason="learned_restart")
    trail.clear()
    decs.clear()
    for v in range(n):
      lvl[v] = reason[v] = -1
    root_id = next_node[0]
    next_node[0] += 1
    r = search(0, 0, [-1, 0, 0, 0, 0, 0, -1], 0, root_id)
  if emit is not None:
    emit("finished", result="SAT" if r is not None else "UNSAT",
         nodes=next_node[0] - 1)
  return r


# ---------------------------------------------------------------------------
# Hybrid clause-column storage. The solver's native layout is dense
# column-major bigints (pos[v]/neg[v], m bits each): perfect for the
# bit-parallel core, but the footprint is 2*n*m/64 words — the wall that
# killed the pubkey-union cells (24.9 GB at b=7 / 793k clauses). Past a
# byte budget, pack_cols swaps in a sparse-truth store: per-var CSR
# occurrence arrays are the truth, column bigints are materialized on
# demand and LRU-cached. Values are identical through the same list-like
# interface, so every consumer (propagation planes, newton, leaf, branch
# scoring) runs unchanged; only the memory scaling changes.
# ---------------------------------------------------------------------------
from array import array as _array
from collections import OrderedDict as _OrderedDict


class _ColStore:
  """Sparse truth (CSR occurrence arrays) + an LRU cache of materialized
  m-bit column bigints under a byte budget. kind: 0=pos, 1=neg, 2=occ."""

  def __init__(self, cls, n, budget):
    self.n = n
    self.m = m = len(cls)
    posc = [[] for _ in range(n)]
    negc = [[] for _ in range(n)]
    for c, clause in enumerate(cls):
      for v, s in clause:
        (posc if s else negc)[v].append(c)
    self.pos_off, self.pos_fl = self._csr(posc)
    self.neg_off, self.neg_fl = self._csr(negc)
    self.mbytes = (m + 7) // 8
    self.maxent = max(64, budget // max(1, 3 * self.mbytes))
    self.cache = _OrderedDict()

  @staticmethod
  def _csr(lol):
    off = _array("Q", [0])
    for l in lol:
      off.append(off[-1] + len(l))
    fl = _array("I")
    for l in lol:
      fl.extend(l)
    return off, fl

  def get(self, v, kind):
    key = 3 * v + kind
    x = self.cache.get(key)
    if x is not None:
      self.cache.move_to_end(key)
      return x
    buf = bytearray(self.mbytes)
    if kind != 1:  # pos half (or both for occ)
      off, fl = self.pos_off, self.pos_fl
      for i in range(off[v], off[v + 1]):
        c = fl[i]
        buf[c >> 3] |= 1 << (c & 7)
    if kind != 0:  # neg half (or both for occ)
      off, fl = self.neg_off, self.neg_fl
      for i in range(off[v], off[v + 1]):
        c = fl[i]
        buf[c >> 3] |= 1 << (c & 7)
    x = int.from_bytes(buf, "little")
    self.cache[key] = x
    while len(self.cache) > self.maxent:
      self.cache.popitem(last=False)
    return x

  def rows(self):
    """Clause -> [(var, sign)] adjacency + wide mask, straight from the
    CSR truth — O(literals), no column materialization."""
    rows = [[] for _ in range(self.m)]
    for v in range(self.n):
      off, fl = self.pos_off, self.pos_fl
      for i in range(off[v], off[v + 1]):
        rows[fl[i]].append((v, True))
      off, fl = self.neg_off, self.neg_fl
      for i in range(off[v], off[v + 1]):
        rows[fl[i]].append((v, False))
    wide = 0
    for c, lits in enumerate(rows):
      if len(lits) > 7:
        wide |= 1 << c
    return rows, wide


class LazyCols:
  """List-like clause-column view over a _ColStore: pos[v] / neg[v] /
  occ[v] column bigints materialized on demand. Reads are identical to
  the dense packed lists; only the footprint differs."""

  __slots__ = ("store", "kind")

  def __init__(self, store, kind):
    self.store = store
    self.kind = kind

  def __len__(self):
    return self.store.n

  def __getitem__(self, v):
    return self.store.get(v, self.kind)

  def occ_view(self):
    return LazyCols(self.store, 2)

  def rows_view(self):
    return self.store.rows()


def pack_cols(cls, n, budget=1 << 30):
  """(pos, neg, all_c, n) from a clause list of (var, sign) pairs.
  Dense bigint columns while the estimated footprint fits `budget`;
  past it, lazy columns over sparse occurrence arrays. Clauses are
  normalized first: same-sign duplicate literals are dropped (a
  semantic identity). The counter planes track each VAR once per
  clause, so a repeated literal desyncs the lazy row-wise cold build
  (literal counts) from planes_apply's per-var decrements — the missed
  units stall the fixpoint with unsat != 0. Wall-cell bug, 2026-12-07:
  608 same-sign duplicates in the pubkey-union formula; all regression
  families measured clean (synthetictest/dupscan.py), so normalization
  is a no-op there. Mixed-sign repeats (tautological clauses) are NOT
  rewritten: none exist in any family measured, and dense var-counting
  would over-force them in search — revisit if an encoder ever emits
  one."""
  norm = None
  for c, clause in enumerate(cls):
    if len({v for v, _ in clause}) != len(clause):
      if norm is None:
        norm = list(cls)
      norm[c] = list(dict.fromkeys(clause))
  if norm is not None:
    cls = norm
  m = len(cls)
  if 2 * n * ((m + 63) // 64) * 8 <= budget:
    pos, neg = [0] * n, [0] * n
    for c, clause in enumerate(cls):
      for v, s in clause:
        (pos if s else neg)[v] |= 1 << c
    return pos, neg, (1 << m) - 1, n
  st = _ColStore(cls, n, budget)
  return LazyCols(st, 0), LazyCols(st, 1), (1 << m) - 1, n


def load_dimacs(path):
  """Parse a DIMACS .cnf file into (pos, neg, all_c, n)."""
  pos, neg, m = [], [], 0
  cur = []

  def flush():
    nonlocal m, cur
    for v, s in cur:
      while v >= len(pos):
        pos.append(0)
        neg.append(0)
      (pos if s else neg)[v] |= 1 << m
    m += 1
    cur = []

  for line in open(path):
    if line.startswith(("c", "p", "%")):
      continue
    for tok in line.split():
      lit = int(tok)
      if lit == 0:
        if cur:
          flush()
      else:
        cur.append((abs(lit) - 1, lit > 0))
  if cur:
    flush()
  return pos, neg, (1 << m) - 1, len(pos)


def demo_tseitin_k4():
  """Tseitin parity formula on K4 with one odd charge: UNSAT by linear
  algebra alone (6 vars, 16 clauses, zero search)."""
  edges = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
  pos, neg, m = [0] * 6, [0] * 6, 0
  for u in range(4):
    es = [e for e, (a, b) in enumerate(edges) if u in (a, b)]
    q = u == 0
    for pat in range(8):
      if pat.bit_count() & 1 == q:
        continue  # satisfying assignment of the vertex constraint
      for i, e in enumerate(es):
        (neg if (pat >> i) & 1 else pos)[e] |= 1 << m
      m += 1
  return pos, neg, (1 << m) - 1, 6


if __name__ == "__main__":
  import sys
  import time

  verbose = "--trace" in sys.argv
  args = [a for a in sys.argv[1:] if a != "--trace"]
  pos, neg, all_c, n = load_dimacs(args[0]) if args else demo_tseitin_k4()
  t0 = time.perf_counter()
  w = solve(pos, neg, all_c, n, trace=verbose)
  dt = time.perf_counter() - t0
  out = f"SAT x={w:0{n}b}" if w is not None else "UNSAT"
  print(f"{out}  [{dt:.3f}s, {n} vars, {all_c.bit_count()} clauses]")
  if w is not None:
    assert sat_mask(pos, neg, w, n) == all_c
