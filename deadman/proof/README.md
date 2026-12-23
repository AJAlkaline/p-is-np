# Machine-checked consolidation core (Lean)

This directory holds the Lean formalization behind the claims ledger in
[`../WHATS-PROVEN.md`](../WHATS-PROVEN.md): the machine-checked **conditional**
core of the P = NP claim, plus the exact statement of the open conjecture it is
conditional on.

## What is proved here

Every theorem compiles with zero `sorry`; `#print axioms` reports only the
standard Lean axioms (`propext`, `Classical.choice`, `Quot.sound`).

- **`Quotient.lean`** — the A-claims: quotient/trace semantics of the
  consolidation verifier.
- **`Consolidation.lean`** — the schedule-width form. A width-bounded schedule
  family gives a polynomial-time *verifier* for its instance class
  (`consolidation_polytime`, `polyLogSchedules_polytime`), and with a polynomial
  schedule constructor, an exact polynomial-time 3SAT *decision*
  (`consolidation_decision_polytime`). Since 3SAT is NP-complete
  (Cook–Levin), a polynomial-time 3SAT decision procedure yields P = NP.
  Scope is part of the statement: the polynomial-time object is the verifier
  and its certificates (schedule given, replay the trace); no
  polynomial-time schedule-*search* is claimed.
- **`E1.lean`** — the flat-direction (live-fraction) reading of E1: the
  pigeonhole/partition machinery (`liveCount_partition`, `flat_step`,
  `flat_descent`), the A2→A1 collapse core (`e1_collapses_a2`), the *weak*
  flat direction which is free (`flat_weak`: `q = n` suffices for every
  verifier), unconditional witness reachability (`e1_reach`), and the
  universal polylog conjecture `E1Statement` stated exactly as open.

## What is not proved here

**E1 itself** — that every polynomial verifier admits an elimination order and
a polylogarithmic fatness/width bound. A polynomial verifier with no such
order is a proof of P ≠ NP; that is the falsifiable content of this
repository's claim. The bridge between the flat-direction form (`E1.lean`)
and the schedule-width form (`Consolidation.lean`) is stated in prose but not
yet formalized as a Lean lemma: neither form implies the other for general
verifiers, and the P = NP chain runs through the width form via the
polylogarithmic cost theorems.

## Measured claims

The measured claims referenced in [`../WHATS-PROVEN.md`](../WHATS-PROVEN.md)
(the B-rows) were measured with internal lab scripts that are **not** included
in this public tree.

## Compiling

Requires the Lean toolchain via [elan](https://elan.lean-lang.org). Each file
compiles standalone:

```
lean deadman/proof/Quotient.lean
lean deadman/proof/Consolidation.lean
lean deadman/proof/E1.lean
```
