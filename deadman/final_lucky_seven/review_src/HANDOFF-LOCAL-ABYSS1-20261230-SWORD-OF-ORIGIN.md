# Hand-off to local RunPod abyss1 — full-round RFC6979/ECDSA d via sword_of_origin

**Date:** 2026-12-30  
**Scope:** full-round `d` derivation from the planted RFC6979/ECDSA circuit using the consolidated `sword_of_origin` solver and its streaming front end.  
**Status:** exact solver/front end implemented and unit-tested; full-round `d` recovery is **not yet solved**. The current blocker is elimination fill-in in the affine/quotient/multiplier tail, not the SHA round count.

Repository snapshot: `F:\TheOnePiece\workspace_backup\p-is-np-enhanced` (all branches currently share the same `deadman/` snapshot).  
Working solver package: `deadman/sword_of_origin/`.

---

## 1. Read this first

1. `deadman/sword_of_origin/README.md` — solver layers and API.
2. `deadman/sword_of_origin/streaming.py` — full RFC6979/ECDSA streaming builder/solver (`stream_solve_signed`, `StreamingSword`).
3. `deadman/sword_of_origin/sword_of_origin.py` — consolidated exact solver.
4. `deadman/sword_of_origin/test_sword_of_origin.py` — current regression suite.
5. `deadman/lab/rfc6979lab/circuit.py` — ECDSA/RFC6979 circuit builder, including the tail.
6. `deadman/lab/rfc6979lab/corpus.py` — planted instance generator.
7. `deadman/lab/rfc6979lab/sha256_cnf.py` — SHA-256 CNF builder.
8. `deadman/CANONICAL-STATE.md` and `deadman/HANDOFF-LOCAL-ABYSS1-20261227.md` — prior project state and old lane context. Do not confuse the old `recover_d`/BDD runs with the new `sword_of_origin` exact CNF pipeline.

`rfc9697` in the task request means **RFC6979**.

---

## 2. What is already implemented

`deadman/sword_of_origin/` is the consolidated descendant of `lucky_seven_ground_up`:

- exact Davis–Putnam elimination with model lifting;
- RUP/width-3 cleanup;
- full subsumption, self-subsuming resolution, unit propagation, binary-SCC equivalence substitution, BCE with reconstruction;
- XOR/counting/pure/local recovery, bounded ANF/gate lift, linear forcing;
- direct compact OR/MUX/MAJ/FA encodings with constant folding;
- gate-aware elimination for `and`, `xor`, `or`, `mux`, `maj`;
- lazy variable introduction for the streaming front end: each unseen variable is introduced as exactly one residual-prefix step, and a clause waits until all of its unseen variables have been introduced.

### Streaming architecture

`streaming.stream_solve_signed(...)` is the entry point for the full signed RFC6979/ECDSA circuit. It does two deterministic passes:

1. `CountingCNF` runs `build_signed(...)` and records only each variable's last clause index.
2. `StreamingCNF` runs the same deterministic build and feeds clauses directly into `StreamingSword`.

During pass 2:

- the residual contains only the live boundary of variables whose last use has not passed;
- variables enter the boundary one at a time as clauses introduce them (`residual_steps` counts these introductions);
- variables are eliminated when their last use has passed and their gate dependencies allow it;
- gates are substituted into their uses with `_gate_eliminate`, retaining model reconstruction in `history`;
- cleanup/assignments/gate users and deferred source variables are handled inside `StreamingSword`.

Useful returned values from `stream_solve_signed`:

```python
d_value, model, inst, solver = stream_solve_signed(...)
```

- `d_value`: integer derived from the `d_lits` in `inst` when `model` is not `None`;
- `model`: full lifted assignment (all variables), or `None`;
- `inst`: the second build's returned metadata (contains `d_lits`, etc.);
- `solver`: live `StreamingSword` instance with metrics:
  `solver.clause_index`, `len(solver.clauses)`, `len(solver.boundary)`,
  `solver.residual_steps`, `solver.max_boundary`,
  `solver.max_step_new`, `solver.relaxed_steps`,
  `solver.cleanup_events`, `solver.max_active_clauses`.

`streaming.py` patches the builder to use the compact gate encodings:
- `_ch` -> direct `MUX`
- `_maj` -> direct `MAJ`
- `add_tail` -> direct bitwise equality clauses for the tail

Do not remove those patches without re-measuring circuit size.

### Validation already passing

`python -B deadman/sword_of_origin/test_sword_of_origin.py` passes:

- 500 random small CNFs against brute force;
- unique-model, parity, regular obstruction, `G_k`, `F_n`;
- PHP(3,2), PHP(4,3), PHP(5,4) and relaxed PHP(5,4);
- binary-equivalence families;
- XOR 28/32 counterexamples: root UNSAT with 49/56 verified XOR groups.

Synthetic random circuits built with OR/MUX/MAJ also passed model-lifting checks after the direct-gate/constant-folding changes. The solver's exactness comes from model lifting + verification against the raw input; keep that invariant.

---

## 3. Full-round experiment status

Planted instance used for timing/size measurements:

```python
meta, public, truth = corpus.make(
    seed=0,
    m=1,
    mask_bits=0,
    grind=False,
    low_s=True,
    core="rfc6979",
    rounds=ROUNDS,
)
```

`m=1` is the minimal full signed instance; `m=2` is useful as an overdetermined cross-check because two signatures share the same `d`.

### Circuit sizes after compact gates/constant folding

Measured by the counting pass for `m=1`:

| SHA rounds | vars | clauses |
|---:|---:|---:|
| 0 | 245,637 | 1,142,264 |
| 1 | 337,418 | 1,595,960 |
| 2 | 364,932 | 1,679,921 |
| 4 | 412,178 | 1,892,860 |
| 8 | 472,097 | 2,160,153 |

The tail is large enough that even `rounds=0` already has over a million clauses. The full target is `rounds=64`; do **not** mistake an `r=0` result for full-round key recovery.

### Streaming attempts observed so far

Snapshots from 25-second attempts before any full solve completed:

| rounds | state at timeout |
|---:|---|
| 0 | `idx=455`, active `111,402`, boundary `72`, `maxnew=47,304` |
| 1 | `idx=252`, active `86,567`, boundary `23`, `maxnew=63,932` |
| 2 | `idx=361`, active `163,406`, boundary `61`, `maxnew=10,934` |
| 4 | `idx=341`, active `25,415`, boundary `57`, `maxnew=57,878` |

No `d_value` or model was obtained from these runs. The main observation is that each attempt reaches an early tail region and experiences a large fill-in spike; this is independent of the SHA round count.

---

## 4. Current bottleneck diagnosis

The hard region is the **tail**, not SHA-256 rounds:

- `fast_add_tail` introduces the quotient witness `q` (258 fresh variables) and builds `q * n` together with the affine tail;
- `q` and other source/witness variables are free inputs to many gates, so generic DP elimination creates a large number of resolvents when they are eliminated before their consumer gates;
- gate-aware elimination helps output gates, but a gate definition becomes stale when one of its inputs is eliminated/assigned (`_invalidate_dependents` / `_release_gate`);
- source variables currently use a `gate_users`/`blocked_vars` policy to defer elimination while used by a gate, but fill-in still occurs once downstream gates are invalidated or when the remaining source variables are finally eliminated;
- repeated cleanup at large active sizes is also expensive; the cleanup trigger/threshold has been tuned once, but large spikes still dominate wall time.

A previous variant using `gate_pending` to block every input until all consuming gates were removed caused a near-total elimination stall; that was replaced by `gate_users` invalidation plus source deferral. Do not simply re-enable the old all-input gate-pending block without checking the dependency chain.

Relevant source locations in `deadman/sword_of_origin/streaming.py`:

- `MinimalGates` — direct OR/MUX/MAJ/FA encodings and constant folding;
- `StreamingCNF.AND` / `XOR` — registers `and`/`xor` gate definitions;
- `StreamingSword.register_gate` / `_release_gate` / `_invalidate_dependents` — gate users and definitions;
- `StreamingSword._gate_eliminate` — gate-functional substitution;
- `StreamingSword._introduce_variable` / `add_clause` — lazy boundary introduction and prefix ladder;
- `StreamingSword._flush_ready` — ready/deferred variable selection and elimination order;
- `StreamingSword._cleanup_active` / `_fast_subsumption` — cleanup;
- `fast_add_tail` in `stream_solve_signed` — tail construction and equality constraints.

---

## 5. Next steps (in order)

### Step 1 — Establish a reproducible full-pipeline baseline

Run from `deadman/sword_of_origin/` with `python -B`; import `streaming` before importing `rfc6979lab` so its path setup runs.

```python
import time
import streaming
from rfc6979lab import corpus

ROUNDS = 0  # then 1, 2, 4, ...; full target is 64
meta, public, truth = corpus.make(
    seed=0, m=1, mask_bits=0, grind=False, low_s=True,
    core="rfc6979", rounds=ROUNDS,
)
t0 = time.time()
d, model, inst, solver = streaming.stream_solve_signed(
    meta, public, truth, core="rfc6979", rounds=ROUNDS,
)
print("sat", model is not None, "time", time.time() - t0)
print("idx", solver.clause_index, "active", len(solver.clauses),
      "bnd", len(solver.boundary), "steps", solver.residual_steps,
      "maxb", solver.max_boundary, "maxnew", solver.max_step_new,
      "relax", solver.relaxed_steps, "cleanups", solver.cleanup_events)
```

Add a periodic monitor that prints `clause_index`, active clauses, boundary, and `max_step_new`; do not rely on a silent long run.

For a planted instance, verify:
- `model is not None`;
- `d == int(meta["d"])` (use `from rfc6979lab.circuit import as_int` if needed);
- the lifted model satisfies the raw circuit clauses;
- `solver.finish()` assertions (no residual clauses, no boundary variables, clause count match) pass.

### Step 2 — Instrument the fill-in spike

Wrap `StreamingSword._eliminate` to print/log whenever active clauses grow by more than a threshold or active count crosses milestones:

- variable id;
- whether it has a gate (`kind`) or is a source/witness variable;
- positive/negative occurrence counts;
- active count before/after;
- boundary size and clause index.

Run `rounds=0` first. Identify the exact variable(s) causing the first large spike. Compare with the construction order in `fast_add_tail`; determine whether the spiking variables are `q` witness bits, multiplier gate outputs, or carry/adder nodes.

### Step 3 — Fix the tail representation/order before chasing SHA rounds

Concrete candidate fixes, cheapest first:

1. **Preserve gate definitions longer / inline gate outputs during streaming.**
   For a gate whose definition clauses have arrived and whose inputs are still in the boundary, substitute the gate output by its functional expansion directly at clause-add time and avoid keeping both the gate definition and output variable in the residual. This is the natural extension of `_gate_eliminate`; it prevents generic resolution on source/witness bits from creating multiplier fill-in.

2. **Keep source/witness variables (`q`, `d`, public inputs) out of generic elimination until their consuming gates are gone.**
   Track source variables explicitly rather than only relying on `gate_users`; test on `rounds=0` and inspect whether the deferral chain deadlocks or merely shifts the spike. Do not blindly block all gate inputs.

3. **Tail-only/bit-width reduction experiment.**
   Build a smaller tail or reduce the width of the quotient/multiplier witness to see how active/boundary scale. Use this to choose between gate-inlining, deferred source elimination, and symbolic representation before spending time on full 524-bit runs.

4. **Replace CNF resolution for XOR/adder/carry regions with an affine/ANF residual** if gate inlining is insufficient. The tail is affine/arithmetic; generic DP on its CNF is the source of the observed blow-up. This is the larger architectural lever.

5. **Elimination-order tuning.**
   Current `_flush_ready` selects by `pos_count * neg_count` over ready variables, with `ready_batch=64`, source deferral, cleanup triggers, and adaptive thresholds. Try:
   - `ready_batch=1` vs 64;
   - deferring source variables with different rules;
   - min-fill/min-degree over the ready set;
   - avoiding cleanup while a single step is producing many resolvents unless active is genuinely large.

Do not change exact cleanup rules in a way that loses soundness or lifting; re-run `test_sword_of_origin.py` after every solver change, and add synthetic gate tests for OR/MUX/MAJ.

### Step 4 — Scale rounds only after the tail behaves

Once `rounds=0` and `rounds=1` complete, run the ladder:

```
rounds = 0, 1, 2, 4, 8, 16, 32, 64
```

For each round record:

- vars/clauses (counting pass);
- total wall time;
- final `clause_index`;
- max active clauses;
- max boundary;
- max step new clauses;
- relaxed steps;
- cleanup count;
- whether `d` equals planted `d`;
- whether the lifted model satisfies the raw clauses.

Then run `m=2` at the first working round count (and at 64 if reached) as an overdetermination/verification check. Keep `grind=False`, `low_s=True` for the known canonical signer convention unless testing a deliberate variant.

### Step 5 — Treat full-round `d` as a success only with all gates

A full-round success must satisfy simultaneously:

1. `stream_solve_signed(..., rounds=64)` returns a non-`None` model;
2. extracted `d_value == planted d`;
3. `d_value` passes the existing ECDSA/RFC6979 gates (`gate1` convention check and `d*G == Q` check where applicable);
4. the returned model verifies against the original clauses via the solver's lifting/verify path;
5. no assertions in `finish()` are bypassed.

Until then, report the honest status: exact streaming solver implemented and tested; full-round planted recovery still blocked by tail fill-in; no claim of a practical break or of P=NP from this work alone.

---

## 6. Known caveats

- **`rounds` is a SHA read cutoff, not a difficulty dial.** `rounds=0` still has the full tail and remains large; an `r=0` completion is useful only as a pipeline milestone, not a full-round result.
- **Do not treat `>7N` as UNSAT.** In the exact solver, only empty clauses, exact contradictions, or entailed assignments return UNSAT; `relaxed_steps`/`>7N` are accounting/cleanup triggers, not proofs.
- **Lazy variable introduction:** in `StreamingSword`, `register_variable` is intentionally a no-op; variables enter the boundary only through `_introduce_variable`. A clause's unseen variables are introduced one per residual step before the clause is added. Keep this invariant if editing `add_clause`.
- **Model lifting:** every elimination path that removes a variable must leave enough reconstruction history for `finish()` to lift a full model. Gate, XOR, SCC, BCE, and generic elimination all depend on this.
- **Use `python -B`** (and keep `sys.dont_write_bytecode = True`) to avoid writing bytecode into the snapshot.
- **No GPU path is currently wired into `StreamingSword`.** This is a pure-Python exact CPU solver; use the RunPod instance for wall-clock runs/monitoring, not a CUDA assumption.
- **Import order:** run from `deadman/sword_of_origin` (or add it to `sys.path`), import `streaming` first, then `rfc6979lab.*`.

---

## 7. One-line status

`sword_of_origin` + `streaming.py` are correct and tested; full-round RFC6979/ECDSA `d` derivation is still open, with the immediate target being elimination width/fill-in in `fast_add_tail`'s quotient/multiplier tail before scaling SHA rounds to 64.
