"""SHA-256 / HMAC / RFC6979 as a Tseitin CNF.

Bits are ordinary literals: 0 and 1 are constants, integer v>=2 is variable
v, and -v is its negation.  A 32-bit word is a list of 32 literals, LSB first,
so word[i] is bit i.  Bytes are lists of 8 literals MSB first.

The encoder is constant-aware (unit clauses are never emitted; constant
gates fold), which matters because most of the first HMAC-DRBG block is
key-independent padding.  A SHA-256 compression costs roughly
    64 rounds * (7 adders * 32 bits * ~14 clauses + ~200 gate clauses)
clauses; ``rounds`` truncates the compression for scaling experiments.
"""
from __future__ import annotations

import hashlib
import hmac as _hmac

# SHA-256 constants
K = [
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5, 0x3956C25B, 0x59F111F1,
    0x923F82A4, 0xAB1C5ED5, 0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174, 0xE49B69C1, 0xEFBE4786,
    0x0FC19DC6, 0x240CA1CC, 0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7, 0xC6E00BF3, 0xD5A79147,
    0x06CA6351, 0x14292967, 0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85, 0xA2BFE8A1, 0xA81A664B,
    0xC24B8B70, 0xC76C51A3, 0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5, 0x391C0CB3, 0x4ED8AA4A,
    0x5B9CCA4F, 0x682E6FF3, 0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
]
IV = [0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A,
      0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19]


def word_of_int(x: int):
    return [(x >> i) & 1 for i in range(32)]


def int_of_word(w) -> int:
    return sum((1 << i) for i in range(32) if w[i] == 1)


class CNF:
    def __init__(self):
        self.n = 1          # literal 0 = false, 1 = true
        self.clauses: list[list[int]] = []

    def var(self) -> int:
        self.n += 1
        return self.n

    # ---- constants ------------------------------------------------
    @staticmethod
    def notl(a: int) -> int:
        if a == 0:
            return 1
        if a == 1:
            return 0
        return -a

    @staticmethod
    def is_const(a: int) -> bool:
        return a in (0, 1)

    def add_clause(self, lits):
        # constant folding and duplicate removal
        seen = set()
        out = []
        for l in lits:
            if l == 1:
                return
            if l == 0:
                continue
            l = int(l)
            if -l in seen:
                return
            if l not in seen:
                seen.add(l)
                out.append(l)
        if not out:
            # An empty clause.  Keep it SAT-solver friendly by emitting an
            # explicit contradictory variable pair.
            u = self.var()
            self.clauses.append([u])
            self.clauses.append([-u])
            return
        self.clauses.append(out)

    # ---- gates ----------------------------------------------------
    def AND(self, a, b):
        if a == 0 or b == 0:
            return 0
        if a == 1:
            return b
        if b == 1:
            return a
        if a == b:
            return a
        if a == -b:
            return 0
        o = self.var()
        self.add_clause([self.notl(a), self.notl(b), o])
        self.add_clause([a, -o])
        self.add_clause([b, -o])
        return o

    def XOR(self, a, b):
        if a == b:
            return 0
        if a == -b:
            return 1
        if a == 0:
            return b
        if a == 1:
            return self.notl(b)
        if b == 0:
            return a
        if b == 1:
            return self.notl(a)
        o = self.var()
        self.add_clause([-a, -b, -o])
        self.add_clause([a, b, -o])
        self.add_clause([a, -b, o])
        self.add_clause([-a, b, o])
        return o

    def XOR3(self, a, b, c):
        return self.XOR(self.XOR(a, b), c)

    def OR(self, a, b):
        return self.XOR(self.XOR(a, b), self.AND(a, b))

    def MUX(self, s, a, b):
        # s ? a : b
        return self.XOR(b, self.AND(s, self.XOR(a, b)))

    def MAJ(self, a, b, c):
        # majority = ab | ac | bc
        ab = self.AND(a, b)
        ac = self.AND(a, c)
        bc = self.AND(b, c)
        return self.OR(self.OR(ab, ac), bc)

    def FA(self, a, b, c):
        """full adder: returns (sum, carry)."""
        return self.XOR3(a, b, c), self.MAJ(a, b, c)

    def ADD(self, x, y):
        out = [0] * 32
        carry = 0
        for i in range(32):
            out[i], carry = self.FA(x[i], y[i], carry)
        return out

    def ADD_MANY(self, ws):
        acc = ws[0]
        for w in ws[1:]:
            acc = self.ADD(acc, w)
        return acc


# ---------------------------------------------------------------- SHA-256
def _xor_word(c: CNF, a, b):
    return [c.XOR(a[i], b[i]) for i in range(32)]


def _xor3_word(c: CNF, a, b, d):
    return [c.XOR3(a[i], b[i], d[i]) for i in range(32)]


def _rotr(w, n):
    return [w[(i + n) % 32] for i in range(32)]


def _shr(w, n):
    return [w[i + n] if i + n < 32 else 0 for i in range(32)]


def _add(c: CNF, *ws):
    return c.ADD_MANY(list(ws))


def _ch(c: CNF, e, f, g):
    # g xor (e and (f xor g))
    return [c.XOR(g[i], c.AND(e[i], c.XOR(f[i], g[i]))) for i in range(32)]


def _maj(c: CNF, a, b, c_):
    # (a&b) | (c & (a^b))
    return [c.OR(c.AND(a[i], b[i]), c.AND(c_[i], c.XOR(a[i], b[i])))
            for i in range(32)]


def _big_sigma0(c, w):
    return _xor3_word(c, _rotr(w, 2), _rotr(w, 13), _rotr(w, 22))


def _big_sigma1(c, w):
    return _xor3_word(c, _rotr(w, 6), _rotr(w, 11), _rotr(w, 25))


def _small_sigma0(c, w):
    return _xor3_word(c, _rotr(w, 7), _rotr(w, 18), _shr(w, 3))


def _small_sigma1(c, w):
    return _xor3_word(c, _rotr(w, 17), _rotr(w, 19), _shr(w, 10))


def compress(c: CNF, H, block, rounds: int = 64):
    """One SHA-256 compression. H = 8 words, block = 16 words, returns 8 words."""
    W = [block[i] for i in range(16)]
    for t in range(16, rounds):
        w = _add(c, _small_sigma1(c, W[t - 2]), W[t - 7],
                 _small_sigma0(c, W[t - 15]), W[t - 16])
        W.append(w)
    a, b, d, e, f, g, h = (list(H[0]), list(H[1]), list(H[3]), list(H[4]),
                          list(H[5]), list(H[6]), list(H[7]))
    cc = list(H[2])  # "c" shadows the circuit

    for t in range(rounds):
        S1 = _xor3_word(c, _rotr(e, 6), _rotr(e, 11), _rotr(e, 25))
        ch = _ch(c, e, f, g)
        t1 = _add(c, h, S1, ch, word_of_int(K[t]), W[t])
        S0 = _xor3_word(c, _rotr(a, 2), _rotr(a, 13), _rotr(a, 22))
        mj = _maj(c, a, b, cc)
        t2 = _add(c, S0, mj)
        h, g, f, e = g, f, e, _add(c, d, t1)
        d, cc, b, a = cc, b, a, _add(c, t1, t2)
    return [_add(c, H[i], [a, b, cc, d, e, f, g, h][i]) for i in range(8)]


def _bytes_to_words(bs):
    """Big-endian 4-byte word literals -> 32-bit words, bits LSB-first.

    bs is a list of byte literals (each a list of 8 bits, MSB first).
    """
    assert len(bs) % 4 == 0
    out = []
    for i in range(0, len(bs), 4):
        w = [0] * 32
        for j in range(32):           # j = bit index within the 32-bit word
            byte_idx = 3 - (j // 8)    # byte 0 is the most significant byte
            bit_idx = j % 8           # bit 0 is LSB of that byte
            w[j] = bs[i + byte_idx][7 - bit_idx]
        out.append(w)
    return out


def _word_to_bytes(w):
    v = int_of_word(w)
    return [(v >> (8 * (3 - j))) & 0xFF for j in range(4)]


def _bits_to_byte(bits):
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def _byte_to_bits(v):
    return [(v >> (7 - j)) & 1 for j in range(8)]


def _lit_byte_const(b):
    return _byte_to_bits(b & 0xFF)


def _lit_byte_var(bits):
    return list(bits)


def _is_const_byte(b):
    return all(x in (0, 1) for x in b)


def _byte_xor_const(b, k: int):
    out = []
    for i in range(8):
        bit = (k >> (7 - i)) & 1
        out.append(CNF.notl(b[i]) if bit else b[i])
    return out


def _hash_bytes(c: CNF, data, rounds: int = 64, iv=None):
    """SHA-256 of a byte-literal list; returns 8 words (LSB-first bits)."""
    if iv is None:
        iv = IV
    H = [word_of_int(x) for x in iv]
    assert len(data) % 1 == 0
    # padding
    msg = list(data)
    bitlen = len(msg) * 8
    msg.append(_lit_byte_const(0x80))
    while len(msg) % 64 != 56:
        msg.append(_lit_byte_const(0))
    for k in range(7, -1, -1):
        msg.append(_lit_byte_const((bitlen >> (8 * k)) & 0xFF))
    for off in range(0, len(msg), 64):
        block = _bytes_to_words(msg[off:off + 64])
        H = compress(c, H, block, rounds)
    return H


def _words_to_bytelits(words):
    out = []
    for w in words:
        for j in range(4):
            # byte j is the (3-j)-th big-endian byte of the word; its bit 7
            # (MSB) is word bit 8*(3-j)+7, so reverse the slice.
            out.append(list(reversed(w[8 * (3 - j):8 * (4 - j)])))
    return out


def hmac_cnf(c: CNF, key, data, rounds: int = 64):
    """HMAC-SHA256. key/data are lists of byte-literals (8 lits, MSB first).

    If every literal is constant, returns constant literals via hashlib.
    """
    kconst = all(_is_const_byte(b) for b in key)
    dconst = all(_is_const_byte(b) for b in data)
    if kconst and dconst:
        kb = bytes(_bits_to_byte(b) for b in key)
        db = bytes(_bits_to_byte(b) for b in data)
        dig = hmac_rounds_py(kb, db, rounds)
        return [_byte_to_bits(x) for x in dig]

    key = list(key)
    if len(key) > 64:
        key = _words_to_bytelits(_hash_bytes(c, key, rounds))
    key = key + [_lit_byte_const(0)] * (64 - len(key))
    ipad = [_byte_xor_const(b, 0x36) for b in key]
    opad = [_byte_xor_const(b, 0x5C) for b in key]
    inner = _hash_bytes(c, ipad + list(data), rounds)
    outer = _hash_bytes(c, opad + _words_to_bytelits(inner), rounds)
    return _words_to_bytelits(outer)


def sha256_cnf(c: CNF, data, rounds: int = 64):
    return _words_to_bytelits(_hash_bytes(c, data, rounds))


def const_bytes(h: bytes):
    return [_byte_to_bits(b) for b in h]


def bytes_from_lits(bl):
    return bytes(_bits_to_byte(b) for b in bl)


# ---------------------------------------------------------------- DRBG
def _xor_bytes(a: bytes, b: bytes):
    return bytes(x ^ y for x, y in zip(a, b))


def hmac_py(key: bytes, msg: bytes):
    return _hmac.new(key, msg, hashlib.sha256).digest()


def rfc6979_kv(seed: bytes):
    """K,V constants for standard RFC6979 instantiation with this seed."""
    K = b"\x00" * 32
    V = b"\x01" * 32
    K = hmac_py(K, V + b"\x00" + seed)
    V = hmac_py(K, V)
    K = hmac_py(K, V + b"\x01" + seed)
    V = hmac_py(K, V)
    return K, V


def rfc6979_bytes_py(priv: int, msg32: bytes, cores: int = 1):
    seed = priv.to_bytes(32, "big") + msg32
    K, V = rfc6979_kv(seed)
    outs = []
    for _ in range(cores):
        V = hmac_py(K, V)
        outs.append(V)
    return outs[0] if cores == 1 else outs


def _seed_outputs_cnf(c: CNF, seed_bytes, rounds: int = 64, count: int = 1):
    """First ``count`` HMAC-DRBG outputs for an arbitrary seed byte list."""
    # K=0^32, V=0x01^32
    K0 = const_bytes(b"\x00" * 32)
    V0 = const_bytes(b"\x01" * 32)
    K1 = hmac_cnf(c, K0, V0 + [_lit_byte_const(0x00)] + list(seed_bytes), rounds)
    V1 = hmac_cnf(c, K1, V0, rounds)
    K2 = hmac_cnf(c, K1, V1 + [_lit_byte_const(0x01)] + list(seed_bytes), rounds)
    V2 = hmac_cnf(c, K2, V1, rounds)
    outs = []
    V = V2
    for _ in range(max(1, count)):
        O = hmac_cnf(c, K2, V, rounds)
        outs.append(O)
        V = O
    return outs


def rfc6979_outputs_cnf(c: CNF, d_bits, z_bits, rounds: int = 64,
                        count: int = 1):
    """First ``count`` RFC6979 DRBG outputs as lists of byte literals.

    The DRBG state after instantiation is (K2, V2); output j is
    V_{j+2} = HMAC(K2, V_{j+1}) with V_{j+1} the previous output bytes.
    This is exactly ``rfc6979_stream`` in crypto.py, so a rejection-sampling
    bug (``filter`` in corpus.py) can be modelled: output j was rejected iff
    its high bits were nonzero.
    """
    d_bytes = [d_bits[8 * i:8 * (i + 1)] for i in range(32)]
    z_bytes = [z_bits[8 * i:8 * (i + 1)] for i in range(32)]
    return _seed_outputs_cnf(c, d_bytes + z_bytes, rounds, count)


def rfc6979_extra_outputs_cnf(c: CNF, d_bits, z_bits, extra_bytes,
                              rounds: int = 64, count: int = 1):
    """libsecp/Bitcoin-Core RFC6979: seed = d32 || z32 || extra32.

    ``extra_bytes`` is the 32-byte search-space argument (LE32 counter in the
    first four bytes for the low-R grind, rest zero).
    """
    assert len(extra_bytes) == 32
    d_bytes = [d_bits[8 * i:8 * (i + 1)] for i in range(32)]
    z_bytes = [z_bits[8 * i:8 * (i + 1)] for i in range(32)]
    return _seed_outputs_cnf(c, d_bytes + z_bytes + list(extra_bytes),
                             rounds, count)


def rfc6979_cnf(c: CNF, d_bits, z_bits, rounds: int = 64, index: int = 0,
               extra_bytes=None):
    """RFC6979 DRBG output ``index`` as byte literals (index 0 = first)."""
    if extra_bytes is None:
        outs = rfc6979_outputs_cnf(c, d_bits, z_bits, rounds, index + 1)
    else:
        outs = rfc6979_extra_outputs_cnf(c, d_bits, z_bits, extra_bytes,
                                        rounds, index + 1)
    return outs[index]


def nonce_cnf(c: CNF, d_bits, z_bits, rounds: int = 64, core: str = "rfc6979",
              index: int = 0, return_prev: bool = False, extra_bytes=None):
    """Nonce bytes for the requested signer core.

    For the RFC6979 stream, ``index`` selects a later DRBG output (needed to
    model rejection sampling) and ``return_prev`` optionally returns the
    supplies rejected earlier outputs too.

    ``libsecp`` is the Bitcoin-Core convention: seed = d32 || z32 || extra32,
    where extra32 is an unknown search counter (LE32 in the first four bytes,
    zeros elsewhere) used for low-R grinding.  ``extra_bytes`` supplies those
    32 byte-literal lists; the default is the all-zero seed, i.e. counter 0.
    """
    if core == "libsecp":
        if extra_bytes is None:
            extra_bytes = const_bytes(b"\x00" * 32)
        assert len(extra_bytes) == 32
        outs = rfc6979_extra_outputs_cnf(c, d_bits, z_bits, extra_bytes,
                                        rounds, index + 1)
        return (outs[-1], outs[:-1]) if return_prev else outs[-1]
    d_bytes = [d_bits[8 * i:8 * (i + 1)] for i in range(32)]
    z_bytes = [z_bits[8 * i:8 * (i + 1)] for i in range(32)]
    if core == "rfc6979":
        outs = rfc6979_outputs_cnf(c, d_bits, z_bits, rounds, index + 1)
        return (outs[-1], outs[:-1]) if return_prev else outs[-1]
    if index:
        raise ValueError("non-zero nonce index only defined for the RFC6979 stream")
    if extra_bytes is not None:
        raise ValueError("extra_bytes only defined for RFC6979 stream cores")
    if core == "sha256":
        out = _words_to_bytelits(_hash_bytes(c, d_bytes + z_bytes, rounds))
    elif core == "hmac1":
        out = hmac_cnf(c, d_bytes, z_bytes, rounds)
    else:
        raise ValueError(core)
    return (out, []) if return_prev else out


# ---------------------------------------------------------------- pure refs
_M32 = 0xFFFFFFFF


def _rotr_i(x, n):
    return ((x >> n) | (x << (32 - n))) & _M32


def _compress_py(H, block, rounds=64):
    W = list(block[:16])
    for t in range(16, rounds):
        s0 = _rotr_i(W[t - 15], 7) ^ _rotr_i(W[t - 15], 18) ^ (W[t - 15] >> 3)
        s1 = _rotr_i(W[t - 2], 17) ^ _rotr_i(W[t - 2], 19) ^ (W[t - 2] >> 10)
        W.append((W[t - 16] + s0 + W[t - 7] + s1) & _M32)
    a, b, c, d, e, f, g, h = H
    for t in range(rounds):
        S1 = _rotr_i(e, 6) ^ _rotr_i(e, 11) ^ _rotr_i(e, 25)
        ch = (e & f) ^ ((~e & _M32) & g)
        t1 = (h + S1 + ch + K[t] + W[t]) & _M32
        S0 = _rotr_i(a, 2) ^ _rotr_i(a, 13) ^ _rotr_i(a, 22)
        mj = (a & b) ^ (a & c) ^ (b & c)
        t2 = (S0 + mj) & _M32
        h, g, f, e = g, f, e, (d + t1) & _M32
        d, c, b, a = c, b, a, (t1 + t2) & _M32
    return [(H[i] + v) & _M32 for i, v in enumerate((a, b, c, d, e, f, g, h))]


def sha256_rounds_py(data: bytes, rounds: int = 64) -> bytes:
    H = list(IV)
    msg = bytearray(data)
    bitlen = len(data) * 8
    msg.append(0x80)
    while len(msg) % 64 != 56:
        msg.append(0)
    msg += bitlen.to_bytes(8, "big")
    for off in range(0, len(msg), 64):
        block = [int.from_bytes(msg[off + 4 * i:off + 4 * i + 4], "big")
                 for i in range(16)]
        H = _compress_py(H, block, rounds)
    return b"".join(x.to_bytes(4, "big") for x in H)


def hmac_rounds_py(key: bytes, msg: bytes, rounds: int = 64) -> bytes:
    if len(key) > 64:
        key = sha256_rounds_py(key, rounds)
    key = key + b"\x00" * (64 - len(key))
    return sha256_rounds_py(
        bytes(x ^ 0x5C for x in key) +
        sha256_rounds_py(bytes(x ^ 0x36 for x in key) + msg, rounds),
        rounds)


def _seed_rounds_py(seed: bytes, rounds: int = 64) -> bytes:
    K = b"\x00" * 32
    V = b"\x01" * 32
    K = hmac_rounds_py(K, V + b"\x00" + seed, rounds)
    V = hmac_rounds_py(K, V, rounds)
    K = hmac_rounds_py(K, V + b"\x01" + seed, rounds)
    V = hmac_rounds_py(K, V, rounds)
    return hmac_rounds_py(K, V, rounds)


def rfc6979_rounds_py(priv: int, msg32: bytes, rounds: int = 64) -> bytes:
    return _seed_rounds_py(priv.to_bytes(32, "big") + msg32, rounds)


def libsecp_rounds_py(priv: int, msg32: bytes, extra32: bytes = b"\x00" * 32,
                      rounds: int = 64) -> bytes:
    """Bitcoin Core/libsecp RFC6979: seed = priv32 || msg32 || data32."""
    assert len(extra32) == 32
    return _seed_rounds_py(priv.to_bytes(32, "big") + msg32 + extra32, rounds)


def rfc6979_extra_rounds_py(priv: int, msg32: bytes, extra32: bytes,
                            rounds: int = 64) -> bytes:
    return libsecp_rounds_py(priv, msg32, extra32, rounds)


def counter_extra32(counter: int) -> bytes:
    """libsecp grind data32: LE32(counter) followed by 28 zero bytes."""
    return int(counter).to_bytes(4, "little") + bytes(28)


def nonce_bytes_py(priv: int, msg32: bytes, core: str = "rfc6979",
                   rounds: int = 64, extra32: bytes | None = None) -> bytes:
    db = priv.to_bytes(32, "big")
    if core == "sha256":
        return sha256_rounds_py(db + msg32, rounds)
    if core == "hmac1":
        return hmac_rounds_py(db, msg32, rounds)
    if core == "rfc6979":
        return rfc6979_rounds_py(priv, msg32, rounds)
    if core == "libsecp":
        return libsecp_rounds_py(priv, msg32,
                                extra32 if extra32 is not None
                                else b"\x00" * 32, rounds)
    raise ValueError(core)
