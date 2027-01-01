"""Planted-key corpus generator.

One JSONL row per signature.  The public half (z,r,s) is what an attacker sees;
the truth half (k_drbg, k_eff, c, top4_*) is written to a separate file and is
used only to score solvers.  The signer model is the standard P-256-style
RFC 6979 HMAC-DRBG over SHA-256:

    seed = int2octets(d) || bits2octets(z)
    K=00*32, V=01*32
    K = HMAC(K, V || 00 || seed); V = HMAC(K, V)
    K = HMAC(K, V || 01 || seed); V = HMAC(K, V)
    k = int(HMAC(K, V)) mod N;  V = HMAC(K, V) on retry

with optional low-R grinding, low-S normalisation, and two implementation-bug
families:

    mask_mode='truncate' : k := DRBG(...) mod 2^(256-mask_bits)
    mask_mode='filter'   : reject DRBG outputs >= 2^(256-mask_bits)

In both bug families the *effective* nonce (the scalar that satisfies
s*k = z + r*d) has a zero top nibble before low-S normalisation, hence
top4(k_eff) in {0, 15} after low-S normalisation.  That is the 3-bit centred
leak the HNP module consumes; with low_s=False it is the 4-bit prefix leak.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass

from crypto import G, N, P, ec_mul, nonce_from_bytes, rfc6979_stream


def load_messages(path: str, limit: int | None = None):
    """Read z values from collect2_state.jsonl (fields z,r,s,...)."""
    zs = []
    if not os.path.exists(path):
        return zs
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if "z" in o:
                zs.append(int(o["z"]) % N)
            if limit and len(zs) >= limit:
                break
    return zs


def drbg_nonce(priv: int, msg32: bytes, mask_bits: int = 0,
               mask_mode: str = "truncate", max_c: int = 1 << 16):
    """Return (k, counter) for the bug family, or (k,0) honestly."""
    gen = rfc6979_stream(priv, msg32)
    span = 1 << (256 - mask_bits) if mask_bits else None
    for c in range(max_c):
        raw = nonce_from_bytes(next(gen))
        if raw == 0:
            continue
        if not mask_bits:
            return raw, c
        if mask_mode == "truncate":
            return raw % span, c
        if mask_mode == "filter":
            if raw < span:
                return raw, c
            continue
        raise ValueError(mask_mode)
    raise RuntimeError("DRBG budget exhausted")


@dataclass
class Row:
    z: int
    r: int
    s: int
    k_drbg: int
    k_raw: int
    k_eff: int
    c: int
    flipped: bool
    top4_drbg: int
    top4_eff: int
    small: bool


def sign(priv: int, z: int, *, mask_bits: int = 0,
         mask_mode: str = "truncate", grind: bool = False,
         low_s: bool = True, max_c: int = 1 << 16,
         core: str = "rfc6979", rounds: int = 64) -> Row:
    try:                                # package: python -m rfc6979lab...
        from .sha256_cnf import counter_extra32, nonce_bytes_py
    except ImportError:                 # script: python corpus.py
        from sha256_cnf import counter_extra32, nonce_bytes_py
    span = (1 << (256 - mask_bits)) if mask_bits else None
    if grind and core not in ("rfc6979", "libsecp"):
        raise ValueError("grind is only modelled for deterministic stream cores")
    if grind and core == "rfc6979" and rounds != 64:
        raise ValueError("RFC6979 grind needs the full 64-round stream")
    use_stream = (core == "rfc6979" and rounds == 64)
    if mask_bits and mask_mode == "filter" and core != "rfc6979":
        # Rejection sampling advances the DRBG stream; only the stream core
        # has that sequence here (libsecp re-seeds on the grind counter).
        raise ValueError("filter masking needs the RFC6979 stream core")
    if mask_bits and mask_mode == "filter" and not use_stream:
        raise ValueError("filter masking needs the full RFC6979 stream")
    gen = rfc6979_stream(priv, z.to_bytes(32, "big")) if use_stream else None
    if core == "libsecp" and grind and rounds < 9:
        # data32 starts at byte 64 of the DRBG seed; the LE32 counter therefore
        # lands in W8.  A compression truncated below round 9 never reads it,
        # so every counter yields the same nonce and the grind is unsatisfiable
        # or vacuous depending on that one nonce.
        raise ValueError("libsecp grind needs rounds >= 9 (counter is W8)")
    if core == "libsecp":
        # The grind counter lives at seed offset 64.  In truncated SHA rounds
        # below 9 that word is never mixed, so every counter yields the same
        # nonce; cap the useless scan (probability of 256 misses is 2^-256).
        max_c = min(max_c, 256)
    for c in range(max_c):
        if use_stream:
            raw = nonce_from_bytes(next(gen))
        elif core == "libsecp":
            # Bitcoin Core / libsecp256k1: seed = d32 || z32 || data32,
            # data32 = LE32(counter) || 0^28.  The counter is the low-R grind
            # search index; it reseeds RFC6979 rather than advancing it.
            raw = nonce_from_bytes(
                nonce_bytes_py(priv, z.to_bytes(32, "big"), core="libsecp",
                               rounds=rounds,
                               extra32=counter_extra32(c)))
        else:
            raw = int.from_bytes(nonce_bytes_py(priv, z.to_bytes(32, "big"),
                                                core=core, rounds=rounds),
                                 "big") % N
        if raw == 0:
            continue
        k = raw
        if mask_bits:
            if mask_mode == "truncate":
                k = raw % span
            elif mask_mode == "filter":
                if raw >= span:
                    continue
            else:
                raise ValueError(mask_mode)
        if k == 0:
            continue
        R = ec_mul(k, G)
        if R is None:
            continue
        if grind and R[0] >= P // 2:
            continue
        r = R[0] % N
        if r == 0:
            continue
        s = pow(k, -1, N) * (z + r * priv) % N
        if s == 0:
            continue
        flipped = False
        if low_s and s > N // 2:
            s = N - s
            flipped = True
        k_eff = pow(s, -1, N) * (z + r * priv) % N
        assert (N - k) % N == k_eff if flipped else k == k_eff
        return Row(z=z, r=r, s=s, k_drbg=k, k_raw=raw, k_eff=k_eff, c=c,
                   flipped=flipped, top4_drbg=k >> 252,
                   top4_eff=k_eff >> 252,
                   small=(k << (256 - mask_bits)) < N if mask_bits else False)
    raise RuntimeError("no nonce accepted")


def make(seed: int, m: int, *, mask_bits: int = 4,
         mask_mode: str = "truncate", grind: bool = False,
         low_s: bool = True, messages: list[int] | None = None,
         core: str = "rfc6979", rounds: int = 64):
    """Planted corpus.  Returns (meta, public_rows, truth_rows)."""
    if messages is not None:
        zs = [z % N for z in messages[:m]]
    else:
        # deterministic realistic-looking 256-bit message hashes
        zs = []
        for i in range(m):
            h = 0
            x = (seed * 0x9E3779B97F4A7C15 + i + 1) & ((1 << 256) - 1)
            for _ in range(4):  # splitmix-style mixer
                x = (x + 0x9E3779B97F4A7C15) & ((1 << 256) - 1)
                z = x
                z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & ((1 << 256) - 1)
                z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & ((1 << 256) - 1)
                h ^= z ^ (z >> 31)
            zs.append(h % N)
    # planted key: hash of seed, but allow the caller to pass a structured key
    import hashlib
    d = int.from_bytes(hashlib.sha256(b"rfc6979lab|%d" % seed).digest(), "big") % (N - 1) + 1

    Q = ec_mul(d, G)
    rows = [sign(d, z, mask_bits=mask_bits, mask_mode=mask_mode,
                 grind=grind, low_s=low_s, core=core, rounds=rounds)
            for z in zs]
    meta = {
        "seed": seed, "m": m, "d": hex(d),
        "Qx": hex(Q[0]), "Qy": hex(Q[1]),
        "pubkey": "02" + "%064x" % Q[0] if Q[1] % 2 == 0 else "03" + "%064x" % Q[0],
        "mask_bits": mask_bits, "mask_mode": mask_mode,
        "grind": grind, "low_s": low_s, "variant": "rfc6979",
        "core": core, "rounds": rounds,
    }
    public = [{"z": hex(r.z), "r": hex(r.r), "s": hex(r.s)} for r in rows]
    truth = [asdict(r) for r in rows]
    return meta, public, truth


_BOOL_KEYS = ("flipped", "small")


def _dump_truth(v):
    # bool is an int subclass; keep the flags as booleans instead of 0x1/0x0.
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return hex(v)
    return v


def _load_truth(k, v):
    if k in _BOOL_KEYS:
        return v if isinstance(v, bool) else bool(int(v, 16))
    return int(v, 16) if isinstance(v, str) else v


def save(outdir: str, meta, public, truth):
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    with open(os.path.join(outdir, "public.jsonl"), "w") as f:
        for r in public:
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(outdir, "truth.jsonl"), "w") as f:
        for r in truth:
            f.write(json.dumps({k: _dump_truth(v) for k, v in r.items()}) + "\n")


def load(outdir: str):
    with open(os.path.join(outdir, "meta.json")) as f:
        meta = json.load(f)
    public, truth = [], []
    with open(os.path.join(outdir, "public.jsonl")) as f:
        for line in f:
            o = json.loads(line)
            public.append({k: int(v, 16) if isinstance(v, str) else v
                           for k, v in o.items()})
    with open(os.path.join(outdir, "truth.jsonl")) as f:
        for line in f:
            o = json.loads(line)
            truth.append({k: _load_truth(k, v) for k, v in o.items()})
    return meta, public, truth
