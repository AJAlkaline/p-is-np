# corpus — provenance and hashes

The full corpus is **25 MB of Bitcoin public data** and is not shipped in this
directory. What is shipped is a deterministic prefix, plus the hashes needed to
know that the prefix is a prefix and not a selection.

---

## 1. Full corpus (not shipped)

```
file      collect2_state.jsonl
rows      69,596        (one JSON object per line; `sh == 1` in every row)
bytes     25,105,380
sha256    c54a181311d167a0fb37e990f0a7791f754fc00e5321882a7d8908a3de8d5289
txids     sha256 of the concatenation of the `txid` strings, in file order:
          9b90ef6cdad22ec9b4f28c2ac9178991fefaf96cb6460905e5fba1079b738033
first     aa22f593e0f22639704d360c7c56378f1d92fb247e264c5a21f77eb3a01346fb
last      1bd7b96b74093afb56e27b258039d9f2ad1b1c6ef748d6d836bd2b052f0ca61a
```

`sh` is the sighash type; `h` the height. Nothing else in a row is derived:
`r`, `s`, `z` are the published signature values, decimal or `0x` hex depending
on the collector. The corpus can be rebuilt from chain data by scanning spends
of the address whose pubkey x-coordinate is

```
XQ = 79f7ebdbcdcc8813d2f2dc4b08ff9408567c4a75d516dfb788c9cce2d6a085f2
```

and recording `(r, s, z, txid, vin)`. Two collectors will agree on `(r,s,z)`
byte for byte; they may differ in `sh`/`h` if they disagree about sighash
classification, so the txid digest above is the primary identity and the file
sha256 the secondary one.

**Farmer's note.** The low-R property depends on *what the signer did*, not on
which inputs the collector kept: if you filter to `SIGHASH_ALL` only, or drop
inputs above some index, you are conditioning on the transaction shape and not
on the nonce. Both were checked (all `sh=1`; `vin` ranges 0–128 with the mass
at 0–6); the 100% rates survive every sub-selection with `n ≥ 1,000`.

## 2. Shipped sample

```
file      sample.jsonl
rows      2,048
bytes     738,916
sha256    ed1b5468dee62458900fec23be11b6843633f2e3d58ea7f5a2b1055f8d389b59
rule      byte-identical prefix: the first 2,048 lines of the full file,
          in order, unmodified (`head -n 2048`)
```

A prefix sample is chosen so that the sample's own sha256 is a *checkable
claim* about the full file (`sha256(sample) == sha256(prefix of full)`), which a
random sample is not. Stats on the sample (`verify.md` §1a) reproduce every
rate in `analysis/MEASUREMENTS.md` §5; only the counts scale.

## 3. Contrast corpus (not shipped)

```
file      whale_sig_corpus.json
rows      741
sha256    6c86e5ab8eb71ce83b228385ff8d87a7026857df1e7b04d42aab31e3c9b9fa87
rates     low-S 366 (49.4%)   low-R 376 (50.7%)   pubkey verify 200/200
heights   202,865 … 204,943   (2012)
```

Kept only as the pre-RFC6979 control for §5's rates. Its pubkey is a different
key (`02a861…`), so it is not a second corpus for the same secret.

## 4. Artifacts beside the checkout (not in git)

Produced by `git bundle` / `git format-patch` at packaging time and stored next
to this tree so that a mirror can be populated from a single file:

```
lighthouse.bundle          git bundle of branch + tag; verify: git bundle verify
lighthouse.bundle.sha256   its hash (a bundle cannot quote its own hash)
lighthouse.patch           git format-patch main..lighthouse; apply: git am
```

If only the patch survives: `git am` on any checkout of `main` reproduces the
branch and its single commit. If only the bundle survives: `git clone
lighthouse.bundle` reproduces branch, tag and history. If neither survives:
this directory is the payload, and `MANIFEST.sha256` is the only loss.
