> Real-corpus audit: `REAL_CORPUS.md`.  Engine dispatch: `hybrid.py` --
> `python -m rfc6979lab.hybrid table|frontier|explain|run`; alpha probe:
> `fixedpoint.py`.  See `analysis/MEASUREMENTS.md` section 9.

**Easy mode:** don't memorise anything below.  From `F:\TheOnePiece`:

```
python go.py check          # is the lab self-consistent?
python go.py corpus         # what kind of signer made the real sigs?
python go.py scan           # do those sigs leak? (one command, ~8 min)
python go.py prefix 240     # I know the top 240 bits of d
python go.py key <hex>      # test a candidate private key
```

This file is the reference for when a verb needs tuning.

# rfc6979lab — current state and measurements

> Flag reference: `FLAGS.md` (one page; `--m` vs `--ell` vs `--top-n` are the
> three numbers people keep confusing).  Real-corpus audit: `REAL_CORPUS.md`.
>
> Amplifier flag (added): `invert|leak|verify --top-n T [--top-bits 0xHEX]`
> pins the T most-significant bits of `d` and leaves the low `256-T` free.
> `--top-bits` is the prefix **right-aligned** in T bits; omit it to take the
> truth prefix.  The build line prints `prefix_agrees=` so a misaligned or
> contradictory prefix is visible immediately instead of looking like
> hardness.  `amplifier` is an alias for `invert --top-n` that requires the
> flag.

### Which bytes of `d` the hash even reads (the round-truncation trap)

`rounds` truncates each SHA-256 compression to its first `rounds` rounds.  A
message word `W[t]` is first consumed in round `t`, so a truncated compression
**never reads** words past its round count.  Flipping one bit of `d` in each
byte position and asking whether the nonce changes gives, exactly:

| rounds | d-bytes that affect the nonce | effective key size |
|---:|---|---:|
| 9 | 0, 1, 2, 31 | **32 bits** |
| 10 | 0–6, 31 | 64 bits |
| 11 | 0–10, 31 | 96 bits |
| 12 | 0–14, 31 | 128 bits |
| 16 | all 32 | 256 bits |

Why bytes 0–2 and 31: the HMAC inner message is `ipad(64) || V0(32) || 0x00 ||
d(32)`, so `d` begins one byte into word `W8`.  At `rounds=9` word `W8` (bytes
0–2) is the last word read.  Byte 31 reappears as `W0` of the *next* block,
which is also truncated to 9 rounds.

**Consequence.** An `amplifier`/`prefix` experiment at `rounds=9` is a 32-bit
key experiment wearing a 256-bit costume.  It says nothing about 256-bit
recovery, and its timings cannot be used to argue anything about P vs NP.
Use `rounds>=16` (all bytes visible) for any claim about a 256-bit key.

### Per-bit sensitivity (not just per-byte)

Flipping **one bit** of `d` at a time, at the same `z`:

| rounds | d-bits with any effect | of 256 | avalanche (output bits changed / flip) |
|---:|---:|---:|---:|
| 9 | 32 | 12.5% | 126.8 |
| 10 | 64 | 25% | 127.3 |
| 12 | 128 | 50% | 128.7 |
| 16 | 256 | 100% | 128.3 |
| 24 | 256 | 100% | 127.4 |
| 32 | 256 | 100% | 127.2 |
| 64 | 256 | 100% | 127.9 |

Two facts, in that order:

1. **Which bits** are visible depends only on how many message words the
   truncated compression has *read*. `W[t]` is first read in round `t`, and `d`
   occupies 8 words of the seed (`W8..W15` of one block, plus `d[31]` leading
   the next block). So the visible set grows by **exactly 32 bits per round**
   (with the `d[31]` straggler) until it saturates at round 16. At rounds=9 the
   visible set is `{bits 255..232} ∪ {bits 7..0}` — the top 3 bytes and the
   bottom 1 byte. The middle 224 bits are **absent from the computation**, not
   merely scrambled.
2. **Once visible, always mixed.** The avalanche column is ~128/256 at every
   stage, including rounds=9. A visible bit is fully diffused; the missing
   input words are simply never read.

That is the whole "only a few bytes matter" phenomenon, and it is a property
of the *truncation*, not of the key: at 64 rounds all 256 bits are read and
every one of them has the same 128/256 avalanche. There is no privileged
subset of a real secp256k1 key.

Why the missing bits do not make recovery easy: the signature equation
`s*k = z + r*d (mod n)` still ties **all** of `d` to the (known) nonce. The
truncated hash only checks the 32 visible bits; the other 224 are pinned by
a 256-bit modular multiplication. So the composed problem is

    collisions(hash) ∩ solutions(arithmetic)  =  2  (the low-S sign twin)

i.e. the visible-bits fact removes work from *searching*, never from
*determining*. In the benchmark the nonce is given, so `d` is determined by the
equation and the prefix merely steers the search — which is why 8 known bits
still "succeeds" (given time) while being worth almost nothing.

### Amplifier calibration (libsecp, m=1, rounds=9, counter pinned)

How much does knowing the top `T` bits of `d` actually buy?

| T (known high) | free bits | solve | vs 0 free |
|---:|---:|---:|---:|
| 256 | 0 | 12.5 s | 1× |
| 248 | 8 | 66.5 s | 5.3× |
| 240 | 16 | 129.6 s | 10.4× |
| 232 | 24 | >173 s (185 s cap) | >14× |
| 224 | 32 | >173 s (185 s cap) | >14× |

Build of the CNF is ~11–14 s and is *excluded* from “solve”; both numbers are
reported so the reader can see which dominates.


How much does knowing the top `T` bits of `d` actually buy?

| T (known high) | free bits | solve | vs 0 free |
|---:|---:|---:|---:|
| 256 | 0 | 12.5 s | 1× |
| 248 | 8 | 66.5 s | 5.3× |
| 240 | 16 | 129.6 s | 10.4× |
| 232 | 24 | >173 s (185 s cap) | >14× |
| 224 | 32 | >173 s (185 s cap) | >14× |

Build of the CNF is ~11–14 s and is *excluded* from “solve”; both numbers are
reported so the reader can see which dominates.

Brute-force 2^8 lanes would be ≈ 3200 s, and 2^24 lanes would be ≈ 2.3 years.
The measured 5.3× / 10.4× is therefore **far** below enumeration: CDCL
refutes wrong lanes by conflict, and each refutation is cheap relative to
propagating a correct lane.  But the growth is still real — roughly ×2 per
8 free bits at these widths — so:

* **8 known bits is not a leak.**  248 free bits remain; the circuit does not
  become tractable.
* **A prefix starts paying in the last ~24–32 bits**, where “solve” is
  minutes rather than a wall.
* **232 and 224 both exceed the 185 s cap** at `rounds=9, m=1` (exact values
  not yet measured — the exponential is in free bits, not in the prefix, so
  the practical statement is about free bits, not about T).

The correct claim for stage 3 is therefore: *a window pass that leaves ≤ 24
unknown bits of `d` is amplifiable; one that leaves 200 is not, no matter how
many separate prefixes it produces.*  (A longer-cap run at T = 232/224
would replace the caps with measurements; it competes for CPU with the
easy-mode `go.py check`, so it is deferred.)


## Circuit model invariants (fixed)

The corpus signer applies the nonce bug *before* signing, and low-S normalization
*after* signing.  The CNF therefore has to expose the **effective nonce**:

```
raw      = RFC6979/HMAC-DRBG output (256 bits)
k_masked = raw mod 2**(256-mask_bits)          # truncate bug
         = raw, accepted iff top bits 0        # filter bug
s0       = k_masked^-1 (z + r d) mod n
s        = min(s0, n - s0)                     # low-S
k_eff    = +- k_masked                         # sign forced by s
```

`circuit.effective_nonce` implements this: the discarded high bits are either
ignored (truncate) or constrained to 0 (filter), and one fresh selector bit
muxes `k_masked` with `n - k_masked`.  The tail is

```
s*k_eff + n^2 = z + r*d + q'*n ,   0 <= q' < 2n   (width 524, q' 258 bits)
```

A pinned-key check is SAT for both low-S branches and both bug modifiers; an
unpinned signature has ~2 d-solutions (the sign selector), and `m >= 2`
intersects them to one.  `filter` additionally models rejection-sampling
retries: earlier DRBG outputs get a "not all zero" clause and the signer uses
the c-th output.

Harness fixes made while validating this:

* `bench._build_and_solve` now forwards `pin_full` (it was silently dropped).
* `corpus.save/load` round-trips booleans (`flipped`, `small`) and types; both
  make-rows and loaded-rows are accepted by the circuit (`as_int`).
* `bench verify`/`hnp` no longer pass loaded ints to `int(x, 16)`.
* truth nibbles use `format(..., '04b')` (`%04b` is not Python).

## Nonce-inversion frontier (CaDiCaL 1.9, m=1, full nonce pinned, no tail)

`--no-tail` removes the ECDSA/XOR tail.  Then only "some preimage of the pinned
DRBG output" is required, and for few SHA rounds collisions are abundant, so
this deliberately measures the *truncated-hash* difficulty (not the planted d):

| core | rounds | solve |
|---|---:|---:|
| sha256 (1 compression) | 2 | 0.13 s |
| sha256 | 3 | 0.81 s |
| sha256 | 4 | > 45 s |
| sha256 | 5-6 | > 45 s |
| rfc6979 stream (22 compressions) | 1 | 0.14 s |
| rfc6979 stream | 2 | 1.54 s |
| rfc6979 stream | 3 | 2.30 s |
| rfc6979 stream | 4 | 19.3 s |
| rfc6979 stream | 5 | 43.5 s |
| rfc6979 stream | 6 | 5.1 s (instance-dependent) |
| rfc6979 stream | 8 | 7.9 s |

Solve time is not strictly monotone in `rounds`: each seed/round count gives a
different HMAC chain and a different SAT search tree.  What scales is the
number of **compression calls x rounds** and the reachable collision set.

Adding the tail (still `m=1`) makes the instance a fixed-point problem

```
d = (s * (+- DRBG(d) mod 2^(256-mask_bits)) - z) / r  (mod n)
```

so almost all weak-hash collisions disappear; only the planted d (and its
sign-twin) remains.  These are the meaningful "true preimage" timings; they are
much larger than the `--no-tail` table: sha256 r=2 and rfc6979 r=1 both exceeded
a 300 s cap on 1.2-1.4M variable circuits (4.3-4.5M clauses).  Full-round tail
inversion is the open SAT frontier, not a circuit-encoding bug.  The tail
affine constraint eliminates the weak-hash collision freedom that makes the
no-tail instances easy.

## HNP / lattice path

Corpus: seed 0, 96 signatures, full 64-round stream, truncate bug at
`mask_bits=4` (`_runs/hnp96`).  Effective nonces are `0` or `n - k_masked`, so
the published top prefix is `0` or `15`.  Thus **ell=4 is a 1-bit leak per
signature**, even though it looks like 4 bits.

| m | ell | result |
|---:|---:|---|
| 96 | 4 | fail |
| 96 | 5 | fail |
| 96 | 6 | ok |
| 64 | 6 | fail |
| 80 | 6 | ok |
| 64 | 8 | ok |
| 96 | 8, 12 | ok |

Frontier at this corpus is around `ell * m >= 480`: 80x6 works, 64x6 fails;
64x8 works.  `hnp` uses the d-eliminated CVP lattice and validates candidates
exactly, so the reported `ok` also sets `match=True`.

For the filter bug the effective nonce is the accepted raw output, but the
retry count `c` changes which DRBG output is used.  `hnp` consumes truth
`k_eff`, so it is unaffected; the SAT circuit models retries.

## Practical recommendations

* Use `mask_mode=truncate` for SAT experiments: no DRBG retry index is needed.
  For `filter`, enumerate the retry count or pin it from truth.
* `m >= 2` for SAT key recovery; a single signature leaves the low-S sign twin
  (equivalently ~2 d solutions), which `m >= 2` kills.
* HNP is dramatically cheaper than SAT when a real prefix leak exists: the
  same 64-round corpus that SAT struggles to invert at tail level is recovered
  by the lattice at `ell>=6, m>=80`.
* The honest no-leak corpus (`mask_bits=0`, low-S only) has no HNP bias beyond
  the 1-bit sign twin; SAT is the only exact extraction path there.

Bench commands used:

```
python -m rfc6979lab.bench corpus --m 96 --rounds 64 --mask 4 --out rfc6979lab/_runs/hnp96
python -m rfc6979lab.bench hnp    --dir rfc6979lab/_runs/hnp96 --m 80 --ell 6
python -m rfc6979lab.bench invert --core rfc6979 --rounds 5 --m 1 --solver cadical --no-tail
python -m rfc6979lab.bench verify --dir rfc6979lab/_runs/smoke8 --rounds 8 --m 1 --solver cadical
```
