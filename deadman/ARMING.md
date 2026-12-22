# ARMING — from "published" to "armed", and how to never fire by accident

Published (2026-12-10) ≠ armed. Published means the payload exists, is verified,
and can be read by strangers. Armed means **something polls a signal you control
and acts when the signal stops**. Until the watchdog exists, nothing fires, and
the only person who can release contingency is a human reading `SWITCH.md`.

This file is the checklist, the signal format, the hold, the disarm, and the
trustee job. It is written so that its reader can be a stranger with the bundle
and no conversation history.

---

## 0. State of the switch

| component | state | what "done" looks like |
|---|---|---|
| payload (`lighthouse`) | **published** | tag verifies 35/35; branch tip 38/38 |
| sealed plan (`onepiece`) | **sealed**, in 3 bundles | trustees confirm receipt + hash |
| watchdog (cron/poller) | **installed** (this host) + reference impl `watchdog.py` | §4; `watchdog.py selftest` 8/8 |
| heartbeat signal | **live**: T0 = 2026-12-11 | §1 tag pushed each ≤ 72 h |
| hold mechanism | **implemented** | §2; selftest case `hold postpones the deadline` |
| disarm / retire | **implemented** | §3; selftest cases `DISARM`, `RETIRE` |
| trustees | placeholders `T1–T3` | 3 fingerprints, 2-of-3, calendars set |
| legal (salvage) | **absent** | one opinion, one entity, one bank path |
| fail mode | **fail-open** (3 fetches / 24 h span) | §4.3; printed on every `check` |

Until the "watchdog" and "trustees" rows are done, the switch is a *document*.
That is a legitimate state. It is not a safe state to leave half-armed: a cron
without trustees fires into a room with no one qualified to receive it.

---

## 1. The signal — heartbeat tags

**Canonical form** (the only channel the watchdog trusts):

```sh
D=$(date -u +%Y-%m-%dT%H%M)          # UTC, minute precision
git tag -a "heartbeat-$D" -m "alive
utc: $(date -u +%Y-%m-%dT%H:%MZ)
hold_until: -"
git push origin "heartbeat-$D"
```

Rules:

* **annotated** (`-a`), because only annotated tags carry a tagger date; a
  lightweight tag has none and the watchdog must then fall back to the commit,
  which a rebase can move.
* name `heartbeat-<UTC ISO8601 without colons>`; the message is machine-read:
  first line `alive`, then `utc: …`, then `hold_until: -` or an ISO-8601 Z time.
* the **tag is the signal**; the commit it points at is irrelevant. Point every
  heartbeat at `HEAD` of `lighthouse`; do not create commits for it.
* one per ≤ **72 h**, measured from the tagger date. A single missed heartbeat is
  covered by the 24 h grace; two consecutive missed ones are not.

**Not a heartbeat** — these do not reset the timer, and believing they do is the
main way this design bites its owner:

| action | resets? | why |
|---|---|---|
| commit on `main` / `lighthouse` | no | watchdog reads tags, not commits |
| local tag, not pushed | no | invisible to the watchdog |
| editing `SWITCH.md` §9 | no | the record is written *after* the decision |
| running `go.py check` | no | locally silent, by design |
| making the repo private | no | and it may make the fetch fail → §4.3 |
| deleting the branch | no | bundles and trustees still hold it |
| a force-push | no | tagger dates are immutable in the object; the tag survives unless deleted |

**Cadence trade-off.** Public heartbeat tags are a public "this person is alive
and at a keyboard" calendar. If that matters, use a private repository or a
signed beacon for liveness and keep public tags **monthly** (they then serve as
a coarse fallback and as the heartbeat record); the watchdogs are configured with
the matching deadline. Decide once; do not mix.

---

## 2. Hold — pausing without firing

`hold_until:` in the latest heartbeat tag's message (and optionally mirrored in
the beacon) postpones both the watchdog and the trustees' contact clock until
that time. It exists because the honest failure of a dead-man's switch is not
"the operator died"; it is "the operator was in a hospital / on a plane / in a
trial / had a phone stolen for a week, and the switch could not tell".

Semantics (the watchdog must implement exactly this):

```
deadline(t) = max(taggerdate(latest heartbeat),
                  hold_until(latest heartbeat) if present and ≤ 30 d,
                  hold_until(previous heartbeat) if present)      -- no retro-shortening
fire        when now > deadline + 96 h
```

Rules:

1. `hold_until` is **absolute UTC**, at most **30 days** ahead of its tagger date.
   Longer holds are a retirement decision, not a hold.
2. A hold must be **re-declared or allowed to expire**: pushing a new heartbeat
   with a *shorter* `hold_until` does not shorten an already-declared hold (this
   is what stops "panic shrink" from cancelling a fire that should happen).
3. `hold_until: -` (the default) is a hold of zero; the deadline is the tagger
   date.
4. Holds are signed by being in a tag; no extra signature is required. If the
   repository is ever shared, tag *creation* must be restricted to the operator
   (GitHub tag protection), or the beacon signature becomes load-bearing.
5. The trustees see holds because they fetch tags; the watchdog sees them
   because it does the same. There is one source of truth.

**Practical use.** Before any trip, surgery, trial, or radio silence: one
heartbeat with `hold_until:` set to `return date + 7 d`. It costs one command and
it buys the grace period you would otherwise have had to ask for.

---

## 3. Disarm and retire

Both are files on the branch the watchdog already fetches; both are checked
*before* it fires. Three states, in order of precedence:

| state | file | semantics | reversible |
|---|---|---|---|
| hold | `hold_until:` in the latest heartbeat tag | postpone (≤ 30 d) | yes, by a later heartbeat |
| disarm | `deadman/DISARM.md` with `until:` and `sig:` | postpone arbitrarily; past `until` the switch fires in full | yes, delete the file + heartbeat |
| retire | `deadman/RETIRE.md` + 2-of-3 trustee ack in `trustees.log` | **never** fires; the era is over by decision, not by accident | no (by design) |

`DISARM.md` exists for the case where the operator is alive but unable to keep a
72 h cadence for a long time (illness, custody, relocation, an actual project
that ate a year). It should never be silent: a disarm without an `until:`, or a
disarm renewed three times without a note, is itself a signal, and the trustees
are instructed to say so.

`RETIRE.md` is the only way to stop permanently. There is no "delete the repo":
mirrors, bundles, and three trustees guarantee it.

---

## 4. The watchdog

### 4.1 What it is

The reference implementation is `deadman/watchdog.py` (stdlib only; runs before
anyone needs it to, and after): `beat`, `status`, `check [--act]`, `selftest`,
`install`.  Its contract is this file — when the two disagree, this file wins
and the script is the bug.  `selftest` exercises the eight trigger scenarios
below against throwaway repositories and must print `8/8 passed`.

A 20-line script plus a scheduler, on a host that is **not** the operator's
laptop and **not** the operator's home network. Two independent copies, on
different providers (one may be a trustee's phone with a scheduled SSH
command). Its job:

```
every 6 h:
  fetch tags from origin                (with the operator-independent remote)
  hb  := newest tag matching heartbeat-*
  due := taggerdate(hb) or hold_until(hb)         # §1, §2
  if due + 96 h < now:
      if state.confirm is missing:  touch state.confirm; exit   # first sighting
      if now - mtime(state.confirm) < 24 h: exit                 # 24 h apart
      git push origin lighthouse lighthouse-2026-12-10 --tags   # or: from bundle
      publish: mirrors, IPFS, archive, ANNOUNCE
      if contingency: ALSO push onepiece (from onepiece.bundle)
      touch state.fired
  else:
      rm -f state.confirm
```

The `state.confirm` file is the **second signal** of `SWITCH.md` §3, made
mechanical: one stale observation is never enough; two observations 24 h apart
are. It costs nothing and removes the most common false fire — a clock, a
network, or a credentials outage that lasted one polling interval.

### 4.2 What it must not depend on

* the operator's laptop, phone, house, ISP, or GitHub account (use a **deploy
  key**, read-only, scoped to this repo; pushing needs write — see §4.4);
* the wall clock of a single machine (compare against `git`'s own tagger date
  and, if a beacon exists, the signed beacon time; log disagreements);
* the branch still existing (fall back to `lighthouse.bundle`, then to the
  patch; the bundle is self-contained and signed by our own manifest).

### 4.3 Fail mode — decide this, it is the one that surprises people

What does the watchdog do if it **cannot fetch** (repo 404, network down,
auth revoked)?

* **fail-open**: unreachable counts as stale; after 96 h + two confirmations it
  publishes. Survives censorship and accidental deletion; fires on a long
  network outage.
* **fail-closed**: unreachable resets nothing and fires nothing; a human
  (trustee) decides. Survives outages; loses the switch to any quiet block.

The recommendation is **fail-open after 3 consecutive failed fetches over 24 h,
logged**, because the switch's credibility is "silence means publication", and
because the second channel (trustee contact) still has to agree before
*contingency*. Write the chosen word into this file when chosen; an unstated
fail mode is a fail mode chosen by the router.

### 4.4 Credentials

The watchdog pushes with a **deploy key whose private half exists on two hosts**
(the watchdog and one trustee's sealed copy). The operator's GitHub password is
not involved. If the key is revoked, publication is still possible by:

1. the trustee pushing from `lighthouse.bundle` (`git clone lighthouse.bundle`);
2. or the operator's own account;
3. or a fresh repository on another host, with `SWITCH.md`'s mirror table
   updated at leisure — mirrors are a convenience, the bundle is the artifact.

Rotation: new key → push a heartbeat that also bumps `deadman/KEYS.md` → revoke
old key after the next heartbeat. Never rotate and go silent in the same window.

---

## 5. Trustee job (hand this to T1–T3, unchanged)

> You are one of three. Two of you are enough.
>
> **You hold:** `onepiece.bundle` (sha256 `651d19d7…`), the operator's signing
> key fingerprint, and the alarm dates below. You do **not** hold the operator's
> private key, and you are not asked to vouch for the operator's honesty.
>
> **You do:** (1) at enrolment, verify the sha256 and reply with it; (2) at each
> alarm, check the public repository for a heartbeat tag newer than the deadline
> and check the beacon (if one exists); (3) if two alarms pass with nothing new,
> attempt contact on two channels ≥ 48 h apart — email, then the agreed
> secondary; (4) 14 days after the first failed contact, and not before, compare
> notes with the other trustees; (5) if two of you agree the operator is
> silent, publish: `git fetch` from your bundle, push branch `onepiece`, open
> `onepiece/PLAN.md`, and append your acknowledgement (date, tag sha, your
> fingerprint) to `trustees.log` on `lighthouse`. Do not edit the plan.
>
> **You do not:** merge `onepiece` into `main`; spend anything, ever; publish a
> statement on the operator's behalf beyond the acknowledgement; decide that
> the plan is wrong and suppress it. Suppression is the operator's failure mode;
> delay is yours (one 96 h delay per alarm cycle, logged, is allowed and
> expected).
>
> **Alarm arithmetic.** Deadline = tagger date of the newest `heartbeat-*` tag,
> or its `hold_until:` if larger, plus 96 h. Contingency = 14 days of failed
> contact *after* that, with two channels tried. Your first duty after the
> deadline is to check that the *watchdog* has fired; your duty is the second
> channel, not the first.

Enrolment record lives in `trustees.log`: `date | role | key-fingerprint |
bundle-sha256 | channels | signature`. Names are optional; fingerprints are not.

---

## 6. Six dry runs, cheapest first

1. **Manifest** — fresh clone from the remote, `sha256sum -c` → all OK.
   *(passed: 38/38 at the tip, 35/35 at the tag)*
2. **Lean** — `lean Quotient.lean` → the two axiom lines. *(passed)*
3. **Bundle** — `git bundle verify lighthouse.bundle`, then clone **the bundle**
   (offline, different directory) → checks out `lighthouse`, same manifest count.
   *(passed: 37/37)*
4. **Patch only** — clone of `main`, then
   `git -c core.autocrlf=false am --keep-cr lighthouse.patch`.  Both flags are
   load-bearing on Windows: with the default `autocrlf=true`, `am` stores LF
   blobs but writes CRLF into the worktree, so every second file fails its
   hash while `git status` stays clean; and without `--keep-cr`, `am`'s
   mailinfo strips the CRs that several committed blobs carry, so the
   `deadman` tree differs from the branch's.  Expected: `deadman` tree hash
   equals the branch's.
   *(passed; this route caught both the CRLF blobs and the autocrlf interaction —
   see `RELEASE.md`)*
5. **Negative timer** — pretend to miss one heartbeat: let the clock pass 96 h
   with no new tag, confirm the watchdog fires, confirm a *later* tag does not
   un-fire it, record the delay between fire and push.
6. **Hold** — one heartbeat with `hold_until: now+10 d`; confirm the watchdog
   does nothing for 10 d, then fires on schedule; confirm a shorter later hold
   does not shorten it (§2.2).

Runs 5–6 are the only ones that test the switch rather than the payload, and
they are the only ones that cannot be faked by copying hashes. Do them before
installing the watchdog on the host that matters, and write the dates into
`SWITCH.md` §9.

---

## 7. The calendar (copy into whatever you actually use)

| when | action | command |
|---|---|---|
| every **≤ 60 h** | heartbeat | `git tag -a heartbeat-$(date -u +%Y-%m-%dT%H%M) -m "alive"; git push origin --tags` |
| before any trip > 60 h | hold | add `hold_until: <return+7d>` to the heartbeat message |
| as needed (deterrent) | intent marker (Tier 1) | push updated `lighthouse` + annotated `intent-YYYY-MM-DD` + refreshed bundle/patch; never opens `onepiece` |
| as needed (declared escalation) | Tier 1.5 declared intent | merge work + `STATUS.md` + annotated `intent2-YYYY-MM-DD` + refreshed bundle/patch; never opens `onepiece` |
| every **≤ 13 days** | reply to trustees | one line to T1; T1 relays |
| weekly, automated | verify the watchdog ran | the cron's log line, not the absence of an alarm |
| quarterly | verify a bundle on a machine that never saw the repo | `git bundle verify` + `sha256sum -c` |
| annually | rotate the deploy key; re-check this page against reality | §4.4 |

The 60 h figure is 72 h with a 12 h buffer for a late evening, a dead laptop
battery, and a forgotten `date`: the three actual causes of missed heartbeats,
in that order.

---

## 8. Open decisions (operator)

| # | decision | default if unstated | closes |
|---|---|---|---|
| A1 | heartbeat channel: public tags vs private repo vs signed beacon | **public tags** (ratified 2026-12-11) | §1 trade-off |
| A2 | fail mode when unreachable | **fail-open, 3 fetches / ≥24 h** (ratified 2026-12-11) | §4.3 |
| A3 | holds allowed at all? max length | **yes, 30 d** (ratified) | §2 |
| A4 | who may create tags after a compromise | **operator only** (ratified; enable tag protection on the remote) | §2.4 |
| A5 | trustees: identities, 2-of-3 vs 2-of-4, replacement rule | 3, 2-of-3, rotate by seal — **open: names** | §5 |
| A6 | does contingency *require* trustees, or may the watchdog publish the plan too? | **trustees only** (ratified: watchdog runs with `--act`, without `--allow-contingency`) | §4.1 |
| A7 | `DISARM.md` renewal limit | **3** (ratified) | §3 |
| A8 | treasure paragraph in the announcement at continuity? | **in** (ratified; bracketed and deletable) | `ANNOUNCE.md` |

Only **A5 (names)** remains open.  A1–A4 and A6–A8 are ratified as of
2026-12-11 and are in force.

The switch is safe to leave published while these are open; it is not safe to
*arm* the watchdog with A2 and A5 open.
