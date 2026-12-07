"""circprobe — a circuit-level branch voter for jacsat's BRANCH_HOOK.

jacsat's clause-level Newton probe is starved on gate-heavy CNFs: it is
gated to tiny unsat cores, and blowup.py measured newton=1, leaf=0 on every
ECDSA cell. But the encoder hands us the gate DAG itself (CNF.lin_rows /
CNF.quads in ecdsa_ladder.py), so we can compute the exact Boolean
chain-rule Jacobian of the CIRCUIT — not the clause-satisfaction map — at
the phase-extended point of any search node, and vote for the free
variables a violated constraint is actually sensitive to.

Semantics (all differences exact over GF(2), evaluated at the point where
known vars take their assigned values and free vars take phase saving):

  wire values   — quad outputs evaluate forward in record order (creation
                  order is topological); every other wire reads the point.
  sensitivities — Se[x] = {x} for a free leaf, {} for a known leaf, and for
                  a quad w^cw = (u^cu)(v^cv) the exact chain rule
                      Se[w] = av*Se[u] ^ au*Se[v] ^ (Se[u] & Se[v])
                  with au = value(u)^cu, av = value(v)^cv.
  votes         — a lin row whose parity at the point differs from its rhs
                  votes mask & free; a quad falsified at the point votes
                  Se[w] | ({w} if w free). Two ripple planes count votes:
                  boost = vars with >= 2 votes, else vars with >= 1.

XOR-driven wires deliberately stay leaves here: their structure is linear
and already owned by jacsat's recovered GF(2) basis — the probe's job is
the nonlinear core the basis cannot see.

This is GUIDANCE, never deduction: it only restricts the candidate set the
ordinary volume scorer argmaxes over, so node counts can move but the
verdict cannot (branch choice is immaterial to soundness/completeness).
The wall measured in blowup.py is not claimed to move either — the
question this A/B answers is whether exact circuit-level leverage
information beats a 64-clause volume sample at the same per-node price.

  hook, st = make_hook(cnf.nv, cnf.lin_rows, cnf.quads)
  jacsat.BRANCH_HOOK = hook   # ... solve ...   jacsat.BRANCH_HOOK = None
"""


def make_hook(n, lin_rows, quads, max_depth=None, frontier=False):
  """Build a BRANCH_HOOK closure. max_depth gates the vote to shallow nodes
  (None = every branch node). frontier=True votes only on constraints with
  at least one KNOWN var — the all-phase violation signal is phantom noise
  (measured: ungated votes give a 3138-bit root boost and the b8 tree
  explodes >8x). Returns (hook, st) with st = {calls, ms, boosts}
  instrumentation mutated in place."""
  drv = bytearray(n)  # wire is the output of a quad (in topological order)
  for w, cw, u, cu, v, cv in quads:
    drv[w] = 1
  val = [0] * n  # evaluated value per driven wire
  S = [0] * n    # sensitivity bigint per driven wire
  st = {"calls": 0, "ms": 0.0, "boosts": 0}

  def hook(free, known, vals, unsat, depth, ctx):
    if max_depth is not None and depth > max_depth:
      return 0
    import time
    t0 = time.perf_counter()
    st["calls"] += 1
    phase = ctx["phase"]
    c0 = c1 = 0  # vote planes over free vars: c0 = odd count, c1 = >=2
    for mask, c in lin_rows:
      mk = mask & known
      if frontier and not mk:
        continue
      p = ((mk & vals).bit_count() & 1) ^ c
      mf = mask & free
      while mf:
        lb = mf & -mf
        if phase[lb.bit_length() - 1]:
          p ^= 1
        mf &= mf - 1
      if p:  # violated: any free var in the row flips the parity
        m = mask & free
        c0, c1 = c0 ^ m, c1 | (c0 & m)
    for w, cw, u, cu, v, cv in quads:
      ku = (known >> u) & 1
      kv = (known >> v) & 1
      kw = (known >> w) & 1
      au = (val[u] if drv[u] else ((vals >> u) & 1) if ku else phase[u]) ^ cu
      av = (val[v] if drv[v] else ((vals >> v) & 1) if kv else phase[v]) ^ cv
      val[w] = cw ^ (au & av)
      su = S[u] if drv[u] else ((1 << u) if (free >> u) & 1 else 0)
      sv = S[v] if drv[v] else ((1 << v) if (free >> v) & 1 else 0)
      sw = (su if av else 0) ^ (sv if au else 0) ^ (su & sv)
      S[w] = sw
      if frontier and not (ku | kv | kw):
        continue  # evaluation runs regardless; the VOTE is frontier-gated
      wp = ((vals >> w) & 1) if kw else phase[w]
      if wp != val[w]:  # gate falsified at the point
        m = sw | ((1 << w) if (free >> w) & 1 else 0)
        c0, c1 = c0 ^ m, c1 | (c0 & m)
    st["ms"] += (time.perf_counter() - t0) * 1000
    if c1:
      st["boosts"] += 1
      return c1
    if c0:
      st["boosts"] += 1
    return c0

  return hook, st
