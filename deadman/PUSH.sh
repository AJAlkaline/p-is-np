#!/bin/sh
# Release procedure.  Usage:  sh PUSH.sh [continuity|contingency]
# Requires: a clean worktree on branch `lighthouse`, and the tag to exist.
set -eu

RELEASE="${1:-continuity}"
BRANCH="lighthouse"
TAG="lighthouse-2026-12-10"
REMOTE="${REMOTE:-origin}"

echo "== release: $RELEASE =="
echo "== branch : $BRANCH"
echo "== tag    : $TAG"

# 0. sanity: checksums must verify before anything leaves the machine
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c MANIFEST.sha256
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 -c MANIFEST.sha256
else
  echo "no sha256 tool: refusing to release" >&2; exit 1
fi

# 1. the branch (inert until this point)
git push "$REMOTE" "$BRANCH"

# 2. the tag (immutable pointer to the exact tree)
git push "$REMOTE" "$TAG"

# 3. heartbeat history, so the tag cadence is visible as evidence
git push "$REMOTE" --tags

cat <<'MSG'

Pushed.  Now, in this order, and without editing anything:

  1. mirror branch+tag to the second host ...................... SWITCH.md §5
  2. ipfs add -r deadman ; record the CID in the release note ... SWITCH.md §5
  3. archive.org item: upload bundle + patch .................. SWITCH.md §5
  4. post ANNOUNCE.md verbatim to the announcement channel ..... ANNOUNCE.md
  5. append date/tag/hashes to SWITCH.md §9 as a NEW commit

If this was `contingency`: notify the trustees that the seal is open,
and publish trustees.log with their acknowledgements.  Do not amend.
MSG

if [ "$RELEASE" = "contingency" ]; then
  echo
  echo "contingency artefacts expected beside this tree:"
  for f in statement/onepiece.md onepiece/seal.sha256; do
    [ -e "$f" ] && echo "  ok   $f" || echo "  MISS $f"
  done
fi
