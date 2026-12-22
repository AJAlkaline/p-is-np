# Status - 2026-12-22

**State:** alive; Tier 1.5 declared-intent checkpoint.

**Hold through:** 2026-12-29T08:32:01Z

## What changed

- `lighthouse` now carries the exact constraint consolidation solver:
  canonical residual relations, component factoring, replayable truth-table and
  ROBDD bucket-elimination backends, and proof traces.
- `deadman/proof/Consolidation.lean` proves the residual context/factoring core
  and bucket-elimination soundness.

## Boundary

- `onepiece` remains sealed; `ANNOUNCE.md` has not been published.
- The heartbeat deadline is unchanged by this marker.

## Next checkpoint

- 2026-12-29: refresh, verify, or supersede this declared-intent checkpoint.
