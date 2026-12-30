# VERIFY — reproduction sheet

Three levels. §1 is 2 minutes and checks the tree is intact. §2 is 15 minutes
and re-derives the empirical claims. §3 is the experiment that would test the
one numerical prediction (E2).

Every command is run from `deadman/` unless it says otherwise. Python 3.11,
`pysat` (CaDiCaL 1.9), `numpy`; Lean 4.36 via `elan` for §2c only.

---

## 0. Integrity (10 s)

```bash
sha256sum -c MANIFEST.sha256            # or: shasum -a 256 -c
```

Expect: one `OK` line per file, no `FAILED`. If `MANIFEST.sha256` itself is
suspect, the bundle hash is quoted in `corpus/README.md` §4 and in the release
note; a manifest cannot vouch for itself.

---

## 1. Fast path (2 min)

### 1a. The corpus is one key, and it is canonical

```bash
cd lab
python -m rfc6979lab.real_corpus stats
```

Expected first lines (sample has 2,048 rows; the shipped full-corpus hashes
are in `../corpus/README.md`):

```
n=2048 unique_r=2048 unique_z=2048
low_S(s<=N/2)=2048 (100.000%)
low_R(r<2^255)=2048 (100.000%)  r<P/2=2048
```

Two rates at 100% are the finding. On an honest RNG the expected values are
~50% and ~50%; the probability of both saturating is `≈ 2^-4096`, i.e. the
signer is not sampling nonces and then normalising — it *searches*.

### 1b. The public key really is the signer

```bash
python -m rfc6979lab.real_corpus verify --sample 64
```

```
verify XQ parity 0: 64/64
```

Parity 1 gives `0/64`. Standard ECDSA verification
`R = z/s·G + r/s·Q`, `R.x mod n == r`.

### 1c. Three pillars agree

```bash
python go.py check            # ~90 s
```

```
  circuit  rfc6979  rounds=4   solved=yes  key_recovered=yes  counter=[0]
  circuit  libsecp  rounds=9   solved=yes  key_recovered=yes  counter=[0]
  circuit  sha256   rounds=2   solved=yes  key_recovered=yes  counter=[0]
  lattice  64 sigs x 8-bit leak        key_recovered=yes

  VERDICT: all three pillars agree
```

Pillar 1: an HMAC/RFC-6979 circuit recovers a planted key from a pinned output.
Pillar 2: the same circuit under the `libsecp` seed convention, with the grind
counter modelled. Pillar 3: the HNP lattice recovers a key from 8-bit nonce
leaks. If any pillar fails, the rest of this document is describing a different
program.

### 1d. The Lean file compiles and says what we claim

```bash
cd ../proof && lean Quotient.lean
```

Expected (exactly; warnings should be absent):

```
'QuotientLab.witness_from_decisions' depends on axioms: [propext, Quot.sound]
'QuotientLab.witnessOf_spec' depends on axioms: [Classical.choice]
'QuotientLab.unique_not_lossy' does not depend on any axioms
'QuotientLab.pad_equiv' depends on axioms: [propext]
'QuotientLab.pad_lossy' depends on axioms: [propext]
```

---

## 2. Full path (15 min)

### 2a. The leak scans are null

The point of these is *not* that a key appears; it is that no family the
literature would try first fires. Run each; all output lines must read `null`.

```bash
cd lab
python -m rfc6979lab.real_corpus scan --kind msb --max 8      # ~2 min
python -m rfc6979lab.real_corpus scan --kind lsb --max 32     # ~30 s
python -m rfc6979lab.real_corpus scan --kind factors          # ~4 min
```

If a line says `HIT`, stop: the printed `d` must reproduce `r,s` on every row
and satisfy `d*G = (XQ, ·)`. The audit's claim is "no HIT", not "no key could
exist".

### 2b. The amplifier curve

```bash
cd lab
python -m rfc6979lab.bench amplifier --core libsecp --rounds 9  --m 1 --top-n 240 --pin-counter
python -m rfc6979lab.bench amplifier --core libsecp --rounds 9  --m 1 --top-n 248 --pin-counter
python -m rfc6979lab.bench amplifier --core libsecp --rounds 16 --m 1 --top-n 256 --pin-counter
```

Read `sec=` on the `result` line (build time is printed separately and is not
part of it). Reference values on a 2020-era laptop:

| rounds | top-n (known high bits) | free bits | solve | conflicts |
|---:|---:|---:|---:|---:|
| 9 | 256 | 0 | 12.5 s | 1,030 |
| 9 | 248 | 8 | 66.5 s | — |
| 9 | 240 | 16 | 129.6 s | — |
| 16 | 256 | 0 | 27.5 s | — |

Do not extrapolate: see `analysis/MEASUREMENTS.md` §2 for what the curve does
and does not say.

### 2c. The round-trap

```bash
cd lab && python - <<'PY'
import hashlib
from rfc6979lab.sha256_cnf import libsecp_rounds_py
d = int.from_bytes(hashlib.sha256(b"probe-key").digest(), "big")
z = b"\x11" * 32
for r in (9, 10, 12, 16, 64):
    base = libsecp_rounds_py(d, z, b"\x00"*32, r)
    live = [i for i in range(256)
            if libsecp_rounds_py(d ^ (1 << i), z, b"\x00"*32, r) != base]
    print(f"rounds={r:3d}  key-bits-with-effect={len(live):3d}")
PY
```

Expected:

```
rounds=  9  key-bits-with-effect= 32
rounds= 10  key-bits-with-effect= 64
rounds= 12  key-bits-with-effect=128
rounds= 16  key-bits-with-effect=256
rounds= 64  key-bits-with-effect=256
```

This single table is the correction to every "SHA-256 is hard, therefore
nothing" intuition in this bundle, and it is why the amplifier rows above are
labelled by `rounds` and by *free key bits*, never by "bits of security".

### 2d. The One Piece interface has no slack

```bash
cd lab && python - <<'PY'
import hashlib
from rfc6979lab.crypto import N, G, ec_mul
d = int.from_bytes(hashlib.sha256(b"probe-key").digest(), "big") % (N - 1) + 1
x0, _ = ec_mul(d, G)
ds = [bin(ec_mul((d ^ (1 << b)) % N, G)[0] ^ x0).count("1") for b in range(256)]
print("mean", sum(ds)/256, "min", min(ds), "max", max(ds), "inert", ds.count(0))
PY
```

```
mean 128.2 min 110 max 153 inert 0
```

No bit position survives `d ↦ dG`; there is nothing to collide.

---

## 3. The one experiment worth running next (30 min)

Prediction **E2** (`WHATS-PROVEN.md`): the pruning knee of truncated SHA-256
moves at `≈ 2.7` bits of free key per round. At `r = 9` the measured knee is
between 16 and 24 free bits (B8: 16 → 129 s, 24 → >173 s at a 185 s cap).

Test at `r = 16`, where all 256 key bits are read:

```bash
for T in 256 248 240 232 224 216 208 200; do
  echo "T=$T"
  timeout 3600 python -m rfc6979lab.bench amplifier \
      --core libsecp --rounds 16 --m 1 --top-n "$T" --pin-counter
done
```

Plot `log2(solve)` against `256−T`. E2 predicts the knee near `256−T ≈ 43`
(i.e. around `T = 213`); anything in `[40, 48]` counts as a pass, a knee below
40 or above 60 kills E2. Record the numbers in `analysis/MEASUREMENTS.md` §3
*with the cap that was used* — censored points are data, but only if labelled.

The same sweep at `r = 20` (still all 256 bits read, more diffusion) is the
stronger form of the test: if the knee does not move, `w(r)` is a property of
the *read schedule*, not of the number of rounds, and E2 should be restated as
`w = 256` above saturation. Either outcome is a real result; the current
bundle does not contain it.

---

## 4. If a line differs

`MANIFEST.sha256` distinguishes three cases:

| symptom | reading |
|---|---|
| `sha256sum -c` reports `FAILED` | the tree was edited *after* packaging; the edit is the finding |
| hashes pass, a number differs | environment (CPU, solver version) — re-run §1c first; only conflicts are environment-stable |
| hashes pass, an *axiom* line differs | toolchain or Lean version changed; `proof/LEAN.md` §3 pins the expected line |

Do not "fix" a discrepancy silently. Append it to `analysis/MEASUREMENTS.md`
§6 (`Deviations`) with machine, date, and the command; the ledger is the
artifact, not the table.
