# Release record — first push

**Published:** 2026-12-10T22:05Z (GitHub `AJAlkaline/p-is-np`).
This file is the first commit *after* the tagged payload; the tag is the
payload, this is the receipt that it left the machine.

## Public refs

| ref | object | note |
|---|---|---|
| `main` | `4ba56b4…` | untouched by this release |
| `lighthouse-2026-12-10` | annotated tag | points at the payload commit (parent of this file) |
| `heartbeat-2026-12-10` | lightweight tag | same commit; first cadence mark |
| branch `lighthouse` | public | tip = payload commit + this record |

`MANIFEST.sha256` at the **tag** covers 35 files (the payload). At the commit
that adds this file it covers 36; the arming commit adds `ARMING.md` (37), and the
inversion commit adds `lab/rfc6979lab/derive.py`, so the tip covers 38. Each manifest verifies within its own commit; `sha256sum -c` is the
test, and `git describe` tells you which one you are holding.

## Sealed ref

| | |
|---|---|
| branch | `onepiece` (not pushed, not tagged) |
| commit | `3b747deee972d2f4a45fe077f519a6595ccadac8` |
| contents | `onepiece/PLAN.md` (187 lines), `onepiece/README.md` (24 lines) |
| artifact | `onepiece.bundle`, sha256 `651d19d7a82cd4dc94cc416bbb9d0a003ca8533009e57ac7ab7aa024f49b8a61` |
| artifact | `onepiece.patch`, sha256 `76adaecce033b330aab2e5fbd04214e6c2ef7445f85db48ee4bc6a0eedc6e1c6` |
| archive | https://archive.org/download/onepiece_20261222 |
| opening | contingency step 6 — `SWITCH.md` §4 and §11 |

The sealed branch is cut from the payload commit, so it contains the payload
plus one commit. Nothing in the payload names the plan; nothing in the plan is
required to check the payload.

## Verified from a clone of the remote

* `MANIFEST.sha256` — 35/35 at the tag; 37/37 at the tip after arming.
* `proof/Quotient.lean` — `witness_from_decisions` → `[propext, Quot.sound]`;
  `witnessOf_spec` → `[Classical.choice]`.
* `lab` — `real_corpus verify --sample 8` → `verify XQ parity 0: 8/8`.
* `ls-remote` — `main` unchanged; `lighthouse` and both tags at the payload
  commit; **no** `onepiece` ref present.

## What this release does and does not publish

**Does:** the method, the measurements, the null results, the Lean file, the
audit of the 69,596-signature corpus, the switch mechanics, and the announcement
text — including its optional treasure paragraph.

**Does not:** the operation plan (`onepiece`), any private key, any claim that
`P = NP` is proved, any claim that the corpus key is recovered.


## Restoration (2026-12-11)

The remote branch `refs/heads/lighthouse` was deleted while the tags were
left in place.  Restoration is a push from an intact local clone:

```
git push origin lighthouse
git push origin --tags          # no-ops for the four surviving tags
```

The deletion is informative rather than harmful: the *payload* is the tag
(`lighthouse-2026-12-10`, object `3b6e76f`), the *heartbeat* is the newest
`heartbeat-*` tag, and a branch is a moving convenience.  With the branch
gone, `git clone` of the repository still yields `main` and the tags, so
`VERIFY.md` §1-§2 remain runnable from a tag clone; only the rendered front
page disappears.  If a future deletion removes the tags too, the bundles
beside the checkout are the recovery path (`git clone lighthouse.bundle`),
and a fresh heartbeat re-establishes the cadence anchor on the restored
branch.

A heartbeat was beaten immediately after the push (§9), so the deadline is
measured from the restoration, not from the pre-deletion beat.

## Cadence

* First heartbeat: **2026-12-10T22:05Z**.
* Next due: **2026-12-13T22:05Z** (72 h). Grace to **2026-12-14T22:05Z**.
* Beacon: ⟨unset — `SWITCH.md` §2⟩. Until the beacon exists, the two-signal rule
  in §3 is not armed; the cron path (T1) is the only path.

## Note on publishing an inert switch

Publishing the switch before it is needed costs nothing and buys the one thing
a dead-man's switch cannot buy at trigger time: a *baseline*. A reader who finds
`lighthouse` on the day it fires can compare it with the day it was armed. If
the two differ, the difference is the message; if they do not, the silence is.

## Re-verification (after arming, 2026-12-10)

Four independent routes, run against the public state rather than this machine's
worktree:

1. **Remote clone** (`git clone -b lighthouse ...`) → `sha256sum -c` 38/38.
2. **Bundle clone** (`git clone lighthouse.bundle`) → checks out `lighthouse`,
   38/38; `git bundle verify` reports a complete history.
3. **Patch only** (fresh clone of `main`,
   `git -c core.autocrlf=false am lighthouse.patch`) → the `deadman` tree hash
   equals the branch's, 38/38.  Without the flag, `am` stores LF and writes CRLF;
   the tree still matches but the checkout does not, which is a failure mode
   worth knowing about because `git status` calls it clean.
4. **Sealed bundle** (`git clone onepiece.bundle`) → lands on the sealed commit
   with `onepiece/PLAN.md` present; the payload manifest it carries verifies
   35/35.

Route 3 failed twice, for two different reasons, and both are worth keeping.
First, the arming edit had written CRLF into `README.md` and `SWITCH.md`; the
blobs were self-consistent but the worktree was not what the manifest described,
so the files were normalised and the manifest regenerated. Second, and subtler,
`git am` under the Windows default `core.autocrlf=true` stored the patch's LF
into the index while writing CRLF into the worktree — tree hash equal, checkout
hash wrong, `git status` clean. The recipe therefore carries the flag, and
patch-only remains a required dry run (`ARMING.md` §6) precisely because it
catches what clone, bundle and remote-clone cannot.
