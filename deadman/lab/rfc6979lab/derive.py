"""Closed-form key recovery from signatures, for read-truncated rounds.

What this is
------------
A reduced-round SHA-256 compression reads only the message words up to its
round count.  For any HMAC-DRBG signer that puts the key in the message, the
nonce is therefore a function of a *projection* of the key and nothing else:

    k(d, z) = K_r( project(d), z )                 project = bits the hash reads
    s k    = z + r d        (mod n)                ECDSA, one linear equation
    d      = (sigma s k - z) r^-1   (mod n)        sigma = +-1 (low-S hides it)

Enumerating the image of `project` (2**bits classes) and solving the linear
equation in each class recovers `d` exactly: no ECDLP, no lattice, no SAT.
The key is *not* a collision of anything -- the signature map is injective in
`d` -- what is small is the nonce image, and that is the only search.

The projection is read off the implementation, not assumed: `detect_mask`
flips one key byte at a time and keeps the positions that move the nonce, so
the same code handles `libsecp` (d||z||data), plain `rfc6979` (d||z), `sha256`
(H(d||z)) and `hmac1` (HMAC_d(z)), and any future layout.

Usage
-----
Synthetic (no corpus):

    python -m rfc6979lab.derive --rounds 8 --full
    python -m rfc6979lab.derive --rounds 9                 # seeded from meta.d

Any corpus file or directory:

    python -m rfc6979lab.derive --corpus _runs/c8 --full
    python -m rfc6979lab.derive --corpus my_sigs.jsonl --rounds 8 --full --verify-all
    python -m rfc6979lab.derive --corpus wordlist.jsonl --rounds 64 --max-tried 2000

A corpus is either a directory written by `corpus.save` (``meta.json`` +
``public.jsonl``, params auto-detected, planted `d` used for a seeded run when
present) or any JSON Lines file whose rows carry ``r``, ``s``, ``z`` in int or
hex-string form.  Optional switches: ``--row N`` / ``--rows 0,2``, ``--count``,
``--pub`` (x-coordinate of the public key, as a check), ``--seeded`` (single
class), ``--max-tried`` (sample the scan), ``--full`` (exhaust the image),
``--verify-all`` (score the recovered key on every row), ``--quiet``.

Cost, exactly: ``2**bits`` HMAC chains, ``bits = 8 * len(visible_bytes)``,
measured per-class by the run itself and printed as ETA.  At ``rounds=16``
``bits=256`` and the function is exhaustive search -- correct, total, and
useless.  That boundary is the point of the file, not a bug in it.
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .crypto import N, G, ec_mul
from .sha256_cnf import (libsecp_rounds_py, rfc6979_rounds_py, sha256_rounds_py,
                         hmac_rounds_py, counter_extra32)


# ------------------------------------------------------------------ nonces
def make_nonce(core: str, rounds: int, counter: int = 0):
    """d -> nonce(d, z), for the given signer core and round count.

    `counter` is the libsecp grind data32 index; ignored by other cores.
    """
    if core == "libsecp":
        extra = counter_extra32(counter)

        def once(d: int, z32: bytes) -> bytes:
            return libsecp_rounds_py(d, z32, extra, rounds)
    elif core == "rfc6979":
        def once(d: int, z32: bytes) -> bytes:
            return rfc6979_rounds_py(d, z32, rounds)
    elif core == "sha256":
        def once(d: int, z32: bytes) -> bytes:
            return sha256_rounds_py((d % N).to_bytes(32, "big") + z32, rounds)
    elif core == "hmac1":
        def once(d: int, z32: bytes) -> bytes:
            return hmac_rounds_py((d % N).to_bytes(32, "big"), z32, rounds)
    else:
        raise ValueError("core must be libsecp|rfc6979|sha256|hmac1, got %r" % core)

    def nonce(d: int, z32: bytes) -> int:
        return int.from_bytes(once(d, z32), "big") % N
    return nonce


# -------------------------------------------------------------------- masks
def detect_mask(nonce, z32: bytes, probe: int = 0) -> list[int]:
    """Key bytes whose value moves the nonce.  Byte 0 is most significant.

    The probe is deliberately arbitrary (caller passes meta['d'] when it
    exists, else a fixed constant): visibility is a property of the layout,
    not of the key, and `verify_mask` checks that on a second probe.
    """
    base = nonce(probe, z32)
    return [b for b in range(32)
            if nonce(probe ^ (1 << (8 * (31 - b))), z32) != base]


def verify_mask(nonce, mask, z32: bytes, probes=4) -> bool:
    """Two-sided check: bytes in `mask` matter, bytes outside it never do."""
    seed = 0x9E3779B97F4A7C15
    for i in range(max(1, probes)):
        d = (seed * (i + 1)) & ((1 << 256) - 1)
        base = nonce(d, z32)
        for b in range(32):
            moved = nonce(d ^ (1 << (8 * (31 - b))), z32) != base
            if moved != (b in mask):
                return False
    return True


def embed(value: int, mask, width: int = 32) -> bytes:
    out = bytearray(width)
    for i, b in enumerate(reversed(mask)):       # mask[0] is the most significant
        out[b] = (value >> (8 * i)) & 0xFF
    return bytes(out)


def extract(buf: bytes, mask) -> int:
    v = 0
    for b in mask:
        v = (v << 8) | buf[b]
    return v


def project(d: int, mask) -> int:
    return extract(d.to_bytes(32, "big"), mask)


# ---------------------------------------------------------------- recovery
def derive_key(z: int, r: int, s: int, *, nonce, mask, mask_bits: int = 0,
               mask_mode: str = "truncate", qx: int | None = None,
               seeded: int | None = None, start: int = 0,
               max_tried: int | None = None) -> tuple:
    """Recover d from one signature under a given nonce model.

    Returns (d | None, class | None, tried, seconds).  `seeded` tries one
    class first (tests, or a known prefix); otherwise classes are scanned
    from `start` up to `max_tried` or the whole image.
    """
    if mask_mode == "filter" and mask_bits:
        raise ValueError("filter masking needs the retry index per signature; "
                         "use mask_mode='truncate' or mask_bits=0")
    bits = 8 * len(mask)
    total = 1 << bits
    span = (1 << (256 - mask_bits)) if mask_bits else None
    z32 = (z % (1 << 256)).to_bytes(32, "big")
    zm = z % N
    rinv = pow(r, -1, N)

    def masked(k: int) -> int:
        return (k % span) if span else k

    def try_class(v: int):
        k = masked(nonce(int.from_bytes(embed(v, mask), "big"), z32))
        if not k:
            return None
        for sg in (1, -1):
            d = (sg * s * k - zm) % N * rinv % N
            # d must be produced by *this* class's nonce model:
            if masked(nonce(d, z32)) != k:
                continue
            if ec_mul(k, G)[0] % N != r:                 # k is the real nonce
                continue
            if qx is not None and ec_mul(d, G)[0] != qx:
                continue
            return d
        return None

    t0 = time.time()
    if seeded is not None:
        d = try_class(seeded & (total - 1))
        return d, seeded, 1, time.time() - t0

    tried = 0
    v = start
    while v < total:
        if max_tried is not None and tried >= max_tried:
            break
        tried += 1
        d = try_class(v)
        if d is not None:
            return d, v, tried, time.time() - t0
        v += 1
    return None, None, tried, time.time() - t0


def verify_row(d: int, row, *, nonce, mask_bits: int = 0) -> bool:
    """Does key `d` produce this (r,s,z) under the model?  Independent check."""
    z, r, s = row
    span = (1 << (256 - mask_bits)) if mask_bits else None
    z32 = (z % (1 << 256)).to_bytes(32, "big")
    k = nonce(d, z32)
    if span:
        k %= span
    if not k:
        return False
    R = ec_mul(k, G)
    if R is None or R[0] % N != r:
        return False
    return (s * k - (z % N) - r * d) % N == 0 or \
           (-s * k - (z % N) - r * d) % N == 0


# ---------------------------------------------------------------- corpora
def _I(v) -> int:
    if isinstance(v, int):
        return v
    t = str(v).strip()
    return int(t, 16) if t.lower().startswith("0x") else int(t)


def load_corpus(path: str):
    """(meta, rows) from a corpus directory or a JSONL file.

    rows are (z, r, s) tuples.  meta is {} for a bare file; for a directory it
    is corpus.save's meta.json (rounds, core, mask_bits, mask_mode, d, Qx...).
    """
    meta, rows = {}, []
    if os.path.isdir(path):
        with open(os.path.join(path, "meta.json")) as f:
            meta = json.load(f)
        with open(os.path.join(path, "public.jsonl")) as f:
            for line in f:
                if line.strip():
                    o = json.loads(line)
                    rows.append((_I(o["z"]), _I(o["r"]), _I(o["s"])))
    else:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                o = json.loads(line)
                rows.append((_I(o["z"]), _I(o["r"]), _I(o["s"])))
        side = os.path.join(os.path.dirname(os.path.abspath(path)), "meta.json")
        if os.path.exists(side):
            with open(side) as f:
                meta = json.load(f)
    return meta, rows


# ----------------------------------------------------------------------- CLI
def _fmt_eta(rate: float, bits: int) -> str:
    """Wall-clock for an exhaustive scan of the class image at `rate`/s."""
    if not rate or rate <= 0:
        return "?"
    sec = (2.0 ** bits) / rate
    for unit, div in (("y", 3.15e7), ("d", 86400.0), ("h", 3600.0), ("min", 60.0)):
        if sec >= div:
            val = sec / div
            return ("%.1e %s" % (val, unit)) if val >= 1e4 else ("%.1f %s" % (val, unit))
    return "%.1f s" % sec


def main(argv=None):
    ap = argparse.ArgumentParser(description="closed-form key recovery for "
                                             "read-truncated signers")
    src = ap.add_argument_group("source")
    src.add_argument("--corpus", default=None,
                     help="corpus directory (meta.json + public.jsonl) or "
                          "JSONL file with r,s,z rows")
    src.add_argument("--rounds", type=int, default=None)
    src.add_argument("--core", default=None,
                     choices=["libsecp", "rfc6979", "sha256", "hmac1"])
    src.add_argument("--counter", type=int, default=0,
                     help="libsecp grind data32 index (default 0)")
    src.add_argument("--mask-bits", type=int, default=None,
                     help="suffix-mask bug width from corpus.py (0 = honest)")
    src.add_argument("--mask-mode", default=None,
                     choices=["truncate", "filter", "honest"])
    src.add_argument("--pub", default=None, help="public key x, hex (check)")
    src.add_argument("--seeded", default=None,
                     help="class to try first, hex or decimal")
    sel = ap.add_argument_group("selection")
    sel.add_argument("--row", type=int, default=0, help="row to attack (default 0)")
    sel.add_argument("--rows", default=None,
                     help="comma list of rows; overrides --row")
    sel.add_argument("--count", type=int, default=1, help="rows to attack in order")
    sel.add_argument("--verify-all", action="store_true",
                     help="score the recovered key on every row of the corpus")
    scan = ap.add_argument_group("scan")
    scan.add_argument("--full", action="store_true",
                      help="scan the whole class image (overrides the guard)")
    scan.add_argument("--max-tried", type=int, default=None,
                      help="cap classes tried (sampled scan; UNKNOWN if no hit)")
    scan.add_argument("--start", type=int, default=0, help="first class to try")
    ap.add_argument("--quiet", action="store_true")

    a = ap.parse_args(argv)
    say = (lambda *x: None) if a.quiet else print

    meta, rows = {}, []
    if a.corpus:
        meta, rows = load_corpus(a.corpus)
        if not rows:
            raise SystemExit("no rows in %s" % a.corpus)
        rounds = a.rounds if a.rounds is not None else meta.get("rounds")
        core = a.core or meta.get("core") or "libsecp"
        mask_bits = a.mask_bits if a.mask_bits is not None else meta.get("mask_bits", 0)
        mask_mode = a.mask_mode or meta.get("mask_mode", "truncate")
        if rounds is None:
            raise SystemExit("corpus has no meta.json: pass --rounds "
                             "(and --core if it is not libsecp)")
    else:
        rounds = a.rounds if a.rounds is not None else 8
        core = a.core or "libsecp"
        mask_bits = a.mask_bits if a.mask_bits is not None else 0
        mask_mode = a.mask_mode or "truncate"
        from . import corpus
        m2, pub, _ = corpus.make(seed=0, m=1, mask_bits=mask_bits,
                                      mask_mode=mask_mode, grind=False,
                                      low_s=True, core=core, rounds=rounds)
        meta = {"d": m2["d"], "Qx": m2["Qx"]}
        rows = [(_I(pub[0]["z"]), _I(pub[0]["r"]), _I(pub[0]["s"]))]

    nonce = make_nonce(core, rounds, a.counter)

    if a.rows:
        targets = [int(x) for x in a.rows.split(",") if x.strip()]
    else:
        targets = list(range(a.row, min(len(rows), a.row + a.count)))
    if not targets:
        targets = [0]

    z0 = rows[targets[0]][0]
    z32 = (z0 % (1 << 256)).to_bytes(32, "big")
    probe = _I(meta["d"]) if "d" in meta else 0x5EED5EED5EED5EED
    mask = detect_mask(nonce, z32, probe % (1 << 256))
    bits = 8 * len(mask)
    ok_mask = verify_mask(nonce, mask, z32)
    qx = _I(a.pub) if a.pub else (_I(meta["Qx"]) if "Qx" in meta else None)

    say("corpus=%s rows=%s core=%s rounds=%s mask_bits=%s/%s"
        % (a.corpus or "<synthetic>", targets[:6], core, rounds,
           mask_bits, mask_mode))
    say("visible key bytes: %s  (bits=%d, classes=2**%d%s)"
        % (mask, bits, bits, "" if ok_mask else ", MASK CHECK FAILED"))
    if not ok_mask:
        return 3

    planted = _I(meta["d"]) if "d" in meta else None
    seeded0 = int(a.seeded, 0) if a.seeded is not None else None
    if seeded0 is None and planted is not None and not a.full and a.max_tried is None:
        seeded0 = project(planted, mask)
        if not a.quiet:
            say("planted key present: seeding class %#x "
                "(pass --full for an unseeded scan)" % seeded0)
    if seeded0 is None and a.max_tried is None and not a.full and bits > 26:
        say("2**%d classes is large and there is no planted key to seed from: "
            "pass --seeded/--max-tried/--full" % bits)
        return 2

    # one cheap timing pilot, so the estimate is this machine's estimate
    t0 = time.time()
    for v in range(min(64, 1 << bits)):
        nonce(int.from_bytes(embed(v, mask), "big"), z32)
    per = max((time.time() - t0) / min(64, 1 << bits), 1e-9)

    handled = 0
    for row_i in targets:
        z, r, s = rows[row_i]
        d, v, tried, dt = derive_key(
            z, r, s, nonce=nonce, mask=mask, mask_bits=mask_bits,
            mask_mode=mask_mode, qx=qx, seeded=seeded0,
            start=a.start, max_tried=a.max_tried)

        if d is None:
            say("row %-3d UNKNOWN  tried=%d/%d  %.2fs  (full scan eta: %s)"
                % (row_i, tried, 1 << bits, dt, _fmt_eta(1.0 / per, bits)))
            if planted is not None and seeded0 is not None:
                say("        [planted class was tried and failed: model/mask "
                    "mismatch, or this row is not from this key]")
            continue

        handled += 1
        say("row %-3d class=%#x  tried=%-6d  %.2fs  d=%064x"
            % (row_i, v, tried, dt, d))
        if planted is not None:
            say("        planted match: %s" % (d == planted))
        if a.verify_all:
            good = sum(1 for rr in rows
                       if verify_row(d, rr, nonce=nonce, mask_bits=mask_bits))
            say("        corpus check: %d/%d rows verify under d"
                % (good, len(rows)))

    return 0 if handled else 1


if __name__ == "__main__":
    raise SystemExit(main())
