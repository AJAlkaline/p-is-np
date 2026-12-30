# deadman/ — conditional publication payload

**Repo:** `AJAlkaline/p-is-np`
**Assembled:** 2026-12-10
**Branch:** `lighthouse` · **Tag:** `lighthouse-2026-12-10`
**Status:** commit exists locally; **nothing has been pushed**. The commit is
inert. The switch is the push (see `SWITCH.md`).

This directory is self-contained on purpose: if it is the only thing that
survives the transfer, it still contains the claims, the code that produces
them, the checksums that prove nothing was edited in transit, and the
instructions for how to publish it further.

---

## 1. What is claimed (short form)

**(a) Empirical.** A single secp256k1 key signed 69,596 public transactions.
The signatures carry a clean fingerprint — *100% canonical low-S, 100%
low-R* — of Bitcoin Core / libsecp256k1 deterministic nonce generation
(RFC 6979 with an LE32 low-R grind counter). Every lattice-visible leak
family we probed (MSB truncation, LSB divisibility, odd-prime
divisibility, small nonce) is **null**. No private key is recovered, and
none is claimed.

**(b) Theoretical.** A verifier is best read as a predicate on *prefixes* of
a witness. In that language:

* witness search is `k` decisions, not `2^k` trials (`Quotient.lean`);
* "the verifier is lossy" is **irrelevant** to hardness — padding adds
  slack for free (`pad_equiv`, `pad_lossy`);
* what matters is whether some *efficiently computable order* on witness
  bits keeps the live-prefix fraction large (`P = NP` ⇔ existence of such
  an order for every polynomial verifier);
* therefore the right object of study is the **pruning profile** of a
  verifier, not its collision count.

**(c) Metrological.** `rounds` in a SHA-256 circuit is not a dial that
"makes it harder". It is a **read cutoff**: at `r` rounds only `r` message
words have been consumed, so only `32r` bits of a 256-bit key are visible
at all. At `r=9` the key is a 32-bit key; at `r=16` all 256 bits are read.
Most of the apparent "subpolynomial" behaviour in early benchmarks was
this cutoff being mistaken for structure (`analysis/MEASUREMENTS.md` §1).

**(d) Nothing about a proof.** No proof of `P = NP` is claimed, here or
anywhere. The Lean file proves five small theorems and **audits which
axioms they use**; the last section of `proof/LEAN.md` states exactly what
is left open, in the form in which it is left open.

---

## 2. What is *not* here

* No private key. `d` is not known to this repository. Anyone asserting that
  the corpus yields `d` should show a key that (i) reproduces `r,s` for
  every row under `real_corpus.py convention --d`, and (ii) has
  `d*G = (79f7…85f2, ·)`.
* No third-party personal data. Inputs are Bitcoin public data: `(r,s,z)`,
  txids, heights.
* **The One Piece operation itself.** It is written down, but it is not in
  this tree: it lives on the sealed branch `onepiece` (see `SWITCH.md` §11),
  distributed as `onepiece.bundle` to the trustees and opened only as the last
  step of a *contingency* release. This file describes the switch, not the
  plan.
* No promise of capability. Predictions are labelled as predictions
  (`WHATS-PROVEN.md` §E) and each carries a falsifier.
* No claim that the corpus signer is dishonest. On the contrary: the
  fingerprint says "canonical signer", and the null results say "and it
  leaks nothing that a lattice can see".

---

## 3. Map

```
deadman/
  README.md                 this file
  WHATS-PROVEN.md           claims ledger: proved / measured / derived /
                            refuted-by-us / conjectured / open
  SWITCH.md                 trigger spec, mirrors, trustees, revocation
  ARMING.md                 published vs armed; heartbeat tag format,
                            hold / disarm / retire, the trustee job text,
                            the six dry runs, the calendar
  VERIFY.md                 reproduction sheet, expected outputs, runtimes
  MANIFEST.sha256           sha256 of every file below (this dir), sorted
  PUSH.sh                   the three commands that execute a release
  watchdog.py               the timer: beat / status / check / selftest /
                            install; 8/8 trigger tests; fail-open
  LICENSE                   same licence as the repository root

  proof/
    Quotient.lean           Lean 4.36, no mathlib, 119 lines; compiles
    LEAN.md                 build line, axiom audit, what is NOT proved
    QUOTIENT.md             the long-form working memo (§8 superseded by
                            LEAN.md; §5 superseded by WHATS-PROVEN §D5)

  lab/                      everything that produced §1(a) and §1(c)
    go.py                   one-word verbs, no flags: check corpus scan
                            prefix key
    rfc6979lab/derive.py    closed form: 2**bits(r) HMAC chains recover d
                            from one signature, no ECDLP / SAT / lattice
    rfc6979lab/hybrid.py    dispatch: scan | lattice | sat by cost law
    rfc6979lab/fixedpoint.py  the class fixed point as CNF (alpha probe);
                            --corpus takes a corpus.save dir or a bare
                            JSONL of r,s,z
    rfc6979lab/             package: crypto, corpus, circuit, sha256_cnf,
                            hnp, bench, real_corpus + FLAGS/NOTES/REAL_CORPUS
    bench_nonce_compare.py  Unified_SAT vs CaDiCaL on the same CNF

  skeleton_key/             the SAT side ("the Skeleton Key")
    jacsat.py  unified_sat.py  anf_lift.py  gate_lift.py
    unified_sat_test.py     validate / fuzz / bench / b8
    UNIFIED_NOTES.md        what was fixed, what was measured, what remains

  corpus/
    README.md               provenance, full-file hashes, sample spec
    sample.jsonl            first 2,048 rows of the 69,596-row corpus
                            (byte-identical prefix; 739 KB)

  analysis/
    MEASUREMENTS.md         every number quoted above, with method,
                            censoring, and the experiment that would
                            overturn it
```

Read in this order: `WHATS-PROVEN.md` (10 min) → `analysis/MEASUREMENTS.md`
(10 min) → `proof/LEAN.md` (5 min) → `VERIFY.md` (run it).

---

## 4. Fast verification

```bash
cd deadman/lab
python -m rfc6979lab.real_corpus stats --limit 64     # fingerprint
python -m rfc6979lab.real_corpus verify --sample 32   # pubkey is the signer
python go.py check                                    # ~90 s, three pillars
```

```bash
cd deadman/proof && lean Quotient.lean
```

Expected output is printed verbatim in `VERIFY.md`. If a line differs, the
difference is the finding; `MANIFEST.sha256` tells you whether the file
itself changed since packaging.

---

## 5. Provenance and licence

Code and prose: same licence as the repository root (`LICENSE`, copied here).
Corpus rows: Bitcoin public chain data; reproduced as facts.
Lean file: public domain / MIT at your option, whichever the root licence is.

Assembled from the working tree at `F:\TheOnePiece` on 2026-12-10. Working
notes that are *not* part of the claim set (`AbyssThoughts.txt`, the 69,596-row
full corpus, `whale_sig_corpus.json`, the enhanced solver's bench archive) are
intentionally excluded; their hashes, where the argument depends on them, are
in `corpus/README.md`.
