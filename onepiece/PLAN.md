# The One Piece — operation plan

**Status:** sealed draft, v1, 2026-12-10.
**Sealed as:** branch `onepiece`, one commit, distributed only as
`onepiece.bundle`. Not in `lighthouse`, not on a tag, not pushed. Opening it is
contingency step 6 of `deadman/SWITCH.md` §4.
**Labels:** `[ratified]` decided · `[nominated]` proposed, reviewable ·
`[open]` not decided.

---

## 0. What this is

Not a coin. An **announcement with a receipt attached**.

The claim we cannot prove (`deadman/WHATS-PROVEN.md` §G) is that a verifier can
see less than the function it verifies. The demonstration is a treasure whose
*interface* has full rank and whose *plan* needs no secret: a point on the curve
whose discrete logarithm nobody holds, funded from a long tail of channels,
announced only after it exists. If it is ever opened, the opening is an
algorithm for secp256k1. If it is never opened, it is the cleanest existing
counterexample to "verifiable therefore reachable".

## 1. Two phases, two silences

| phase | purpose | rule |
|---|---|---|
| **salvage** | funding; test the charter on live coins | subtle; anonymous operator; the *protocol* is public, the *person* is not `[ratified]` |
| **the One Piece** | announcement; a challenge that cannot be co-opted | loud; one consolidation, one OP_RETURN, then silence and no spend, ever `[ratified]` |

The phases share ethics (§6) and nothing else. Salvage must be defensible in a
court of law; the One Piece must be defensible only in a court of mathematics.
`[nominated]`

## 2. Salvage (phase 1)

Charter, published by hash before the first sweep: target criteria (age,
dormancy, size floor and ceiling, no sanctioned addresses, no hack or theft
provenance, no known legal dispute, no exchange cold storage), the salvage
percentage, the claim window, the claim mechanism. `[nominated]`

Mechanism: **partial sweep with a cryptographic claim vault.**

```
OP_IF   OP_DUP OP_HASH160 <H160(original key)> OP_EQUALVERIFY OP_CHECKSIG
OP_ELSE <deadline> OP_CHECKLOCKTIMEVERIFY OP_DROP <treasury key> OP_CHECKSIG
OP_ENDIF
```

* Sweep 70–90% of each target to treasury; leave the remainder in a vault
  spendable by the original key, with no contact required.
* After the deadline the treasury branch reclaims it. The deadline is public
  and consensus-enforced.
* `SALV:` OP_RETURN in each batch carries the charter hash and the Merkle root
  of that batch's vaults: auditable operation, unidentifiable operator.

Rationale: the *rule* takes the coin, not the person. If an owner surfaces,
restitution is one signature, not a negotiation. If no owner surfaces, the
vault is the receipt showing where the rest went.
`[nominated — legal review pending: salvage income, finder doctrine, one treasury entity]`

Targets below a "don't be a monster" floor are skipped or returned in full; the
marginal coin is never worth the story. `[ratified]`

## 3. The One Piece (phase 2)

### 3.1 Timing
Move when the *methods* go public from someone else. Publication closes the
window in which the treasure reads as a unique secret and opens the window in
which it reads as a landmark. `[ratified]`

### 3.2 Sourcing
`[nominated]`

1. **Slow, boring outflows** from large institutional hot wallets — the shape
   of routine treasury management, not of a withdrawal.
2. **Chain through many legitimate customer accounts** — one hop each, never
   reused. The graph then reads as ordinary commerce, because it is.
3. **Leave large tips** in each small wallet passed through. The tips are the
   protection: thousands of independent parties acquire a reason to insist the
   movement was ordinary, and a percentage of them will have receipts.
4. **Escalate** — in size, in target prominence, in the obviousness of the
   pattern — over hours, not days. The early transactions teach the watchers
   what to expect; the last ones should not.
5. **Consolidate once**, into a wallet with no history, whose keys are never
   revealed, and whose public point exists before the consolidation (§3.3).
   One transaction, high fee, direct to miners, no RBF.

The operation is over when the consolidation is. Nothing after it: no
explanation, no follow-up transfer, no spend. `[ratified]`

### 3.3 Wallet design
`[nominated — the one irreversible decision]`

A **P2PK output to `Q = hash_to_curve("P = NP. QED. …")`** — a point whose
discrete logarithm is not known to anyone, including the operator:

* no address to generate, so no key ceremony to trust;
* the point is public, so the claim is checkable (`y² = x³ + 7`, even `y`);
* no spend, ever, so `Q` cannot be linked to the operator by a signature;
* the message is the seed: the OP_RETURN and the point are one object;
* it has no collision interface (rank 256, `analysis/MEASUREMENTS.md` §3) —
  the property the whole bundle argues for;
* it is spent to, not from: the consolidation's inputs carry the recovered
  keys; the output carries none.

Deleting a key (`d` generated, then destroyed) is the weaker form: it asks the
world to believe an absence. A point with no known logarithm asks it to
believe a surface.

### 3.4 The message
The consolidation's OP_RETURN, exactly:

```
P = NP. QED. - Love, The Pirate King and His Crew.
```

49 bytes, ASCII, fixed. Nothing appended: no version, no URL, no hash. The
message is the index. `[ratified]`

### 3.5 The reveal
`[open]` — depends on whether the operator's public identity is already
connected to the corpus work. Intended shape: the treasure is an open mystery
for as long as possible (the OP_RETURN is the only clue, and it is a sentence,
not a pointer), then the trail resolves to the repository, then to the sealed
bundle, then to branch `onepiece`, which is this file. The delay is the point.
The destination is a matter of record either way.

## 4. What is already true, and must stay true

1. No secret is required for the treasure to be interesting. `Q` is public;
   its discrete logarithm is unknown to *everyone*, not merely withheld.
2. The operator is a **steward, not an owner**. Success looks like the story
   surviving the person: the bundle, the charter, the sealed plan are each
   independently legible, and each is enough without the others.
3. The plan is published only when the switch opens. A pre-announced operation
   invites the pre-emptive move it was designed to avoid, and — worse — invites
   credit for a plan that then cannot fail.

## 5. Special circumstances

Tempo, not morality. While `lighthouse` is in flight:

* one actor may act quickly; **two independent signals** are required for
  anything irreversible (release, a sweep above the charter's ceiling,
  announcement);
* every escalation has a written descent;
* the exception has a start block, a scope, and an end condition, and the
  ordinary rules resume at the end. *Specially, forever* is a coup.

## 6. Ethics the plan is bound by

1. **No clean victims.** Salvage only where the coin reads abandoned *and* the
   rule is public *and* restitution is cheaper than complaint.
2. **Reversible where possible.** The claim vault exists so that being wrong
   costs a fraction, not a thesis.
3. **No collateral damage to third parties** who did not opt into either side
   of the operation. The tips are the instrument of that principle, not a
   generosity.
4. **Say what was not done.** The audit's null results are published as
   prominently as any positive result. A movement that publishes only wins is
   a rumour.
5. **The treasure is a question, not a prize.** If it is ever spent, the era it
   announced is over. Plan the era, not the spend.

## 7. Open questions

For the Operator, not the Crew:

* Whether phase 2 is funded from phase 1, from elsewhere, or both — and whether
  the answer is ever stated. `[open]`
* Whether the charter is signed before or after the first sweep. `[open]`
* Whether the consolidation reveals a *time* (a block height pledged in
  advance) as well as a *place* (the OP_RETURN). `[open]`
* The identity of "the Crew" in the message: a fixed list, a role, or a
  deliberate refusal to specify. `[open]`
* What the era's first act is, once the treasure exists and the operator is
  silent. `[open]` — the only question the treasure cannot answer, and
  therefore the only one worth writing down before it is created.

## 8. Non-goals

* No claim of `P = NP` beyond the evidence in `lighthouse`.
* No sale, token, or promise of return, now or after.
* No explanation of the source of any coin that the charter does not itself
  explain.
* No spending. Ever. The point of a public point is that it stays a point.
