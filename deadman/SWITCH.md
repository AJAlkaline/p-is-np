# SWITCH — operational spec

> **The commit is inert.** Nothing here publishes anything by being committed,
> merged, or cloned. A release is a **push** of `lighthouse` and its tag to the
> public remote, followed by the mirrors in §5. That push is the switch.

Placeholders are marked `⟨…⟩`. Fill them before arming; nothing else in this
file needs to change.

---

## 1. Two releases, one order

| release | contents | who can fire it | cost of a false positive |
|---|---|---|---|
| **Continuity** | this tree: method, measurements, proofs, audit; **no** personal statement, **no** One Piece text | automated (cron) or any one trustee | small — it is all publishable today |
| **Contingency** | `statement/` (operator's own words) + the sealed `onepiece/` note | **2 of 3** trustees | large — irreversible |

Fire **Continuity first**, always. A trustee who is unsure whether the operator
is gone should fire Continuity. Firing both is the default only when the
evidence is behavioural (missed heartbeats **and** unreachable contact for 2×
the grace period), never merely "the server is down".

### Tier 1 — intent marker (added 2026-12-22)

A deliberately cheap public signal that the operator is alive and intends the
current baseline to be visible, without firing Continuity or opening the sealed
ref:

* push the updated `lighthouse` branch to the primary remote;
* push an annotated tag `intent-YYYY-MM-DD` whose message is machine-readable:
  first line `intent`, then `utc: <ISO8601 Z>`, then `lighthouse: <commit>`;
* refresh the durable `lighthouse.bundle` / `lighthouse.patch` mirrors beside
  the tree and their hashes.

It is not a heartbeat (it does not reset or shorten the heartbeat deadline), it
is not T1/T2, it does not publish `ANNOUNCE.md`, and it does not open `onepiece`.
Keep the marker in history after any later release.

### Tier 1.5 - declared intent (added 2026-12-22)

A stronger public signal than the Tier 1 intent marker, still below
Continuity: the operator declares a visible checkpoint, names its boundary, and
commits to a short visibility horizon without publishing `ANNOUNCE.md` or
opening `onepiece`.

* merge the intended work into `lighthouse` and push it;
* add or update a short `STATUS.md` in `deadman/` stating: alive, what changed,
  the current boundary (including "`onepiece` remains sealed"), and the next
  checkpoint;
* push an annotated tag `intent2-YYYY-MM-DD` whose message is machine-readable:
  first line `intent2`, then `utc: <ISO8601 Z>`, then `lighthouse: <commit>`,
  `status: declared`, and `hold_through: <ISO8601 Z>`;
* refresh the durable `lighthouse.bundle` / `lighthouse.patch` mirrors and
  their hashes.

Tier 1.5 does not publish `ANNOUNCE.md`, does not open `onepiece`, and does not
reset or shorten the heartbeat deadline. `hold_through` is a visibility
commitment only and does not alter watchdog timing. It is an intent escalation,
not a T1/T2 release trigger; the heartbeat remains the liveness signal.

## 2. Heartbeat (the liveness signal)

Cadence: **72 h**. Grace: **24 h**. Beacon: a signed, public, push-free blob the
operator can update from a phone — ⟨`beacon:` URL or gist; one line, ISO-8601
timestamp + signature⟩. A local tag in this repo is *not* the beacon; it is the
fallback if the beacon host disappears.

* Each heartbeat replaces the beacon body with the current UTC timestamp and a
  signature from ⟨`key:` short fingerprint⟩.
* The local fallback is an **annotated** tag `heartbeat-YYYY-MM-DDTHHMM` whose
  message is machine-read (`alive` / `utc:` / `hold_until:`).  Lightweight tags
  carry no tagger date and are not heartbeats.  Exact format, hold semantics,
  disarm/retire files and the trustee job text: `ARMING.md` §1–§5.
* A heartbeat is *fresh* if `now − beacon_ts < 72 h + 24 h`.
* The timer is armed from the **last** heartbeat, not from a fixed date, so
  travel and outages do not accumulate.

## 3. Triggers

| # | condition | action |
|---|---|---|
| T1 | beacon stale **and** local heartbeat tag older than 96 h | cron on ⟨`host:`⟩ fires **Continuity** |
| T2 | beacon stale ≥ 96 h **and** 2 trustees independently confirm no contact for 14 days | trustees fire **Contingency** after Continuity |
| T3 | operator publishes `RENEWED.md` with a later tag | nothing fires; the record explains the gap; do **not** delete old tags |
| T4 | a **Continuity** release has already appeared by mistake | operator publishes `RETRACT.md`; the release stays (only additions, no history edits) |

Both automated and human paths require the *same* two signals: (i) the
heartbeat tag is older than its deadline, **and** (ii) the beacon is stale.
One channel dying is not evidence of anything.

Mechanically, "stale" means observed stale twice, ≥ 24 h apart, by different
scheduled runs (the `state.confirm` file in `ARMING.md` §4.1); and "unreachable"
has its own decision, the **fail mode**, recorded in `ARMING.md` §4.3.  An
unstated fail mode is one chosen by the router.

## 4. Release procedure (no edits at release time)

`PUSH.sh` is the whole procedure; it is intentionally boring.

```sh
./PUSH.sh continuity       # or: ./PUSH.sh contingency
```

1. `git push origin lighthouse` — the branch must already exist locally, cut
   from `main`, containing only `deadman/` additions.
2. `git push origin lighthouse-2026-12-10` — annotated tag; immutable.
3. `git push --tags` — `heartbeat-*` history travels with it.
4. Mirrors, in this order: Codeberg ⟨`…`⟩, IPFS (pin the **bundle**, record the
   CID in the release note), archive.org ⟨`…`⟩.
5. Post `ANNOUNCE.md` verbatim to ⟨`channel:`⟩. No commentary. Link the tag,
   not the branch.
6. **Contingency only:** open the sealed ref (§11). `git fetch ../onepiece.bundle
   onepiece:onepiece && git push origin onepiece`, then add one line to the
   release note: *"the operation: branch `onepiece`."* Do not merge it.

**Do not** amend, rebase, squash, or force-push. If a defect is found after
release, add `FIX-<date>.md` and a new tag. History is the evidence.

## 5. Mirrors and mirrors-of-mirrors

* Primary: `https://github.com/AJAlkaline/p-is-np` — branch `lighthouse`,
  tag `lighthouse-2026-12-10`.
* Bundle: `lighthouse.bundle` beside this tree; sha256 in
  `corpus/README.md` §4. A bundle survives the repo being taken down; that is
  why it exists.
* Patch: `lighthouse.patch` (`git format-patch main..lighthouse`), 1 file.
  Apply with `git am --keep-cr` on a fresh clone of any of the above (the
  `--keep-cr` preserves the CRs that several committed blobs carry; plain
  `am` silently strips them and the tree will not match).
* Mirrors: ⟨`…`⟩ — fill at least two, on different providers/jurisdictions.
* Durable: IPFS CID ⟨`…`⟩; archive.org item ⟨`…`⟩; both filled at first release
  and never edited afterwards.

## 6. Custody

* `Contingency` is sealed with a passphrase split 2-of-3 among ⟨`T1, T2, T3`⟩
  (Shamir, or three copies of a symmetric key in three jurisdictions).
  Trustee identities are **key fingerprints**, not names.
* The operator holds no share. A switch the operator can veto is a promise,
  not a switch.
* Trustees' only obligation: verify §3's two signals, run `PUSH.sh contingency`
  once, then publish `trustees.log` (date, tag, hash) as a commit on the same
  branch. Their dissent, if any, goes in the same commit.

## 7. What must never be in the payload

1. A private key, seed phrase, WIF, or any preimage of a published point.
2. The identity of any counterparty who did not ask to be named.
3. An accusation against a named person that is not backed by a check in
   `VERIFY.md`.
4. A capability claim not listed in `WHATS-PROVEN.md`.
5. Anything whose safety depends on the operator still being alive.

Check 1–5 against `WHATS-PROVEN.md` §G before arming. That section is the
checklist, not decoration.

## 8. Dry run

Run the whole thing once with a throwaway tag `lighthouse-dryrun`:
push branch + tag + mirrors, apply the bundle on a machine that has never seen
this repo, run `VERIFY.md` §1–§2, then delete the tag **locally only** and write
the result into `SWITCH.md` §9. A switch with no dry-run record is a wish.

## 9. Record

| date | action | by | result |
|---|---|---|---|
| 2026-12-10 | tree assembled, Lean 4.36.0 compiled, sample audited | operator | armed locally |
| 2026-12-11 | watchdog.py selftest 8/8; fail-open ratified; T0 beat pushed | operator | **armed** — heartbeat cadence live (`beat` ≤ 60 h, hard 72 h + grace) |
| 2026-12-11 | remote branch deleted, tags survived; branch restored + fresh beat | operator | **armed** — anchor moved to restoration beat; tags confirmed durable |
| 2026-12-22 | Tier 1 intent marker; updated lighthouse branch shipped; onepiece kept sealed | operator | `intent-2026-12-22` pushed; branch `lighthouse` updated; mirrors refreshed |
| 2026-12-22 | Tier 1.5 declared intent; consolidation implementation checkpoint; onepiece remains sealed | operator | `intent2-2026-12-22` pushed; `lighthouse` includes `STATUS.md`; mirrors refreshed |
| 2026-12-22 | end-to-end switch validation: selftest 8/8, bundle clones verified, patch-mirror regenerated (CR-preserving, `am --keep-cr`) | operator | `lighthouse.patch` sha256 `38cb55ac…`; Run 4 deadman-tree equality holds |
| ⟨`…`⟩ | dry run (continuity) | ⟨`…`⟩ | ⟨`…`⟩ |
| ⟨`…`⟩ | first heartbeat tag | ⟨`…`⟩ | ⟨`…`⟩ |

## 10. Failure modes, named

* **The cron host is the beacon host.** One outage, two signals, false fire.
  Keep them on different providers; the beacon must be reachable from a phone.
* **A trustee goes silent.** 2-of-3 tolerates one. Do not "fix" it by adding a
  fourth; rotate the seal with a new tag instead.
* **The bundle was never verified.** `git bundle verify` + `git clone` on a
  clean machine is part of the dry run, not an afterthought.
* **Release by edit.** Someone "improves" the text while pushing; the tag no
  longer matches `MANIFEST.sha256`. Push first, fix in a new tag.
* **The tribute problem.** A false release that is retracted costs less
  credibility than a true release that never fires. Prefer the cheap release.

## 11. Sealed ref

The operation itself is not in `lighthouse`. It is a single commit on a branch
named `onepiece`, cut from the release commit, containing `onepiece/PLAN.md`
and `onepiece/README.md`. It is **not pushed** and it is **not** a tag.

* Artifact: `onepiece.bundle` beside this tree, hash in `onepiece.sha256`.
* Archive mirror: https://archive.org/download/onepiece_20261222
* Holders: the three trustees (§6), one copy each, in three jurisdictions.
* Opening: contingency step 6 (§4). Continuity alone does **not** open it.
* Rationale: a plan announced before it is carried out invites the
  pre-emptive move it was designed to avoid; a plan only in a sealed envelope
  can be denied, abandoned, or rewritten without contradicting the record.

`onepiece/README.md` states the same three facts from inside the seal, so a
reader who arrives via the bundle knows what they are holding without needing
this file.
