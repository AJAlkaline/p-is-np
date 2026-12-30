# FLAGS

**Easy mode:** don't memorise anything below.  From `F:\TheOnePiece`:

```
python go.py check          # is the lab self-consistent?
python go.py corpus         # what kind of signer made the real sigs?
python go.py scan           # do those sigs leak? (one command, ~8 min)
python go.py prefix 240     # I know the top 240 bits of d
python go.py key <hex>      # test a candidate private key
```

This file is the reference for when a verb needs tuning.

Three entry points, three different meanings for similar-looking names. This is
the map; when in doubt, use these exact invocations.

```
rfc6979lab/bench.py        synthetic corpora + SAT/lattice experiments
rfc6979lab/real_corpus.py  audit of the real 69,596-signature corpus
d_pipeline.py (root)       older Pirate-King pipeline; conv-A assumptions
```

All `bench` commands now work either way:

```bash
python -m rfc6979lab.bench <cmd> ...      # from F:\TheOnePiece
python bench.py <cmd> ...                 # from inside rfc6979lab\
```

---

## 1. The four numbers people mix up

| flag | belongs to | means | typical |
|---|---|---|---|
| `--m` | corpus, verify, invert, leak, hnp | **how many signatures** are in the instance | 1, 2, 4, 96 |
| `--rounds` | corpus, invert, leak | SHA-256 rounds per compression (1–64) | 9, 12, 16, 64 |
| `--ell` | hnp | **known MSBs of each nonce** (bits of leak per signature) | 4–12 |
| `--top-n` | invert, leak, verify | **known MSBs of the private key `d`** (same for all sigs) | 232–256 |

`--ell` is a leak in `k`.  `--top-n` is a leak in `d`.  They are not comparable
quantities.

Two more that get mixed up:

| flag | means |
|---|---|
| `--counter-bits` | how many bits of the libsecp **grind counter** are free SAT variables (5 default; each signature restarts from 0) |
| `--chunks` | cap on the number of outer **search chunks**; `None` = exhaustive |

`--rounds` also changes **how many compressions** the circuit costs, because
RFC6979 is HMAC-based.  A "round" count is not a "message block" count.

---

## 2. Commands

### Make a corpus

```bash
python -m rfc6979lab.bench corpus \
    --m 96 --rounds 64 --mask 4 --out rfc6979lab/_runs/hnp96
```

- `--mask B --mask-mode truncate`  bug: `k = DRBG mod 2^(256-B)`
- `--mask B --mask-mode filter`    bug: reject `DRBG >= 2^(256-B)`
- `--grind`     requires `--core libsecp` and `--rounds >= 9`
- `--high-s`    turns **off** low-S normalisation
- `--core`      `rfc6979 | libsecp | sha256 | hmac1`

### Solve a corpus (synthetic, with truth available)

```bash
# key recovery: pin the whole DRBG output, leave d free
python -m rfc6979lab.bench invert --core libsecp --rounds 12 --m 2 --pin-counter

# 4-bit leak per signature (top nibble of the effective nonce)
python -m rfc6979lab.bench leak   --core rfc6979 --rounds 8 --m 64 --solver cadical

# amplifier: top T bits of d known, find the rest
python -m rfc6979lab.bench invert --core libsecp --rounds 12 --m 2 \
       --top-n 240 --pin-counter --solver cadical

# consistency check: pinned d, truth nonces -> must be SAT and match
python -m rfc6979lab.bench verify --dir rfc6979lab/_runs/hnp96 --m 1 --solver cadical
```

`invert` always pins the **full DRBG output** (the truth `k_raw`) and leaves `d`
free.  That is `pin_d`/`pin_full` in the API, not the CLI.  It is an inverting
test, not a leak test.

### The amplifier (top bits of `d` known)

```bash
# T = how many HIGH bits of d you have; the low 256-T stay free
python -m rfc6979lab.bench amplifier --core libsecp --rounds 9 --m 1 --top-n 240 --pin-counter

# same thing written the other way
python -m rfc6979lab.bench invert --core libsecp --rounds 9 --m 1 --top-n 240 --pin-counter

# pass the prefix explicitly (right-aligned in T bits).
# 0x57 is this seed's top byte; --top-bits must be consistent with --top-n.
python -m rfc6979lab.bench amplifier --top-n 8 --top-bits 0x57 --pin-counter

# search the grind counter instead of pinning it (32 lanes when counter-bits=5)
python -m rfc6979lab.bench amplifier --top-n 240
```

Read `prefix_agrees` on the build line:

| value | meaning |
|---|---|
| `truth` | no `--top-bits`; prefix taken from the planted key |
| `True` | your prefix agrees with the planted key |
| `False` | your prefix contradicts it -> SAT means the pin is ignored (bug), UNSAT is the correct answer |

**Measured cost curve** (libsecp, `m=1`, `rounds=9`, counter pinned, CaDiCaL;
`vars≈1.71M`, build ≈ 12 s — subtract that for pure solve):

| known top bits | free bits | solve |
|---:|---:|---:|
| 256 | 0 | 12.5 s |
| 248 | 8 | 66.5 s |
| 240 | 16 | 129.6 s |
| 232 | 24 | > 173 s (185 s cap) |
| 224 | 32 | > 173 s (185 s cap) |

Interpretation: a prefix is **not** a leak.  Read the timing as *solver
effort*, not as *bits recovered*:

* `invert`/`amplifier` pin the **whole DRBG output**, so the signature equation
  already determines `d` up to its sign twin.  The known prefix only decides
  which branch to walk and how much of the adder network can be skipped.  It
  is a tie-break, not the source of the key.
* Eight known bits cost 5.3x, not 256x, because CDCL propagates the arithmetic
  instead of enumerating.  But the growth is exponential in *free* bits
  (~x1.2–x2.4 per bit at these widths), so the observed curve is consistent
  with `time ~ 2^(0.3 * free_bits)`, not with polynomial time.
* **Round trap:** at `rounds=9` only 32 bits of `d` reach the hash at all
  (bytes 0,1,2,31 — see `NOTES.md`).  A curve measured there describes a
  32-bit key, so it must not be extrapolated to 256.  Use `rounds>=16`.

The yes/no controls are also verified: a correct explicit prefix gives `SAT,
d_match=True`; flipping one bit gives `prefix_agrees=False` and `UNSAT` in
7.3 s (rounds=9, m=1).  So the pinned bits really are constrained, and a
verbose “SAT” is never a silently-ignored prefix.

### Derive (closed form, no solver)

```bash
# a corpus.save directory: rounds/core/mask read from meta.json
python -m rfc6979lab.derive --corpus _runs/c8 --full --verify-all

# a bare JSONL of r,s,z: say the model yourself
python -m rfc6979lab.derive --corpus sigs.jsonl --rounds 8 --core libsecp --full

# 64-round file: a sampled scan, with an honest ETA, never terminates usefully
python -m rfc6979lab.derive --corpus sigs.jsonl --rounds 64 --max-tried 200
```

The mask (`visible key bytes`) is **detected**, not assumed: the tool flips one
key byte at a time and keeps the positions that move the nonce, then re-checks
it on independent probes. Cost is `2**bits` HMAC chains, `bits = 8 *
len(mask)`; `--full` scans the image, `--seeded HEX` tries one class,
`--max-tried N` samples. A planted key in `meta.json` seeds automatically.

### Hybrid dispatch (which engine, and why)

```bash
python -m rfc6979lab.hybrid table          # cost table at alpha=state
python -m rfc6979lab.hybrid frontier       # same, as a grid over alpha
python -m rfc6979lab.hybrid explain --rounds 10 --ell 8 --m 80 --budget 3600
python -m rfc6979lab.hybrid run --corpus DIR --profile gpu --budget 600
```

Rules: any leak with `ell*m >= 480` -> lattice (round-independent); else
`r <= 9` -> scan; else SAT if the fitted `alpha` is below the printed
crossover, otherwise `unknown` (it prints the number instead of hiding it).
`--budget` turns a too-slow answer into `sniff` (exit 1): plan, do not start.
`fixedpoint.py` is the alpha instrument (`lane`, `sweep`, `alpha`).

### Lattice from a corpus

```bash
python -m rfc6979lab.bench hnp --dir rfc6979lab/_runs/hnp96 --m 80 --ell 6
```

- `--m` here is the number used *out of* the corpus (capped at its length)
- `--ell` counts top bits of the nonce; `ell=4` on a truncate-mask corpus is
  really a **1-bit** leak (prefixes are only `0` or `15`)
- `--mode prefix` (default) for known MSBs, `--mode abs` for a centred bound
- `--tries` is Babai randomisation; more tries, slower, slightly better

Frontier measured: `ell * m >= ~480`; 80×6 works, 64×6 fails, 64×8 works.

### Audit the real corpus

```bash
python -m rfc6979lab.real_corpus stats      # fingerprint: low-S/low-R/dups
python -m rfc6979lab.real_corpus verify     # is XQ the signer pubkey?
python -m rfc6979lab.real_corpus scan --kind msb --max 8
python -m rfc6979lab.real_corpus scan --kind lsb --max 128
python -m rfc6979lab.real_corpus scan --kind factors
python -m rfc6979lab.real_corpus convention --d <hexkey> --sample 500
```

`--max` is a **bit width**, not a count:

- `--kind msb --max 8`  tries bound widths `2^2 … 2^8`
- `--kind lsb --max 128` tries divisibility by `2^3 … 2^128`
- `--kind factors`      ignores `--max`; uses the fixed prime list with the
  exact bound `B = N // q`

`convention --d` is the one to run the moment you have a candidate key: it
scores libsecp-grind / libsecp-c0 / standard-RFC6979 / noble / conv-A on the
same 500 rows, prints the grind-counter histogram, and checks the sign.

### d_pipeline (older, conv-A)

```bash
python d_pipeline.py --top-bits <hex> --T 248     # amplifier
python d_pipeline.py --verify 0x<hex>            # gates only
```

`--T` there is the **number of known high bits**, so it enumerates `2^(256-T)`
lanes.  Read the caveats below before trusting it.

---

## 3. Known traps

1. **`--T` is not `--top-n`.**  `d_pipeline`'s `T` counts known *high* bits;
   `bench`'s `--top-n` counts the same thing but takes the prefix right-aligned
   in `--top-bits`.  For 8 known bits, `--T 8` is a 2^248 enumeration and
   `--top-n 8` is the same problem stated as a SAT instance.

2. **`--top-bits` is right-aligned.**  `--top-n 8 --top-bits 0x2b` means `d`
   starts with `10101011`.  If you paste the *whole* 64-hex prefix instead,
   pass only its leading `top_n/4` hex digits (the code masks, so a full-width
   value would silently pin the *low* bits — hence the check below).
   `bench` prints `prefix_agrees` for exactly this reason: `truth` means no
   prefix was supplied, `False` means yours contradicts the planted key, and
   `False` + SAT is the genuine "the solver ignored my prefix" alarm.  A
   `--top-bits` without `--top-n` is an error, not a default.

3. **`d_pipeline`'s gate rejects the true key on a low-S corpus.**
   Its lane test is `(s*conv_a_k(d,z) - r*d - z) % N == 0` with the published
   `s`.  With low-S normalisation, the raw nonce satisfies that only when
   `s` was not flipped; the other half needs `N-k`.  The lab circuit handles
   this (`effective_nonce` sign mux).  `d_pipeline` does not.  Expect zero
   survivors from a correct `d`, not because the key is wrong but because the
   gate is.

4. **`conv_a_k` has no grind counter.**  Fixed zero extra-data is low-R only
   ~half the time; the real corpus is 100% low-R.  Any candidate that has to
   reproduce the real corpus must model the libsecp data32 counter
   (`--core libsecp --counter-bits …`).

5. **`--rounds` below 9 hides the counter.**  The libsecp LE32 counter lands in
   the 8th 32-bit word of the seed, which a truncated SHA never reads.  All
   counters give the same nonce, so `--grind` is vacuous; `corpus.make` now
   raises rather than looping to `max_c`.

6. **`--m 1` leaves a sign twin.**  The linear tail `s*k_eff = z + r*d` admits
   `(d, +k)` and `(d', -k)`; one signature therefore has two solutions.  Use
   `--m 2` when you want a unique key, and `--m 1` only for speed probes.

7. **`verify` needs the corpus' own `--rounds`.**  It is read from
   `meta.json`; passing a different one builds a different circuit and the
   truth nonces will not match.

---

## 4. Recommended invocations

```bash
# 1. fingerprint and audit the real corpus (cheap, do first)
python -m rfc6979lab.real_corpus stats
python -m rfc6979lab.real_corpus verify
python -m rfc6979lab.real_corpus scan --kind msb --max 8
python -m rfc6979lab.real_corpus scan --kind lsb --max 64
python -m rfc6979lab.real_corpus scan --kind factors

# 2. the synthetic model that matches it
python -m rfc6979lab.bench corpus --m 96 --rounds 64 --mask 4 \
       --mask-mode truncate --grind --core libsecp --out rfc6979lab/_runs/lib96
python -m rfc6979lab.bench hnp --dir rfc6979lab/_runs/lib96 --m 80 --ell 6

# 3. does the circuit agree with the model?  (must be SAT with d_match)
python -m rfc6979lab.bench verify --dir rfc6979lab/_runs/lib96 --m 1 --pin-counter

# 4. the amplifier: is a known prefix worth anything?
python -m rfc6979lab.bench invert --core libsecp --rounds 12 --m 2 \
       --top-n 240 --pin-counter

# 5. the honest inversion problem (free d, free counter)
python -m rfc6979lab.bench invert --core libsecp --rounds 12 --m 2 --chunks 20000
```

Result line to read (shape, not values):

```
result,solver=cadical,sat=SAT,sec=…,leaks=…,truth=…,d_match=True
       c=[…] c_true=[…] c_match=True
```

`d_match=True` on `invert` means the solver **found the key**, not merely a
model; treat it as the real event.  `sat=UNKNOWN` with `--chunks` is a budget
stop, not a verdict.
