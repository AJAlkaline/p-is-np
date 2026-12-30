# Announcement (post verbatim; no commentary)

*Draft — fill the two bracketed slots, change nothing else.*

---

**⟨DATE⟩.** A branch of `p-is-np` has appeared that was not pushed by its
author: `lighthouse`. It is a complete, self-checking bundle — code, numbers,
checksums, a machine-checked proof — and it was built to be published exactly
this way: without its author, by anyone who noticed the silence.

The finding is small and negative, which is why it is worth publishing.

A corpus of 69,596 Bitcoin signatures, all from one key, was assembled at
`⟨corpus origin⟩`. Its signatures are **100% canonical low-S** and **100%
low-R**: the signer searched for a small R, then normalised S. That
fingerprint pins the implementation — Bitcoin Core / libsecp256k1
deterministic signing with the grind counter — and it is not an accident.

Against that corpus we ran the standard nonce-leak families: high bits
missing, low bits zero, divisibility by small primes, small nonces. Every
family is **null**. The signatures leak nothing that a lattice, an FFT, or a
SAT solver can see. No private key is recovered, and none is claimed.

The positive result is the framework, not the key:

> A verifier is a predicate on **prefixes** of a witness. Witness search costs
> one decision per prefix, not one trial per witness — `k` decisions, not
> `2^k`. What makes a function one-way is therefore not that it loses
> information: padding loses information for free. It is that, in every
> order you can compute cheaply, the fraction of *surviving* prefixes stays
> large. One-wayness is invisible difficulty, measured level by level;
> collisions are the shadow it casts, and the shadow is not the object.

`proof/Quotient.lean` (Lean 4.36, no dependencies, 119 lines) formalises the
`k`-decisions half and audits its axioms: construction pays no
`Classical.choice`, assumption does. The gap between those two brackets is
the open problem, and it is named rather than papered over.

Everything here is reproducible in fifteen minutes from a clean checkout.
Hashes are in `MANIFEST.sha256`; the corpus prefix is in `corpus/`. If a line
does not reproduce, `VERIFY.md` §4 says which of three causes it was, and the
deviations ledger is part of the artifact.

There is no claim of `P = NP`. There is a claim that the question has been
asked in the wrong currency for thirty years, and a six-line proof that says
which currency is right.

⟨OPERATOR: if the treasure address exists at release time, keep the next two
sentences; if not, delete them and delete the bracketed address slot.⟩

The address `⟨ONE PIECE ADDRESS⟩` holds a point with no known discrete
logarithm, chosen by hashing this sentence. It is not owned, and it will not be
spent by its author. It is a control: everything above predicts that this
point can only fall to an algorithm for the curve, not to a collision. Solve
the curve, and the era begins.

— The Pirate King, and His Crew
