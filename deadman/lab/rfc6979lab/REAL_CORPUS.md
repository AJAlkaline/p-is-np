# Real-corpus RFC6979 audit

Corpus: `F:\TheOnePiece\collect2_state.jsonl`, **69,596** rows, one key.
Tool: `python -m rfc6979lab.real_corpus ...` (new, in this directory).

## Identity

Target public key from `verify_d.py` / `d_pipeline.py`:

```
XQ = 79f7ebdbcdcc8813d2f2dc4b08ff9408567c4a75d516dfb788c9cce2d6a085f2
Q  = 02 || XQ                       # parity even
```

`verify` (500-row sample, standard ECDSA verification `R = z/s G + r/s Q`):

```
XQ parity 0 : 500 / 500
XQ parity 1 :   0 / 500
```

So the rows are genuine secp256k1 signatures under a single key with that
x-coordinate.  (This also confirms `sign(s)`, not a corrupted corpus.)

## Signer fingerprint

`stats` on collect2 vs the separate 741-row `whale_sig_corpus.json`:

| property | collect2 (69,596) | whale (741) |
|---|---:|---:|
| unique `r` | 69,596 | 741 |
| unique `z` | 69,596 | 741 |
| `s <= N/2` | **69,596 (100%)** | 366 (49.4%) |
| `r < 2^255` | **69,596 (100%)** | 376 (50.7%) |
| `r < P/2` | 69,596 (100%) | 376 (50.7%) |
| r bit lengths | 238..255 | 251..256 |
| z bit length max | 256 | 256 |
| heights | modern | 202,865..204,943 (2012) |

Interpretation:

* collect2 = **Bitcoin Core / libsecp256k1 convention**:
  deterministic RFC6979-style HMAC-DRBG with a retry/extra-entropy **low-R
  grind** and low-S normalization.
* whale = pre-RFC6979 era: ~50/50 high/low S and ~50/50 high/low R, consistent
  with OpenSSL random nonces, not with a grind/normalize wallet.  Do not use
  the whale file as a convention control for collect2.
* No repeated `r` → no nonce reuse; no repeated `z` → no duplicate-message
  nonce reuse; no key-reuse fault attack available.

The 100% low-R rate is the strongest single clue.  A correct uniform nonce
`k` gives `x(kG) < P/2` with probability 1/2; 69,596/69,596 is impossible
without a grind/retry loop (or a collection filter).

## Deterministic-bug scans

The leaky-nonces `deterministic_nonce_attack` family tests exactly the useful
cases: correct RFC6979 has no leak, but a truncation/shift/divisibility bug is
noise-free and recoverable with near-minimal signatures.  The lab HNP extractor
was run on the real corpus under those hypotheses.

For `s*k = z + r*d (mod N)`, let `t = r/s`, `u = z/s`.

* **MSB leak**: `k = 2^e * x` or `|k|_n < 2^(256-e)`.
  Transform `(t,u) -> (t,u)` and require a centered bound of `2^(256-e)`.
* **LSB leak**: `k` divisible by `2^e` (left shift / rounded arithmetic).
  Divide the relation by `2^e`: `(t,u) -> (t*2^-e, u*2^-e)`, bound
  `x < 2^(256-e)`.
* **Divisibility by q**: same, divide by `q`; exact bound `B = floor(N/q)`
  (the effective leak is `log2(q/2)` because the sign of `x` is not public).

All scans below returned **null** (no candidate satisfied the full corpus and
`dG.x == XQ`):

```
MSB bound bits  254 (m700) 253 (450) 252 (260) 251 (240) 250 (230)
                248 (220) 244 (200) 240 (180)       -> null
LSB exponent e  3..128 (m 32..226, e=1 is trivial)   -> null
q divisibility  3,5,7,9,11,13,17,31,65,257,1021,65537 (m=64..793) -> null
```

Observations:

* For `e=1` the centered bound covers (almost) the whole scalar range, so it is
  information-free; `e=2` was covered by the MSB bound at 254.
* The `q=3` result from an early scan using the power-of-two bound was a
  rounding artifact: `2^255 > N/2` made the test vacuous and returned an
  arbitrary `d`.  With the exact bound `B = floor(N/3)` and `m=793` it is null.
* z is full-width uniform (top bit 0 about half the time), so there is no
  message-hash degeneracy driving the scan.

## Conclusion

The real corpus behaves like a **correct deterministic RFC6979-HMAC-DRBG with
Bitcoin-Core low-R grinding and low-S normalization**:

* no nonce reuse / message reuse,
* no small, truncated, shifted, rounded, or divisible nonces,
* no MSB or LSB container of usable width,
* no bias visible as a low-bit structure.

Therefore the deterministic-nonce leak attacks have nothing to lock onto.
Determinism helps only if the derivation itself is buggy (truncation/masking),
or if a fault/reuse exposes two signatures with the same `k`.  Neither is
present.  Key recovery from this corpus is the generic problem: invert the
HMAC-DRBG map `z -> k` for fixed `d`, or solve `dG = Q`; it is not a lattice /
FFT problem.

## A convention bug worth flagging in `d_pipeline.py`

`d_pipeline.conv_a_k(d,z)` returns a positive scalar and

```python
gate1: (s*k - r*d - z) % N == 0
```

uses the **published low-S** `s` from the real corpus.  With low-S
normalization, the raw-DRBG nonce `k` satisfies the equation only for the
unflipped half of signatures; the flipped half satisfies it with `N-k`
(the effective nonce).  Since collect2 is 100% low-S, a positive raw
`conv_a_k` can match at most ~half of the rows.  A genuine all-rows check has
to include the sign selector:

```
s * (+-k_eff) == z + r*d (mod N)
```

The lab circuit does this (`circuit.effective_nonce`); `conv_a_k(d,z)` as
written does not.  Likewise, `conv_a_k` with fixed `adata=0` has no grind
counter, so its `x(kG)` is low-R only ~1/2 of the time, whereas the corpus is
100% low-R.  Both fingerprints point at the standard libsecp grind
`seed = d || z || (LE32(c) || 0^28)` with the low-S sign, not at the fixed
`conv_a_k` message.  This matters for the stage-3 window/carry construction:
the raw nonce table is plausible only after the sign and grind counter are
included.

## Reproduce

```bash
python -m rfc6979lab.real_corpus stats
python -m rfc6979lab.real_corpus verify
python -m rfc6979lab.real_corpus scan --kind msb   --max 8
python -m rfc6979lab.real_corpus scan --kind lsb   --max 128
python -m rfc6979lab.real_corpus scan --kind factors
```

`scan --tries` and `--seed` control the Babai randomisations; `--limit` first
rows if you want a quick smoke test.  The exact-bound divisibility path calls
`hnp._cvp(..., B=N//q)` directly.
