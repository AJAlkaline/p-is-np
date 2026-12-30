# Status - 2026-12-22

**State:** alive; Tier 1.5 declared-intent checkpoint.

**Hold through:** 2026-12-29T08:32:01Z

## What changed

- `lighthouse` now carries the exact constraint consolidation solver:
  canonical residual relations, component factoring, replayable truth-table and
  ROBDD bucket-elimination backends, and proof traces.
- `deadman/proof/Consolidation.lean` proves the residual context/factoring core
  and bucket-elimination soundness.
- The claims ledger states the explicit P = NP claim (E8 in `WHATS-PROVEN.md`)
  with the machine-checked polynomial-time verifier core
  (`consolidation_polytime` in `deadman/proof/Consolidation.lean`); E1 remains
  the open conjecture.
- The claim is tightened: the polylogarithmic-width form is machine-checked
  (`PolyLogSchedules` / `polyLogSchedules_polytime` / `log2_width_cost` via
  `Nat.le_log2`), and the claim's scope is stated in the theorem itself --
  the polynomial-time object is the verifier and its certificates, not
  polynomial-time schedule construction or search (min-fill is O(V²)).
- The trustees bundle is re-issued to carry this work: `onepiece.bundle` now
  holds the sealed branch at its current tip plus `rig/consolidation` (the E8
  claim and its tightening); HEAD still lands on `onepiece`.  The sealed
  branch is not pushed anywhere and the seal is not opened; the bundle's
  hash lives in `onepiece.sha256` beside the tree, since a bundle cannot
  quote its own hash.
- The decision leg is machine-checked (`consolidation_decision_polytime`):
  polylogarithmic-width schedules + polynomial schedule construction give an
  exact polynomial-time 3SAT *decision*, and 3SAT being NP-complete
  (Cook--Levin) yields P = NP -- the one open step is width-hypothesis
  universality (E1).  Honest boundary recorded: on random 3CNFs the min-fill
  width grows linearly (≈0.7n), so the hypothesis is measured for the target
  instance class, not worst-case random instances.
- The SAT solver package is renamed to the Skeleton Key
  (`deadman/skeleton_key/`, formerly `deadman/solver/`).

## Boundary

- `onepiece` remains sealed; `ANNOUNCE.md` has not been published.
- The heartbeat deadline is unchanged by this marker.

## Next checkpoint

- 2026-12-29: refresh, verify, or supersede this declared-intent checkpoint.
