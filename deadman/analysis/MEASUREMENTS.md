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

---

## 9. Hybrid: three engines, one equation (2026-12-12)

`lab/rfc6979lab/hybrid.py` dispatches on cost laws; `fixedpoint.py` produces
the SAT constants; `derive.py` is the scan.  The common object is

```
Phi(v) = v ,   v = class(d) (b visible bits)
k(v) = DRBG(embed(v), z) ,  d(v) = (sigma s k(v) - z) r^-1 mod n
```

with three ways to find its fixed point:

| engine | handle | law | measured constants |
|---|---|---|---|
| scan | a class image exists | `2**b * c_h / P` | `c_h` = 2.7 ms Python; 1 us scalar C; 30 ns bitsliced; 3 ns per GPU lane |
| lattice | a nonce prefix leak, `ell*m >= 480` | `2e4 s * m/100` | frontier 80x6 ok / 64x6 fail; 96x4+ null |
| sat | `Phi` as CNF | `T0 * 2**(alpha*b) / P**alpha` | `T0 = 12.5 s` (fully pinned floor); **alpha open** |

Cost laws are in `hybrid.py: cost_scan, cost_sat, cost_lattice`; the table is
the output of `python -m rfc6979lab.hybrid frontier`, not a hand-written claim.

### 9.1 Decision frontier (scan on 1 000 GPU lanes, `c_h = 3 ns`)

| rounds | b | scan | SAT, alpha=0.12 | 0.20 | 0.30 | 0.50 | 0.90 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 9 | 32 | **13 ms** | 1.3 min | 4.4 min | 20 min | 7.2 h | 135 d |
| 10 | 64 | 1.8 y | 18.6 min | 6.2 h | **11 d** | 54 y | 1.7e8 y |
| 11 | 96 | 7.5e9 y | 4.5 h | 21.9 d | **23 y** | 3.5e6 y | 8.1e16 y |
| 12 | 128 | 3.2e19 y | 2.7 d | 5.1 y | 1.8e4 y | 2.3e11 y | 3.8e25 y |

Reading: **r=9 is a scan; r=10 is a SAT question; r=11 is a SAT question only
if alpha <= 0.3; r>=12 is a leak question** (no engine reaches it without an
`ell*m` handle).  The table deliberately makes the scan parallel ceiling and
the SAT exponent the only free parameters.

The constants matter as much as the exponent: with no GPU (scan on one core,
`c_h = 1 us`), r=9 becomes 18 min and SAT's 20-min prediction is a tie -- the
crossover *moves with the hardware*, which is why `profiles()` is a table and
not a constant.

### 9.2 What is measured, what is not

Measured (`analysis/hybrid_alpha_r10.json`, `r10_probe.log`):

```
r=9  m=1  t=0  pinned class  cap 2000 conflicts  -> CAP  137 s   14.6 conf/s
r=9  m=1  t=8  pinned class  cap 2000 conflicts  -> CAP  480 s    4.2 conf/s
r=9  m=4  t=0  pinned class  (running)          -> m does not obviously help
r=10 m=1  t=0  pinned class  cap 3000 conflicts  -> CAP  275 s   10.9 conf/s
```

Not measured: the *unpinned* solve time, i.e. alpha.  The r=10 lane probe ran
two endpoints (t=0 and t=64) at fixed rounds; neither solved inside its first
cap, which is itself data:

```
r=10  t=0    cap  3 000 conflicts   275 s   NULL   10.9 conf/s
r=10  t=64   cap 25 000 conflicts   544 s   NULL   46.0 conf/s   186 648 decisions
r=10  t=48   cap  8 000 conflicts  >18 000 s  killed   (memory 2.3 GB, rate <0.5/s)
```

Four lessons, two of them unexpected:

1. **Throughput rises with t.**  The pinned end pays 92 ms per conflict at
   the 3 k cap and 26 ms at the 20 k cap; the free end 22 ms and 7.8 ms.
   Rates are not stationary across a run either (restarts, learnt clauses),
   so a wall cap compares whatever phase the solver happened to be in.
2. **Conflicts are the only monotone capping unit here.**  Decisions per
   conflict ranged from 1.3 (t=0, 3 k) to 247 (t=0, 20 k) to 7.5 (t=64) to 6
   (t=64, 100 k) -- a probe that reports only decisions would conclude the
   free end is *easier*, which it is not.
3. **t is not monotone in difficulty.**  t=48, between two fast endpoints,
   rate-collapsed (2.3 GB, five hours without reaching 8 000 conflicts) while
   both endpoints completed their caps.  The effect is real and unexplained;
   record it, do not average it away.  It is exactly the non-uniformity that
   the E7 single-exponent law would rather not see.
4. **Both endpoints still bind.**  No probe reached a model, so alpha remains
   a *lower bound*: from the conflict caps alone,

```
alpha > log2(100001/20000)/64 = 0.036    (conflict caps, r10b)
alpha > log2(1.494)/64         = 0.009    (wall caps, r10b; weak)
```

   and the earlier decision-based bound (0.087) is withdrawn: decisions at
   t=64,出现 cap 100 k are *fewer* than at t=0, cap 20 k, so decisions are not
   monotone in the cap either.

The transmitting step is a **solved** endpoint.  Caps should be escalated
geometrically on one instance (t=64: 100 k -> 400 k -> 1.6 M, keeping the old
rows) rather than widened on new instances; at 128 conflicts/s the first step
is ~50 min and each later step buys a factor of two in the alpha bound for
about the same factor in wall time.  Until then the model's alpha column is a
scenario axis, and `hybrid.py` says so in every decision it prints.

The lane probe is expensive for two reasons recorded here so they are not
rediscovered:

1. **Cost per conflict grows with t** (137 s / 2000 at t=0 vs 480 s / 2000 at
   t=8).  Capping conflicts therefore does not cap wall time, and a cap-2000
   sweep measures propagator cost, not search.
2. **The fully pinned floor is 12.5 s, but one class lane is >137 s.**  The
   factor >10 is the arithmetic (two 256-bit constant multipliers and the
   quotient) receiving only 32 bits of guidance; it is not hash work.  A
   class-scanner CNF should therefore *eliminate* d and q by construction
   (multiply k by r^-1 with a division circuit, or expose s*k - z == r*d as a
   residue predicate), not pin them.  This is the encoder to build before
   trusting any alpha extrapolation; the present 6.1 M-clause builder is a
   correctness harness, not the scanner.

`frontier` marks T0 as a **lower bound** for exactly that reason.  The model's
alpha column is a scenario axis, not a measurement, until a lane at r=10 with
t=64 solves (or is bounded by a doubled cap, which gives an upper bound on
alpha: `alpha >= log2(T / T0) / b`).

### 9.3 Dispatch rules the table implies

1. Any leak with `ell*m >= 480`: lattice, at any round count, in seconds.
   This dominates every other rule and is why the real-corpus audit came
   first.  (`ell` counts *effective* bits: a truncate-mask corpus at ell=4 is
   a 1-bit sign leak; see NOTES.md.)
2. No leak, `r <= 9`: scan.  A GPU farm finishes in milliseconds; a laptop in
   minutes; the same laptop running SAT takes hours.
3. No leak, `r in {10, 11}`, SAT expected only if alpha <= 0.3: race one scan
   chunk and one SAT seed, verify both against the same class predicate, keep
   the first.  Never sum the estimates.
4. No leak, `r >= 12`: no engine reaches it.  Report UNKNOWN with the bound,
   do not launder a cancellation argument as a result.
5. Mixed corpora: scan the signature with the *smallest* b (cheapest mask),
   verify hits against the others at O(1) hashes each.  HNP evidence ranks by
   `ell*m >= 480` first because its latency is independent of r.

### 9.4 Falsifiers

- A composition beating the minimum of the three single-handle costs at equal
  correctness (would refute "dispatch, don't multiply").
- An r=10 lane solving in less than the model's predicted `T0*2^(10*alpha)`
  conflicts, or failing to solve at twice that -- either shifts alpha and the
  frontier.
- A rewrite whose per-lane cost beats `2**b` enumeration at r=9 by >10x
  (would resurrect SAT for small b).
- A leak corpus with `ell*m >= 480` that the lattice fails, or one with
  `ell*m < 480` that it solves (would move the 480 frontier).
