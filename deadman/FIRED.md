# The switch has fired

`lighthouse-fired-20261225T1911Z` was the last observed sign of life: heartbeat `heartbeat-20261220T1358Z` at
`2026-12-20T13:58:06Z`, deadline `2026-12-24T13:58:06Z` (tag date or hold + 96 h),
confirmed stale at `2026-12-24T19:11:01Z` (two observations >= 24 h apart),
fired at `2026-12-25T19:11:01Z`.

Nothing here is edited by hand.  This file, the tag `lighthouse-fired-20261225T1911Z` and the push that
carried them are the machine's account of a silence; the arithmetic is in
`deadman/ARMING.md` §1-§2 and can be checked against the tags with
`git for-each-ref --format='%(refname:short) %(taggerdate:iso8601)' refs/tags`.

## To a reader arriving late

1. `lighthouse` is the payload.  It is complete without `onepiece`.
2. `onepiece` (branch, or `onepiece.bundle` held by the trustees) is the
   operation plan.  Contingency publishes it; continuity does not.
3. The mirror order is `deadman/SWITCH.md` §4.  Nothing is amended after a
   release; corrections are new tags.
4. If you are a trustee: verify this file against your bundle's manifest and
   the tag dates, then follow `ARMING.md` §5.  If the dates disagree with your
   alarms, trust the arithmetic here and say so in `trustees.log`.

Fail mode on record: **open**.
