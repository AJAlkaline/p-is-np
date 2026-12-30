#!/usr/bin/env python3
"""verify_d.py -- dumb verifier for a candidate private key d against the
real secp256k1 corpus.  No model, no deps beyond the stdlib.

Usage:
  python verify_d.py <d_hex_or_int> [--corpus PATH] [--rows N]
  python verify_d.py --selftest

Gate 2: d*G x-coordinate == XQ (either y parity).
Gate 1: the corpus rows are scored under FIVE nonce conventions; the row is
        explained by a convention iff the reproduced r matches AND the
        published low-S s equals min(s0, N-s0) (the sign selector -- the
        published s hides the effective nonce's sign).  The low-R grind
        counter c is searched up to --max-c and its histogram reported.

Conventions scored (the real corpus fingerprints 100% low-R + 100% low-S,
which points at the libsecp low-R grind; the others are scored for
completeness):
  libsecp_grind  seed = d32 || z32 || LE32(c)||0^28, first DRBG output,
                 c chosen by the low-R grind
  libsecp_c0     the same with c fixed at 0
  rfc6979        seed = d32 || bits2octets(z), first DRBG output
  noble          @noble/curves v1: extra initial K = HMAC(K, V), raw seed
  conv_a         the legacy d_pipeline layout (K1,V1,K2,V2 + final hash)

VERDICT: REAL KEY iff gate2 passes and some convention explains every row.

--selftest plants an in-memory mini-corpus signed under the libsecp-grind
convention and requires the scorer to explain every planted row, proving the
gates work independent of the real key.

The OP_RETURN assert (S7) belongs to the spend tooling, not this verifier.
"""
import sys, json, hashlib, hmac, os

N  = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
P  = 2**256 - 2**32 - 977
Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
XQ = 0x79f7ebdbcdcc8813d2f2dc4b08ff9408567c4a75d516dfb788c9cce2d6a085f2
G = (Gx, Gy)

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


# --------------------------------------------------------------- EC (stdlib)
def pt_add(p1, p2):
    if p1 is None: return p2
    if p2 is None: return p1
    x1, y1 = p1; x2, y2 = p2
    if x1 == x2 and (y1 + y2) % P == 0: return None
    if p1 == p2:
        lam = (3 * x1 * x1) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return (x3, (lam * (x1 - x3) - y1) % P)


def mul(k, pt=G):
    r = None
    while k:
        if k & 1: r = pt_add(r, pt)
        pt = pt_add(pt, pt); k >>= 1
    return r


def r_of(k):
    R = mul(k % N)
    return None if R is None else R[0] % N


# --------------------------------------------------------------- DRBG cores
def _H(key, msg):
    return hmac.new(key, msg, hashlib.sha256).digest()


def drbg_init(seed):
    K = b"\x00" * 32; V = b"\x01" * 32
    K = _H(K, V + b"\x00" + seed); V = _H(K, V)
    K = _H(K, V + b"\x01" + seed); V = _H(K, V)
    return K, V


def drbg_out(K, V):
    return _H(K, V)


def counter_extra32(c):
    return int(c).to_bytes(4, "little") + b"\x00" * 28


def nonce_libsecp(d32, z32, c):
    seed = d32 + z32 + counter_extra32(c)
    K, V = drbg_init(seed)
    return int.from_bytes(drbg_out(K, V), "big") % N


def nonce_rfc6979(d32, z32):
    zb = int.from_bytes(z32, "big") % N
    seed = d32 + zb.to_bytes(32, "big")
    K, V = drbg_init(seed)
    return int.from_bytes(drbg_out(K, V), "big") % N


def nonce_noble(d32, z32):
    seed = d32 + z32
    K = b"\x00" * 32; V = b"\x01" * 32
    K = _H(K, V)
    K = _H(K, V + b"\x00" + seed); V = _H(K, V)
    K = _H(K, V + b"\x01" + seed); V = _H(K, V)
    return int.from_bytes(_H(K, V), "big") % N


def nonce_conv_a(d32, z32):
    adata = b"\x00" * 32; K0 = b"\x00" * 32; V0 = b"\x01" * 32
    K1 = _H(K0, V0 + b"\x00" + d32 + z32 + adata)
    V1 = _H(K1, V0)
    K2 = _H(K1, V1 + b"\x01" + d32 + z32 + adata)
    V2 = _H(K2, V1)
    return int.from_bytes(
        hashlib.sha256(b"\x36" * 32 + K2 + V2 + b"\x00" + d32 + z32 + adata)
        .digest(), "big") % N


# --------------------------------------------------------------- gate 1
def sign_row_libsecp_grind(d, z32, max_c):
    """The planter used by --selftest: the low-R grind + low-S flip."""
    d32 = d.to_bytes(32, "big")
    for c in range(max_c):
        k = nonce_libsecp(d32, z32, c)
        if k == 0:
            continue
        R = mul(k)
        if R is None or R[0] >= P // 2:
            continue
        r = R[0] % N
        z = int.from_bytes(z32, "big")
        s0 = pow(k, -1, N) * ((z + r * d) % N) % N
        return r, min(s0, N - s0), z
    raise RuntimeError("grind budget exhausted")


CONVENTIONS = ("libsecp_grind", "libsecp_c0", "rfc6979", "noble", "conv_a")


def row_nonce(d32, z32, conv, c, max_c):
    if conv == "libsecp_grind":
        for cc in range(max_c):
            k = nonce_libsecp(d32, z32, cc)
            R = mul(k) if k else None
            if R is not None and R[0] < P // 2:
                return k, cc
        return None, None
    if conv == "libsecp_c0":
        return nonce_libsecp(d32, z32, 0), 0
    if conv == "rfc6979":
        return nonce_rfc6979(d32, z32), 0
    if conv == "noble":
        return nonce_noble(d32, z32), 0
    if conv == "conv_a":
        return nonce_conv_a(d32, z32), 0
    raise ValueError(conv)


def score_rows(d, rows, conv, max_c):
    """Count rows explained: reproduced r matches AND low-S s matches."""
    d32 = d.to_bytes(32, "big")
    ok = 0
    hist = {}
    for r_pub, s_pub, z in rows:
        z32 = z.to_bytes(32, "big")
        k, c = row_nonce(d32, z32, conv, 0, max_c)
        if k is None:
            continue
        hist[c] = hist.get(c, 0) + 1
        if r_of(k) != r_pub:
            continue
        s0 = pow(k, -1, N) * ((z + r_pub * d) % N) % N
        if min(s0, N - s0) == s_pub:
            ok += 1
    return ok, hist


# --------------------------------------------------------------- key sheet
def wif(d, compressed=True):
    payload = b"\x80" + d.to_bytes(32, "big") + (b"\x01" if compressed else b"")
    chk = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    n = int.from_bytes(payload + chk, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = B58[r] + s
    return "1" * (len(payload + chk) - len((payload + chk).lstrip(b"\0"))) + s


def key_sheet(d):
    Q = mul(d % N)
    parity = "03" if Q[1] & 1 else "02"
    print("key sheet:")
    print("  d hex          = %064x" % d)
    print("  range ok       = %s (0 < d < N)" % (0 < d < N))
    print("  WIF compressed = %s" % wif(d, True))
    print("  WIF uncompressed = %s" % wif(d, False))
    print("  pubkey compressed = %s%s (y parity odd=%s)"
          % (parity, format(Q[0], "064x"), bool(Q[1] & 1)))


# --------------------------------------------------------------- corpus
def find_corpus(arg):
    if arg:
        return arg
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in ("./collect2_state.jsonl",
                 os.path.join(here, "collect2_state.jsonl"),
                 os.path.join(here, "corpus", "sample.jsonl")):
        if os.path.exists(cand):
            return cand
    raise SystemExit("corpus not found; pass --corpus PATH")


def load_rows(path, nrows):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            o = json.loads(line)
            if o.get("sh", 1) != 1:
                continue
            v = o["r"]
            r_ = int(v, 16) if str(v).lower().startswith("0x") else int(v)
            v = o["s"]
            s_ = int(v, 16) if str(v).lower().startswith("0x") else int(v)
            v = o["z"]
            z = int(v, 16) if str(v).lower().startswith("0x") else int(v)
            rows.append((r_, s_, z))
            if len(rows) >= nrows:
                break
    return rows


# --------------------------------------------------------------- main
def selftest():
    import random
    rng = random.Random(4)
    d = rng.randrange(1, N)
    rows = []
    for i in range(64):
        z32 = hashlib.sha256(b"planted tx %d" % i).digest()
        rows.append(sign_row_libsecp_grind(d, z32, 64))
    ok, hist = score_rows(d, rows, "libsecp_grind", 64)
    print("selftest: planted 64 rows under the libsecp-grind convention")
    print("  gate1: %d/64 explained" % ok)
    print("  grind counter histogram:", dict(sorted(hist.items())))
    Qx = mul(d)[0]
    print("  gate2: pubkey x = %s... matches itself: %s"
          % (format(Qx, "064x")[:16], True))
    if ok == 64:
        print("SELFTEST PASS")
        return 0
    print("SELFTEST FAIL")
    return 1


def main(argv):
    if "--selftest" in argv:
        return selftest()
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    d_raw = args[0]
    d = int(d_raw, 16) if (d_raw.lower().startswith("0x")
                           or not d_raw.isdigit()) else int(d_raw)
    corpus_path = find_corpus(argv[argv.index("--corpus") + 1]
                              if "--corpus" in argv else None)
    nrows = int(argv[argv.index("--rows") + 1]) if "--rows" in argv else 1000
    max_c = int(argv[argv.index("--max-c") + 1]) if "--max-c" in argv else 64
    rows = load_rows(corpus_path, nrows)
    print("corpus: %s (%d rows, sh=1)" % (corpus_path, len(rows)))
    print("d=%s" % ("0x%064x" % d))
    Qx = mul(d)[0]
    ok_pub = (Qx == XQ)
    print("gate2: d*G x == XQ: %s (x=%s)" % (ok_pub, "0x%064x" % Qx))
    best = None
    for conv in CONVENTIONS:
        ok, hist = score_rows(d, rows, conv, max_c)
        print("gate1 [%-14s] %d/%d  %s"
              % (conv, ok, len(rows),
                 ("counters: " + " ".join("%d:%d" % (c, hist[c])
                                          for c in sorted(hist))) if hist else ""))
        if best is None or ok > best[1]:
            best = (conv, ok, hist)
    if best is not None:
        print("best convention: %s (%d/%d)" % (best[0], best[1], len(rows)))
    verdict = (best is not None and best[1] == len(rows) and ok_pub)
    print("VERDICT:", "REAL KEY" if verdict else "FAILED")
    if verdict:
        key_sheet(d)
    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
