# Measurements

Every number in `WHATS-PROVEN.md` is produced here. Method first, then table,
then what the table does *not* support, then the experiment that would overturn
it. Where a row is censored (`>`), the cap is stated; censored rows are data and
are never averaged into anything.

Machine: Windows 10, Python 3.11.9, `pysat` 1.9.dev25 (CaDiCaL 1.195), numpy
2.4.6, single process, no GPU. Wall-clock is machine-dependent; **conflicts,
decisions, propagations are not** — where a claim rests on cost, the stable
column is quoted.

---

## 1. Round truncation is a read cutoff, not a strength dial

`sha256_cnf.compress(..., rounds=r)` stops the *round loop* at `r` but performs
the message-schedule expansion only for `16 ≤ t < r`. A word `W[t]` is therefore
first read at round `t`. `d` occupies eight words of an HMAC inner message
(`W8..W15` of one block, plus `d[31]` leading the next); so at `r` rounds the
number of key bits that can affect the digest is exactly `32·(r−8)` plus the
`d[31]` straggler, saturating at `r = 16`.

**Method.** Flip each of the 256 key bits at a fixed `z`; count flips whose
digest changes; separately, measure how many *output* bits change per flip.

**Result.**

| rounds | key bits with any effect | of 256 | avalanche (out bits/flip) |
|---:|---:|---:|---:|
| 9 | 32 | 12.5% | 126.8 |
| 10 | 64 | 25% | 127.3 |
| 11 | 96 | 37.5% | — |
| 12 | 128 | 50% | 128.7 |
| 16 | 256 | 100% | 128.3 |
| 24 | 256 | 100% | 127.4 |
| 32 | 256 | 100% | 127.2 |
| 64 | 256 | 100% | 127.9 |

At `r = 9` the live set is `{bits 255..232} ∪ {bits 7..0}` — bytes `0,1,2,31`.

**What this does not support.** "Most key bits do not matter" as a statement
about secp256k1 keys. It is a statement about `r`-round SHA-256, and it dies at
`r = 16`. The avalanche column is the control: diffusion is already maximal for
whatever was read; the missing effect is *absence of input*, not weak mixing.
Any benchmark at `r < 16` that reports "key recovery" is reporting a function of
its read cutoff.

**Overturn by.** A key bit outside bytes `{0,1,2,31}` changing the `r=9` digest,
or a bit inside them failing to change it.

---

## 2. The amplifier curve (what a prefix is worth)

**Method.** `bench amplifier --core libsecp --rounds R --m 1 --top-n T
--pin-counter`: one signature, the DRBG output pinned to truth (so the nonce,
and hence the signature, is not in question), the top `T` bits of `d` pinned to
truth, the rest free, the grind counter pinned. Identical CNFs per row differ
only in which `d` bits are unit clauses.

Build of the CNF is 12–19 s and is **excluded**; sizes are 1.71 M vars /
6.07 M clauses (`R=9`) and 2.17 M / 7.72 M (`R=16`).

| R | top-n | free bits | verdict | solve |
|---:|---:|---:|---|---:|
| 9 | 256 | 0 | SAT | 12.5 s |
| 9 | 248 | 8 | SAT | 66.5 s |
| 9 | 240 | 16 | SAT | 129.6 s |
| 9 | 232 | 24 | SAT | > 173 s (185 s cap) |
| 9 | 224 | 32 | SAT | > 173 s (185 s cap) |
| 9 | 32 | 224 | SAT | > 1,500 s |
| 9 | 8 | 248 | SAT | > 1,500 s (earlier run > 420 s) |
| 16 | 256 | 0 | SAT | 27.5 s |
| 16 | 8 | 248 | SAT | > 420 s |

**Stable column.** The fully-pinned `R=9` instance takes **1,030 conflicts**,
1,033 decisions, 2.91 M propagations, 6.5 s. Conflict counts, not seconds, are
the currency.

**What the curve says.** Over 0–16 free bits the cost multiplies `×5.3` then
`×1.95` (`≈ ×1.16` per bit, i.e. `2^{0.30·k}` then `2^{0.12·k}`). That is far
below `2^k` — CDCL is not enumerating — but it is exponential, not polynomial.
Over 16–248 free bits the multipliers *rise* again (24 free already exceeds a
185 s cap; 32 and 248 both exceed 1,500 s). A local `2^{0.12k}` therefore says
nothing about the tail, and the tail is the only regime that bears on a
256-bit claim.

**What it does not say.** Nothing about `P vs NP`. Nothing about SHA-256 at 64
rounds — every row is `R ≤ 16`, where the hinge in §1 is fully open. Nothing
about key recovery in the real corpus, which pins no nonce at all.

**Caveats, recorded rather than hidden.** (i) The `R=8` rows of an earlier
sheet cannot be compared with `R=9`: below 9 rounds the grind counter is not
read, so those instances are not the same problem. (ii) The 1,500 s rows were
run under a 1,500 s shell timeout; their true values are unknown. (iii) One
early `q=3` "hit" in the divisibility scan was an artefact of a power-of-two
bound exceeding `N/2`; with the exact bound `⌊N/q⌋` it is null. (iv) Wall-clock
runs were repeated under different CPU contention and varied by up to 2×;
that is why the conflict count above is the quoted figure.

---

## 3. Elliptic curve: no position survives

**Method.** `Q = dG` on secp256k1 for one `d`; flip each of the 256 key bits;
compare the 256 x-coordinates bitwise.

```
mean x-bits changed   128.2 / 256
min                   110
max                   153
flips leaving x fixed   0
popcount(Qx)          130        (control: ~128 expected)
```

**What it means.** `d ↦ dG` is a bijection (so no slack exists on this
interface), and it destroys *bit positions* (so the 32-bit truncation alias of
§1 does not survive the EC step: the 2^224 aliased keys map to 2^224 distinct
points). Any method whose only lever is a collision or a cheap quotient has
nothing to hold on a public point. That is a prediction, and it is why
`WHATS-PROVEN.md` §E3 says the One Piece can only fall to an ECDLP algorithm.

**Overturn by.** One bit position whose flip leaves `x` fixed (there are none
at this sample size), or a `d ↦ dG` that is not injective (impossible).

---

## 4. Alias demo: a verifier collision that needs no solver

**Method.** Keys `d` and `d + 2^31`; the tweak touches bit 31, which is invisible
to `r = 9`-round SHA-256 (§1). Sign the same `z` under both; compare nonces and
recover in closed form.

| rounds | same nonce | same `r` |
|---:|---|---|
| 9 | yes | yes |
| 12 | yes | yes |
| 16 | no | no |
| 64 | no | no |

Recovery, public data only (`r`, `s₁`, `s₂`, `z`, and the known tweak `t = 2^31`):

```
(s₁ − s₂) k = −r t      ⇒   k = r t / (s₂ − s₁)
d = (s₁ k − z) / r      ⇒   exact;   d + t likewise
```

Both keys recovered; both pubkeys differ; no search. This is the concrete
meaning of "the verifier verifies the lossy quotient": the quotient is
`bits{0,1,2,31}`, its fibre is `2^224`, and *one known offset* traverses it.

**Caveat that keeps it honest.** The offset `t` must be *known*. For two
independent keys an alias pair is only observable as `r₁ = r₂`, and recovering
either key then needs `d₁ − d₂`, which the EC step does not reveal. The
settings where `t` is known are exactly tweaked derivations (BIP-32
non-hardened: `IL` is public) and multi-signer protocols where two keys sign
the same digest. Both are common; neither is universal.

---

## 5. Corpus fingerprint

Full file: 69,596 rows, 25,105,380 bytes,
`sha256 c54a181311d167a0fb37e990f0a7791f754fc00e5321882a7d8908a3de8d5289`;
txid digest `9b90ef6c…38033`.

| property | count | rate |
|---|---:|---:|
| rows | 69,596 | |
| distinct `r` | 69,596 | 100% |
| distinct `z` | 69,596 | 100% |
| `s ≤ N/2` (canonical low-S) | 69,596 | **100%** |
| `r < 2^255` | 69,596 | **100%** |
| `r < P/2` (low-R) | 69,596 | **100%** |
| `02‖XQ` verifies (500 sample) | 500 | **100%** |
| `03‖XQ` verifies | 0 | 0% |

`r` bit-lengths span `[238, 255]` with the mode at 255; `z` spans to 256 and
is full-width — i.e. no degenerate message hashes.

**Contrast corpus** (`whale_sig_corpus.json`, 741 rows, height 202,865–204,943,
2012): 366 low-S (**49.4%**), 376 low-R (**50.7%**), 200/200 pubkey-verified.
Half-and-half is what a uniform nonce gives *after* one normalisation step and
*no* grind; the contrast is the point.

**Reading.** A uniform nonce is low-R with probability `1/2`; 69,596
consecutive low-R signatures have probability `2^-69,596`. Something searched.
The only widely deployed something is Bitcoin Core's low-R grind tag
(`SIGHASH_...` / the `extra_entropy` counter), and libsecp256k1's `sign_low_r`.
The low-S rate is the same argument for `min(s, n−s)`. Together they name the
convention to `≈ 2^-139k` against the alternative of "canonical by luck".

**What it does not say.** Nothing about *who*, *when*, or *how valuable*; the
blocks are public and anyone may have used a Core-derived signer. It says
"this signer grinds", which is a fact about code.

---

## 6. Null scans (the leak, if any, is not lattice-visible)

Hypotheses of the form "every nonce lies in `X`", each an HNP instance with
`t = r/s`, `u = z/s`, solved by the exact CVP extractor and then re-checked on
all 69,596 rows. A `HIT` must also pass `d*G = (XQ, ·)`.

| family | parameters | cost per trial | result |
|---|---|---|---|
| MSB truncation | `\|k\|_n ≤ 2^(256−e)`, `e = 2…8` | 0.1–107 s | null |
| LSB divisibility | `k ≡ 0 (mod 2^e)`, `e = 3…128` | 0.1–9 s | null |
| odd divisibility | `k ≡ 0 (mod q)`, `q ∈ {3,5,7,9,11,13,17,31,65,257,1021,65537}`, exact bound `⌊N/q⌋` | 1–166 s | null |
| small nonce | `k ≤ 2^b`, `b` up to 128 | — | null |

Signatures per trial were chosen to make each test *sensitive* to its own
leak, not to make the suite uniform: e.g. `q=3` uses `m = 793` (fragment
`0.585` bit) while `q=65537` uses `m = 51` (fragment `15` bits). The full
parameter log is in `lab/rfc6979lab/REAL_CORPUS.md`.

**Two artefacts worth preserving.**

1. For `q=3`, the first run used bound `2^255`. Since `N/2 < 2^255`, the
   "centred" test is vacuous, trivially satisfied by every `d`, and returns an
   arbitrary key. With the exact bound `⌊N/3⌋` it is null. The bug looked
   exactly like a break for one afternoon.
2. `ell = 4` on a truncate-mask corpus reads as "4 bits of leak" but is a
   1-bit sign leak: the effective prefixes are `0` and `15`. The measured
   frontier `ell·m ≈ 480` is consistent with this only after halving `ell`.

**Overturn by.** A non-null family at any `e`, `q`, or bound; or a `d` that
reproduces `r,s` on all rows and fails the scans' bound (that is, a key whose
nonce structure is outside the tested families — possible, but then the scans
are incomplete rather than wrong).

---

## 7. HNP frontier (for the synthetic corpora)

Each corpus: one key, `m` signatures, `ell`-bit prefix leak on every nonce, full
64-round `libsecp` stream. Recovery is exact-CVP + candidate check.

| corpus | m | ell | verdict |
|---|---:|---:|---|
| 96×4 | 96 | 4 | fail (1-bit effective) |
| 96×5 | 96 | 5 | fail |
| 96×6 | 96 | 6 | ok |
| 64×6 | 64 | 6 | fail |
| 80×6 | 80 | 6 | ok |
| 64×8 | 64 | 8 | ok |
| 96×8 | 96 | 8 | ok |
| 96×12 | 96 | 12 | ok |

Frontier at `ell·m ≈ 480`. The lattice is *not* the bottleneck at
`ell ≥ 6`; the leak is.

---

## 8. Deviations log

Append here, do not edit above. Machine, date, command, expected vs observed.

| date | machine | item | note |
|---|---|---|---|
| 2026-12-10 | Win10 / py3.11 | amplifier `R=9 T=232` | 185 s cap hit; true value unknown |
| 2026-12-10 | Win10 / py3.11 | amplifier `R=9 T=8` | 1,500 s cap hit; earlier 420 s cap also hit |
| 2026-12-10 | Win10 / py3.11 | `go.py check` | second lattice column changed from 80→64 sigs for runtime; both pass |
