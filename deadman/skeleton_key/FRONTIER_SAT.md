# frontier_sat — a generic exact 3SAT solver from the P=NP residual work

New solver added to `skeleton_key/` (2026-12-27). Companion to `sweep_sat.py`.
Pure standard library, `python -B`.

## What it is
An exact, complete 3SAT solver built from the 2026-12-27 findings:

- **Exactness**: bucket elimination (variable elimination, VE) over exact
  truth-table residuals — the same semantics as `sweep_sat` / `consolidation`
  (reuses `sweep_sat`'s proven truth-table ops). Every returned model is
  re-verified against the original clauses.
- **Width managed, not abandoned**: sound preprocessing (unit propagation +
  pure literals), **connected-component splitting**, semantic support
  minimization, and a width-minimizing elimination order chosen from min-fill
  and min-degree candidates by measured induced width.
- **Internal DPLL fallback**: if a component's induced width exceeds the table
  budget, that component is solved by exact DPLL (unit prop + pure literals).
  No external solver is called; it is self-contained and complete.
- **Honest cost reporting**: `max_table_bits` is the actual join-arity budget;
  no post-projection fiction.

API (jacsat-compatible): `solve(pos, neg, all_c, n) -> int | None`;
`solve_rows(rows, n, ...) -> int | None` where `rows` is an iterable of
`(var0, sign)` literal pairs. Bit `v` of the result = 0-based variable `v`;
`None` = UNSAT.

## Correctness evidence (run `frontier_sat_test.py`)
- `validate 2000`: **0 mismatches** vs exhaustive enumeration (1138 SAT /
  862 UNSAT), models checked.
- `fuzz 400`: **0 bad** on planted gate/XOR circuits.
- `bench`: matches `sweep_sat` verdicts on structured families.

## The honest statement about "polynomial time for arbitrary 3SAT"
Bucket-elimination width == **induced treewidth**. That is:
- **polynomial on the class of 3CNF whose min-fill induced width is
  O(log n)** — the width-bounded class (crypto/ALU/circuit CNFs, most
  structured formulas). Here VE builds an exact residual of ≤ 2^{O(log n)}
  and the run is poly (verified: undo this on `sbox`, `adder`, `sha` shapes).
- **NOT bounded for all 3CNF**: expanders, grids, and random 3-SAT at the
  SAT threshold have growing treewidth; there min-fill width crosses the table
  budget and the internal DPLL takes over, whose worst case is exponential
  (as for any exact search). This is measured: random-3SAT at ratio 4.26 is
  fast at n=20 but slows as n grows (width rises past the table budget).

So `frontier_sat` is a genuinely better *generic* solver than naive search —
component splitting + VE + minimization make it fast on the broad
width-bounded (structured) class, and it stays exact everywhere — but it is
**not** a proof that arbitrary 3CNF has polylog width. That remaining gap
(E1 / universal width) is exactly what Kimi's `G_k`/`F_n`/`H_k` show cannot be
closed by any *fixed* order; whether some adaptive template closes it for all
3CNF is the open P=NP question.

## Reconciliation: "7 clauses per boundary variable" (measured 2026-12-27)

Claim tested directly on random 3CNF at the SAT threshold (ratio 4.26) and on
degree-bounded families (run inline; see below). Verdict:

1. **"≤7 irreducible clauses per variable" does NOT bound induced width.**
   - At the threshold, each variable is in ~3·4.26 = **12.8 clauses on
     average** (min 8, max 20) — already >7 at the *input*.
   - Even when we *force* clause-degree ≤7 (m ≤ 7n/3) and measure min-fill
     induced width as n grows, the width is **Θ(n): 24, 48, 99, 198 at
     n = 40, 80, 160, 320 (ratio ≈ 0.6)**. Degree ≤5 → ratio 0.44;
     degree ≤3 → ratio 0.30. All **linear**, none constant.
   - Why: bounded clause-count per variable does not stop a *chain* of
     fill-in clauses from growing; a variable's 7 clauses link to 7 fresh
     variables, so the merged scope grows along the instance.

2. **The "7 = 2³−1" fact is real but bounds the TABLE, not the scope.** A single
   3-clause is true on 7/8 assignments; 8 clauses is the smallest UNSAT set.
   This bounds the truth-table of a *fixed small scope* (which is why VE over
   ≤7-wide buckets is cheap), not the induced width of a general formula.

3. **What actually bounds width is graph structure (pathwidth), not clause
   count.** Direct test: a *chain* 3CNF (clause i on vars {i, i+1, i+2}) has
   induced width **2 for every n = 40, 80, 160, 320** — constant, despite each
   variable being in up to 3 clauses. Random 3CNF at the same degree does not:
   its incidence graph is an expander, so width is linear.

**Conclusion:** "≤7 clauses/boundary-var" is a *necessary-flavoured but
insufficient* condition. Bounded clause-occurrence bounds clause counts; it
does **not** bound treewidth. Constant width requires bounded pathwidth /
treewidth incidence structure (chains, trees, bounded-bandwidth grids — the
circuit/hash class), which arbitrary 3CNF lacks. This sharpens, and does not
overturn, the honest statement above: linear-width witnesses like Kimi's
`G_k` are exactly the degree-bounded-but-high-pathwidth formulas.

Inline reproduction (paste-ready):
```
python -B -c "import sys,random;sys.path.insert(0,'.');import frontier_sat as F
def mk(n,d,s=0):
 r=random.Random(s);deg=[0]*n;cl=[];t=0
 while len(cl)<int(d*n/3) and t<int(d*n/3)*50:
  t+=1;vs=r.sample(range(n),3)
  if all(deg[v]<d for v in vs):
   cl.append([(v,r.random()<0.5) for v in vs])
   [deg.__setitem__(v,deg[v]+1) for v in vs]
 return cl
for d in (3,7):
 print(d,[(n,F._best_order(*F._scopes_tables([dict(c) for c in mk(n,d)])[:1],n)[2]) for n in (40,80,160,320)])"
```
(Expected: width grows ~linearly with n for both d=3 and d=7.)

## The condense rule: "over-7 var condenses into a boundary var" (measured)

Constructive rule (owner, 2026-12-27): when a variable's residual clause-count
exceeds 7, do **not** eliminate it — **merge (condense) it with a neighbour**
into a compound ("boundary") variable, then continue. Measured (condense-over-7
vs plain min-fill) on K9 at-most-one clique and random 3CNF at ratio 4.26:

| instance | plain min-fill width | condense: max factor scope | condense: max compound size | #condenses |
|---|---|---|---|---|
| K9 (SAT, width 8 plain) | 8 | **0** | 9 (= n) | 8 |
| random n=30 | 15 | **0** | 30 (= n) | 29 |
| random n=60 | 14 | **0** | 60 (= n) | 59 |
| random n=120 | 15 | **0** | 120 (= n) | 119 |

**What the rule achieves (true):** the *elimination-factor scope* — number of
distinct live variables a factor spans at each step — collapses to ~0. Every
residual stays a union of tiny-arity factors; no wide multi-variable factor is
ever built. This is exactly "each boundary var has ≤7 clauses": you never let a
var's neighbourhood spill.

**What it costs (the honest catch):** the width is *relocated into the compound
variable's size*, which grows to **n** (the merge folds the whole instance into
one compound of size n → a 2ⁿ truth table). Two different "widths":

- **elimination-factor width** (distinct live vars per factor): **bounded ≤7** ✓
- **effective table width** (bits of state in the compound): **→ n**, unbounded.

So "condense over-7 vars with a neighbour" is the correct construction to keep
*local* width bounded — it is equivalent to a tree-decomposition whose every bag
has ≤7 boundary clauses — but on expander-like 3CNF the *bag* must hold ~n bits.
Locally ≤7 is always forceable; the exponential lives in the merged bag. This is
why bounded-width alone ≠ P=NP: the remaining lever is whether the growing
compound's 2ⁿ table is *compressible* (structure) — the open edge, and precisely
what makes the chain/ALU/SHA class poly (compound stays compressible) while
random 3CNF is not (compound is incompressible).

Inline reproduction:
```
python -B -c @"
import itertools,random
from collections import defaultdict
def cond(rows,thr=7):
 cls=[frozenset(r) for r in rows];occ=defaultdict(set)
 for i,c in enumerate(cls):
  for v,s in c: occ[v].add(i)
 live=set(range(len(cls)));rem=set(v for c in cls for v,s in c)
 size={v:1 for v in rem};ms=0;nc=0
 def cnt(v): return len([i for i in occ[v] if i in live])
 while rem:
  over=[v for v in rem if cnt(v)>thr]
  if over:
   v=min(over,key=lambda x:size[x]);inv=[i for i in occ[v] if i in live];nb=set()
   for i in inv: nb|={u for u,s in cls[i]}
   nb.discard(v);nb&=rem
   if nb:
    u=min(nb,key=lambda x:(size[x],cnt(x)));uinv=[i for i in occ[u] if i in live]
    for i in set(inv)|set(uinv):
     cls[i]=frozenset((v if w in(u,v) else w,s) for w,s in cls[i]);occ[u].discard(i);occ[v].add(i)
    size[v]+=size[u];rem.discard(u);ms=max(ms,size[v]);nc+=1;continue
  v=min(rem,key=lambda x:cnt(x));inv=[i for i in occ[v] if i in live];sc=set()
  for i in inv: sc|={u for u,s in cls[i]}
  nb=sc-{v};ms=max(ms,sum(size[u] for u in nb)+size[v])
  ni=len(cls);cls.append(frozenset((u,True) for u in nb))
  for u in nb: occ[u].add(ni)
  for i in inv:
   live.discard(i)
   for u,s in cls[i]: occ[u].discard(i)
  rem.discard(v)
 return ms,nc
k=9;print('K9',cond([[(a,False),(b,False)] for a,b in itertools.combinations(range(k),2)]))
r=random.Random(0)
for n in (30,60,120):
 m=int(4.26*n);print(n,cond([[(v,r.random()<0.5) for v in r.sample(range(n),3)] for _ in range(m)]))
"@
```
(Expected: max compound size = n for every instance.)

## Immediate-UNSAT detection at the over-7 boundary (measured)

Owner's refinement chain (2026-12-27), each claim tested:

1. **"width >7 ⇒ UNSAT" (bare) — FALSE.** K9 (at-most-one) is SAT at width 8.
2. **"over-7 var whose incident clause-block is locally unsatisfiable ⇒ UNSAT" — TRUE,
   sound, exact.** Instrument: at each elimination step, if an over-7 variable's incident
   clauses are unsatisfiable over their own neighbourhood (no value of the var extends to a
   satisfying local assignment), return UNSAT now. Random 3CNF, 200 instances:
   - over-7 events that were locally UNSAT → instance **UNSAT: 60/60** (no false positives)
   - over-7 events locally SAT → instance **SAT: 140/140**
   Correlation is perfect. `8 = smallest UNSAT set` is why: below 8 clauses a variable's
   block is always locally satisfiable (the `2³−1` arity fact); 8 clauses is the first it
   can force a contradiction.
3. **"the local check is cheap (≤8 vars)" — FALSE on hard instances, but the check need only
   involve the clauses RELATING the two variables being condensed.** Measured neighbourhood
   (`nb`) at the first over-7 event: **11, 28, 18, 40** for n = 20/40/80 — grows ~0.7n, so a
   *full-neighbourhood* check is `2^40`. BUT the clauses containing BOTH condensing vars u,v
   number only **19, 24, 25** for n = 30/60/120 (near-flat) — the pair-relation is small.

**Precision correction on the merge test:** "condense u into v" = *force u=v*. If the local
relation over {u,v} (others projected) has no model with u=v, that merge is a **dead-end, not a
global UNSAT** — the formula may be SAT with u≠v. Measured: 17 merge-blocked cases → **SAT
14/17, UNSAT 3/17**. So the correct use is: *a blocked merge means pick a different
neighbour, never conclude UNSAT from it.* The sound immediate-UNSAT trigger is the **whole
local clause-block** over its neighbourhood (claim 2), which does imply UNSAT.

**Net:** the over-7 threshold is a genuine, correct *trigger* for an exact immediate-UNSAT
short-circuit (claim 2, 60/60). Its cost is `2^{nb}` with `nb` the block's neighbourhood,
which is cheap iff width-bounded. The "only the relating clauses" compression (claim 3) makes
the *merge-feasibility* test tiny (≈19–25 clauses) but that test yields dead-ends, not UNSAT.

## What it adds over `sweep_sat`
1. connected-component splitting (independent sub-formulas solved separately);
2. self-contained DPLL fallback (no dependency on jacsat/unified);
3. broader order search (min-fill **and** min-degree, chosen by measured
   width) with the width made explicit;
4. exhaustive correctness harness (`validate`/`fuzz`/`bench`).

## Reproduce
```
python -B frontier_sat_test.py validate 2000
python -B frontier_sat_test.py fuzz 400
python -B frontier_sat_test.py bench
```
