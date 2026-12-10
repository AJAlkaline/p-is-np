"""ECC + RFC6979 signing core for the inverter lab.

Two nonce conventions are implemented because the target corpus and the
Fable calibration wallet differ:

  * ``libsecp``  -- seed = priv32 || msg32 || data32, where ``data32`` is
                    Bitcoin Core's grind entropy (LE32 counter, zero pad).
                    This is the convention that produces the observed
                    low-R grind in the 69,596-signature corpus.
  * ``noble``    -- seed = priv32 || msg32 raw (no extra data), the
                    @noble/curves convention verified for the Fable wallet.

Both run the same HMAC-DRBG core; they differ only in the seed bytes.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, asdict

# ---------------------------------------------------------------- secp256k1
P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
G = (GX, GY)


def inv(a: int, m: int) -> int:
    return pow(a, -1, m)


def ec_add(A, B, p=P, a=0):
    if A is None:
        return B
    if B is None:
        return A
    x1, y1 = A
    x2, y2 = B
    if x1 == x2 and (y1 + y2) % p == 0:
        return None
    if A == B:
        lam = (3 * x1 * x1 + a) * inv(2 * y1, p) % p
    else:
        lam = (y2 - y1) * inv((x2 - x1) % p, p) % p
    x3 = (lam * lam - x1 - x2) % p
    return x3, (lam * (x1 - x3) - y1) % p


def ec_mul(k, A, p=P, a=0):
    R = None
    Q = A
    while k:
        if k & 1:
            R = ec_add(R, Q, p, a)
        Q = ec_add(Q, Q, p, a)
        k >>= 1
    return R


def egcd_ec_mul(k, A, p=P):
    """Plain double-and-add without the modulus shortcut (toy orders)."""
    R = None
    Q = A
    while k > 0:
        if k & 1:
            R = ec_add(R, Q, p, 0)
        Q = ec_add(Q, Q, p, 0)
        k >>= 1
    return R


def compressed(Q) -> bytes:
    x, y = Q
    return bytes([2 + (y & 1)]) + x.to_bytes(32, "big")


def decompress(b: bytes):
    x = int.from_bytes(b[1:], "big")
    y2 = (x * x * x + 7) % P
    y = pow(y2, (P + 1) // 4, P)
    if y & 1 != b[0] & 1:
        y = P - y
    return x, y


# ---------------------------------------------------------------- HMAC-DRBG
def _hmac(key: bytes, msg: bytes) -> bytes:
    return hmac.new(key, msg, hashlib.sha256).digest()


def drbg_init(seed: bytes):
    """RFC6979 HMAC-DRBG instantiate (also libsecp's rfc6979 initialise)."""
    K = b"\x00" * 32
    V = b"\x01" * 32
    K = _hmac(K, V + b"\x00" + seed)
    V = _hmac(K, V)
    K = _hmac(K, V + b"\x01" + seed)
    V = _hmac(K, V)
    return K, V


def drbg_next(K: bytes, V: bytes):
    """Return (32 new bytes, updated V). K is unchanged by this step."""
    V = _hmac(K, V)
    return V, V


def int2octets(x: int, q: int = N) -> bytes:
    return x.to_bytes((q.bit_length() + 7) // 8, "big")


def bits2int(b: bytes, q: int = N) -> int:
    v = int.from_bytes(b, "big")
    blen = len(b) * 8
    qlen = q.bit_length()
    return v >> (blen - qlen) if blen > qlen else v


def bits2octets(b: bytes, q: int = N) -> bytes:
    z = bits2int(b, q)
    z = z % q
    return int2octets(z, q)


def rfc6979_stream(priv: int, msg32: bytes, q: int = N):
    """Yield successive 32-byte DRBG outputs for (priv, msg)."""
    seed = int2octets(priv, q) + bits2octets(msg32, q)
    K, V = drbg_init(seed)
    while True:
        V = _hmac(K, V)
        yield V


def rfc6979_stream_extra(priv: int, msg32: bytes, extra32: bytes, q: int = N):
    seed = int2octets(priv, q) + bits2octets(msg32, q) + extra32
    K, V = drbg_init(seed)
    while True:
        V = _hmac(K, V)
        yield V


def counter_extra32(counter: int) -> bytes:
    """Bitcoin Core grind data32: LE32(counter) || 0^28."""
    return int(counter).to_bytes(4, "little") + b"\x00" * 28


def libsecp_stream(priv: int, msg32: bytes, counter: int = 0, q: int = N):
    """Bitcoin Core/libsecp256k1 DRBG: seed = key32 || msg32 || data32.

    nb: libsecp feeds the raw 32-byte message, not bits2octets(msg).  The two
    differ with probability ~2^-224 for secp256k1, but the convention is kept
    exact so the Python reference matches the circuit byte-for-byte.
    """
    seed = int2octets(priv, q) + msg32 + counter_extra32(counter)
    K, V = drbg_init(seed)
    while True:
        V = _hmac(K, V)
        yield V


def libsecp_nonce(priv: int, msg32: bytes, counter: int = 0, q: int = N) -> int:
    """First DRBG output for a specific grind counter (no low-R filtering)."""
    return int.from_bytes(next(libsecp_stream(priv, msg32, counter, q)),
                          "big") % q


def libsecp_grind(priv: int, msg32: bytes, max_c: int = 1 << 16,
                  low_r: bool = True, q: int = N):
    """Return (raw_nonce, counter) for Bitcoin Core's LE32 low-R grind."""
    for c in range(max_c):
        k = libsecp_nonce(priv, msg32, c, q)
        if k == 0:
            continue
        R = ec_mul(k, G)
        if R is None:
            continue
        if not low_r or R[0] < P // 2:
            return k, c
    raise RuntimeError("grind budget exhausted")


def noble_stream(priv: int, msg32: bytes, q: int = N):
    """@noble/curves HMAC-DRBG: seed = priv(32) || msg(32), raw."""
    seed = int2octets(priv, q) + msg32
    K, V = drbg_init(seed)
    while True:
        V = _hmac(K, V)
        yield V


def nonce_from_bytes(b: bytes, q: int = N) -> int:
    k = int.from_bytes(b, "big")
    # secp256k1: q is within 2^-127 of 2^256, so this reduction is harmless
    k %= q
    return k


def grind_extra(priv: int, msg32: bytes, max_c: int = 1 << 8):
    """Bitcoin-Core style low-R grind: retry with data32 = LE32(c)||0^28."""
    for c in range(max_c):
        extra = c.to_bytes(4, "little") + b"\x00" * 28
        out = next(rfc6979_stream_extra(priv, msg32, extra))
        k = nonce_from_bytes(out)
        if k == 0:
            continue
        R = ec_mul(k, G)
        if R is None:
            continue
        if R[0] < P // 2:
            return k, c
    raise RuntimeError("grind budget exhausted")


def grind_stream(priv: int, msg32: bytes, max_c: int = 1 << 8):
    """low-R grind by advancing the DRBG stream (no reseed)."""
    gen = rfc6979_stream(priv, msg32)
    for c in range(max_c):
        k = nonce_from_bytes(next(gen))
        if k == 0:
            continue
        R = ec_mul(k, G)
        if R is None:
            continue
        if R[0] < P // 2:
            return k, c
    raise RuntimeError("grind budget exhausted")


def noble_nonce(priv: int, msg32: bytes) -> int:
    """Exact noble/curves v1 DRBG: extra initial K=HMAC(K,V), then raw seed."""
    K = b"\x00" * 32
    V = b"\x01" * 32
    seed = int2octets(priv) + msg32
    K = _hmac(K, V)
    K = _hmac(K, V + b"\x00" + seed)
    V = _hmac(K, V)
    K = _hmac(K, V + b"\x01" + seed)
    V = _hmac(K, V)
    h = _hmac(K, V)
    return int.from_bytes(h, "big") % N


# ---------------------------------------------------------------- signing
@dataclass
class Sig:
    z: int
    r: int
    s: int
    k_drbg: int      # nonce actually used (post-mask, pre-low-S)
    k_raw: int       # raw DRBG output before any mask
    k_eff: int       # nonce consistent with the published s: +-k_drbg mod N
    c: int          # grind counter (0 if no grind)
    flipped: bool   # low-S normalisation flipped s (k_eff = N - k_drbg)
    attempts: int   # how many DRBG outputs were tried (1 if no grind)
    masked: bool    # k_drbg satisfied the top-bit mask (leak hypothesis)

    def public(self):
        return {"z": self.z, "r": self.r, "s": self.s}


def sign(priv: int, msg32: bytes, *, variant: str = "libsecp",
         grind: bool = True, low_s: bool = True, mask_bits: int = 0,
         mask_mode: str = "truncate", max_c: int = 1 << 16):
    """Sign one 32-byte message.

    variant   : 'libsecp' (extra-data reseed) or 'noble' (raw seed)
    grind     : require x(kG) < P/2 (low R)
    low_s     : normalise s to <= N/2
    mask_bits : implementation-bug family for the nonce:
                  'truncate'  k = DRBG(...) mod 2^(256-mask_bits)
                              (top bits forced to zero on every attempt)
                  'filter'    reject DRBG outputs >= 2^(256-mask_bits)
                  'honest'    no mask
                The leak hypothesis is top4(k_eff) = 0 for either bug.
    """
    z = int.from_bytes(msg32, "big") % N
    span = 1 << (256 - mask_bits) if mask_bits else None
    was_masked = False
    if variant == "noble":
        k_raw = noble_nonce(priv, msg32)
        attempts = 0
    for attempt in range(max_c):
        if variant == "libsecp":
            extra = attempt.to_bytes(4, "little") + b"\x00" * 28
            k_raw = nonce_from_bytes(next(rfc6979_stream_extra(priv, msg32, extra)))
        elif variant == "noble":
            if attempt:
                k_raw = (k_raw + 1) % N  # noble has no grind counter; keep loop finite
        else:
            raise ValueError(variant)
        attempts = attempt + 1
        k = k_raw
        if mask_bits:
            was_masked = True
            if mask_mode == "truncate":
                k = k_raw % span
            elif mask_mode == "filter":
                if k_raw >= span:
                    continue
            elif mask_mode != "honest":
                raise ValueError(mask_mode)
        if k == 0:
            continue
        R = ec_mul(k, G)
        if R is None:
            continue
        xR = R[0]
        if grind and xR >= P // 2:
            continue
        r = xR % N
        if r == 0:
            continue
        s = inv(k, N) * (z + r * priv) % N
        if s == 0:
            continue
        flipped = False
        if low_s and s > N // 2:
            s = N - s
            flipped = True
        k_eff = inv(s, N) * (z + r * priv) % N
        assert k_eff == (N - k) % N if flipped else k_eff == k
        return Sig(z=z, r=r, s=s, k_drbg=k, k_raw=k_raw, k_eff=k_eff, c=attempt,
                   flipped=flipped, attempts=attempt + 1,
                   masked=was_masked)
    raise RuntimeError("no acceptable nonce within max_c")


def verify_sig(priv: int, sig: Sig) -> bool:
    """Full forward check: r = x(kG) mod N and s k = z + r d."""
    k = sig.k_eff
    R = ec_mul(k, G)
    if R is None:
        return False
    if R[0] % N != sig.r:
        return False
    return sig.s * k % N == (sig.z + sig.r * priv) % N


def pubkey(priv: int):
    return ec_mul(priv, G)


# ---------------------------------------------------------------- toy curves
def toy_curve(bits: int):
    """Return (p, n, G) for y^2 = x^3 + 7 over F_p with prime group order n.

    Searches p = 7 mod 12 (so p % 3 == 1 and p % 4 == 3; sqrt is a pow and
    the cubic is 3-to-1), counts points by the O(p) Legendre sum and accepts
    the first prime order.  Intended for bits <= 20.
    """
    try:                                # package: python -m rfc6979lab...
        from .smallprime import is_prime
    except ImportError:                 # script: python crypto.py
        from smallprime import is_prime

    p = (1 << bits) - 1
    while p % 12 != 7:
        p -= 1
    while p > 3:
        if is_prime(p):
            qr = bytearray(p)
            for y in range(1, p):
                qr[(y * y) % p] = 1
            cnt = p + 1
            for x in range(p):
                a = (x * x * x + 7) % p
                if a:
                    cnt += 1 if qr[a] else -1
            if is_prime(cnt):
                # generator: any point works since order is prime
                for x in range(1, p):
                    a = (x * x * x + 7) % p
                    if a == 0:
                        return p, cnt, (x, 0)
                    y = pow(a, (p + 1) // 4, p)
                    if y * y % p == a:
                        return p, cnt, (x, y)
        p -= 12
        while p > 3 and p % 12 != 7:
            p -= 1
    raise ValueError("no toy curve")


def int_to_bytes32(x: int) -> bytes:
    return x.to_bytes(32, "big")
