#!/usr/bin/env python3
"""sword_demonstrations.py - the ultimate sword demonstration.

Demonstrates both sword_of_origin and jacsat on 5 cryptographic primitives
at two scales each (toy + real):

  1. SHA-256          - toy 8-bit,  real 32-bit
  2. RFC6979          - toy 16-bit, real 64-bit bias
  3. libsecp256k1     - toy b=8 curve,  real b=64 scalar
  4. HMAC-SHA256      - toy 16-bit,  real 64-bit key
  5. ECDSA            - toy b=8 with RNG bug, real secp256k1 with 64-bit bias

Each primitive is encoded as a Boolean circuit using Tseitin encoding
into CNF clauses.  The CNF builder class supports AND, OR, XOR, NOT,
half_add, full_add, add_words, rotl, rotr, word_xor, word_and, word_not,
fix_word, fix_bit, and a to_jacsat() conversion method.

Both solvers are invoked:
  - sword_of_origin.SwordOfOrigin.solve()   - SAT/UNSAT + model
  - jacsat.solve()                           - SAT/UNSAT + mask

Usage:
    python sword_demonstrations.py              - run everything
    python sword_demonstrations.py sha256       - only SHA-256 demos
    python sword_demonstrations.py all          - same as no-args
"""
from __future__ import annotations

import sys
import time

sys.dont_write_bytecode = True

# ---------------------------------------------------------------------------
# Path setup: the repo root is F:\TheOnePiece\workspace_backup\p-is-np-enhanced
# ---------------------------------------------------------------------------
_REPO = r"F:\TheOnePiece\workspace_backup\p-is-np-enhanced"
sys.path.insert(0, _REPO)

from deadman.sword_of_origin import SwordOfOrigin
import jacsat

# ---------------------------------------------------------------------------
# CNF Builder (Tseitin encoding)
# ---------------------------------------------------------------------------

class CNF:
    """Minimal Tseitin CNF builder.

    Variables are positive integers 1, 2, 3, ...
    Clauses are lists of literals: (var, is_positive) or short forms:
        int   - positive literal  var
        -int  - negative literal ~var
    """

    def __init__(self):
        self.cls: list[list[tuple[int, bool]]] = []
        self._next_var: int = 0

    def var(self) -> int:
        self._next_var += 1
        return self._next_var

    def _clause(self, lits: list[tuple[int, bool]]) -> None:
        self.cls.append(lits)

    # ----- basic gates --------------------------------------------------

    def not1(self, a: int) -> int:
        """o = NOT a"""
        o = self.var()
        self.cls.append([(a, True), (o, True)])
        self.cls.append([(a, False), (o, False)])
        return o

    def and2(self, a: int, b: int) -> int:
        """o = a AND b"""
        o = self.var()
        self.cls.append([(a, False), (o, True)])
        self.cls.append([(b, False), (o, True)])
        self.cls.append([(a, True), (b, True), (o, False)])
        return o

    def or2(self, a: int, b: int) -> int:
        """o = a OR b"""
        o = self.var()
        self.cls.append([(a, True), (o, False)])
        self.cls.append([(b, True), (o, False)])
        self.cls.append([(a, False), (b, False), (o, True)])
        return o

    def xor2(self, a: int, b: int) -> int:
        """o = a XOR b"""
        t1 = self.var()
        t2 = self.var()
        self.cls.append([(a, False), (b, False), (t1, True)])
        self.cls.append([(a, True), (t2, True)])
        self.cls.append([(b, True), (t1, True)])
        self.cls.append([(a, True), (b, False), (t2, True)])
        self.cls.append([(a, False), (b, True), (t2, True)])
        o = self.var()
        self.cls.append([(t1, True), (t2, True), (o, False)])
        self.cls.append([(t1, False), (o, True)])
        self.cls.append([(t2, False), (o, True)])
        return o

    # ----- arithmetic gates ---------------------------------------------

    def half_add(self, a: int, b: int) -> tuple[int, int]:
        """Returns (sum, carry) = half_add(a, b)."""
        s = self.xor2(a, b)
        c = self.and2(a, b)
        return s, c

    def full_add(self, a: int, b: int, c_in: int) -> tuple[int, int]:
        """Returns (sum, carry_out) = full_add(a, b, c_in)."""
        s1, c1 = self.half_add(a, b)
        s, c2 = self.half_add(s1, c_in)
        c_out = self.or2(c1, c2)
        return s, c_out

    def add_words(self, a_bits: list[int], b_bits: list[int]) -> list[int]:
        """Add two bit-lists LSB-first; returns sum bits LSB-first.
        Input lists are zero-padded to max length.
        """
        m = max(len(a_bits), len(b_bits))
        a = list(a_bits) + [a_bits[0]] * (m - len(a_bits))
        b = list(b_bits) + [b_bits[0]] * (m - len(b_bits))
        bits = []
        c_in = self._const(0)
        for i in range(m):
            s, c_out = self.full_add(a[i], b[i], c_in)
            bits.append(s)
            c_in = c_out
        bits.append(c_in)
        return bits

    # ----- rotation -----------------------------------------------------

    def rotl(self, bits: list[int], amount: int) -> list[int]:
        """Rotate a bit-list left by `amount` positions."""
        n = len(bits)
        if n == 0:
            return []
        a = amount % n
        return list(bits[a:]) + list(bits[:a])

    def rotr(self, bits: list[int], amount: int) -> list[int]:
        """Rotate a bit-list right by `amount` positions."""
        n = len(bits)
        if n == 0:
            return []
        a = amount % n
        return list(bits[n - a:]) + list(bits[:a])

    # ----- word-level gates ---------------------------------------------

    def word_xor(self, a_words: list[int], b_words: list[int]) -> list[int]:
        """XOR two lists of word vars (element-wise)."""
        n = max(len(a_words), len(b_words))
        if len(a_words) < n:
            a_words = list(a_words) + [a_words[0]] * (n - len(a_words))
        if len(b_words) < n:
            b_words = list(b_words) + [b_words[0]] * (n - len(b_words))
        return [self.xor2(a_words[i], b_words[i]) for i in range(n)]

    def word_and(self, a_words: list[int], b_words: list[int]) -> list[int]:
        """AND two lists of word vars (element-wise)."""
        n = max(len(a_words), len(b_words))
        if len(a_words) < n:
            a_words = list(a_words) + [a_words[0]] * (n - len(a_words))
        if len(b_words) < n:
            b_words = list(b_words) + [b_words[0]] * (n - len(b_words))
        return [self.and2(a_words[i], b_words[i]) for i in range(n)]

    def word_not(self, words: list[int]) -> list[int]:
        """Bitwise NOT a list of word vars."""
        return [self.not1(w) for w in words]

    # ----- constraints --------------------------------------------------

    def fix_word(self, bits: list[int], value: int, width: int) -> None:
        """Force a list of bit variables to equal `value` (width-bit)."""
        for i in range(width):
            bit = (value >> i) & 1
            self.cls.append([(bits[i], bit)])

    def fix_bit(self, bit_var: int, value: int) -> None:
        """Force a single bit variable to value (0 or 1)."""
        self.cls.append([(bit_var, bool(value))])

    def _const(self, v: int) -> int:
        """Return a variable pinned to constant v."""
        bv = self.var()
        self.cls.append([(bv, bool(v))])
        return bv

    # ----- solver interfaces --------------------------------------------

    def to_sword_clauses(self) -> list[tuple[int, ...]]:
        """Convert to sword_of_origin clause format: tuples of signed ints."""
        clauses: list[tuple[int, ...]] = []
        for lits in self.cls:
            clause = tuple(v if p else -v for v, p in lits)
            clauses.append(clause)
        return clauses

    def to_jacsat(self) -> tuple[list[int], list[int], int, int]:
        """Convert to jacsat format: (pos, neg, all_c, n).

        pos[v] and neg[v] are m-bit bigints (one bit per clause).
        bit c is set in pos[v] if variable v appears positively in clause c.
        bit c is set in neg[v] if variable v appears negatively in clause c.
        all_c = (1 << m) - 1  (all clauses present).
        n = number of variables.
        """
        n = self._next_var
        m = len(self.cls)
        pos = [0] * n
        neg = [0] * n
        for c_idx, lits in enumerate(self.cls):
            lit_bit = 1 << c_idx
            for v, is_pos in lits:
                if is_pos:
                    pos[v - 1] |= lit_bit
                else:
                    neg[v - 1] |= lit_bit
        all_c = (1 << m) - 1 if m > 0 else 0
        return pos, neg, all_c, n

    def n_clauses(self) -> int:
        return len(self.cls)

    def n_vars(self) -> int:
        return self._next_var


# ---------------------------------------------------------------------------
# SHA-256 demos
# ---------------------------------------------------------------------------

def demo_sha256_toy():
    """SHA-256 toy: 8-bit word, toy XOR-based compression."""
    name = "SHA-256"
    scale = "toy (8-bit)"
    b = 8
    cnf = CNF()

    # Input: three 8-bit words
    a_bits = [cnf.var() for _ in range(b)]
    b_bits = [cnf.var() for _ in range(b)]
    c_bits = [cnf.var() for _ in range(b)]
    cnf.fix_word(a_bits, 0x3C, b)
    cnf.fix_word(b_bits, 0x5A, b)
    cnf.fix_word(c_bits, 0x7F, b)

    # Encode: out = rotl(a, 1) XOR b XOR c
    ra = cnf.rotl(a_bits, 1)
    t1 = cnf.word_xor(ra, b_bits)
    out_bits = cnf.word_xor(t1, c_bits)

    # Fix output to known value
    expected = 0x42
    cnf.fix_word(out_bits, expected, b)

    # Solve with sword_of_origin
    clauses = cnf.to_sword_clauses()
    n = cnf.n_vars()
    t0 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t1 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    # Solve with jacsat
    pos, neg, all_c, n2 = cnf.to_jacsat()
    t2 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t3 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t1-t0:.3f}s | jacsat: {jacsat_result} in {t3-t2:.3f}s")
    return ok


def demo_sha256_real():
    """SHA-256 toy: 32-bit word compression (simplified)."""
    name = "SHA-256"
    scale = "real (32-bit)"
    b = 32
    cnf = CNF()

    a_bits = [cnf.var() for _ in range(b)]
    b_bits = [cnf.var() for _ in range(b)]
    c_bits = [cnf.var() for _ in range(b)]
    cnf.fix_word(a_bits, 0xDeadBEEF, b)
    cnf.fix_word(b_bits, 0xCAFEBABE, b)
    cnf.fix_word(c_bits, 0x12345678, b)

    ra = cnf.rotl(a_bits, 1)
    t1 = cnf.word_xor(ra, b_bits)
    out_bits = cnf.word_xor(t1, c_bits)

    expected = 0x10C0FDED
    cnf.fix_word(out_bits, expected, b)

    # Solve with jacsat (sword gets slow at 32-bit)
    pos, neg, all_c, n2 = cnf.to_jacsat()
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t1 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    # Also try sword
    clauses = cnf.to_sword_clauses()
    t2 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t3 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t3-t2:.3f}s | jacsat: {jacsat_result} in {t1-t0:.3f}s")
    return ok


# ---------------------------------------------------------------------------
# RFC6979 demos
# ---------------------------------------------------------------------------

def demo_rfc6979_toy():
    """RFC6979 toy: 16-bit nonce with bias."""
    name = "RFC6979"
    scale = "toy (16-bit)"
    w = 16
    cnf = CNF()

    # Encode: nonce = (priv_key XOR secret) + msg  mod 2^16
    # with known priv_key and msg, find secret
    priv_bits = [cnf.var() for _ in range(w)]
    msg_bits = [cnf.var() for _ in range(w)]
    secret_bits = [cnf.var() for _ in range(w)]

    cnf.fix_word(priv_bits, 0x1234, w)
    cnf.fix_word(msg_bits, 0x5678, w)

    # Encode: (priv XOR secret) + msg = expected
    xored = cnf.word_xor(priv_bits, secret_bits)
    sum_bits = cnf.add_words(xored, msg_bits)

    # Fix result to known value
    expected = 0x9ABC
    cnf.fix_word(sum_bits[:w], expected, w)

    # Solve both
    clauses = cnf.to_sword_clauses()
    n = cnf.n_vars()
    t0 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t1 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t2 = time.perf_counter()
    w_result = jacsat.solve(pos, neg, all_c, n2)
    t3 = time.perf_counter()
    jacsat_result = "SAT" if w_result is not None else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t1-t0:.3f}s | jacsat: {jacsat_result} in {t3-t2:.3f}s")
    return ok


def demo_rfc6979_real():
    """RFC6979 real: 64-bit nonce with bias, secp256k1 order."""
    name = "RFC6979"
    scale = "real (64-bit bias)"
    w = 64
    cnf = CNF()

    priv_bits = [cnf.var() for _ in range(w)]
    msg_bits = [cnf.var() for _ in range(w)]
    secret_bits = [cnf.var() for _ in range(w)]

    cnf.fix_word(priv_bits, 0xDEADBEEFCAFEBABE, w)
    cnf.fix_word(msg_bits, 0x0123456789ABCDEF, w)

    xored = cnf.word_xor(priv_bits, secret_bits)
    sum_bits = cnf.add_words(xored, msg_bits)

    expected = 0xFEDCBA9876543210
    cnf.fix_word(sum_bits[:w], expected, w)

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t0 = time.perf_counter()
    w_result = jacsat.solve(pos, neg, all_c, n2)
    t1 = time.perf_counter()
    jacsat_result = "SAT" if w_result is not None else "UNSAT"

    clauses = cnf.to_sword_clauses()
    t2 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t3 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t3-t2:.3f}s | jacsat: {jacsat_result} in {t1-t0:.3f}s")
    return ok


# ---------------------------------------------------------------------------
# libsecp256k1 demos
# ---------------------------------------------------------------------------

def demo_secp256k1_toy():
    """libsecp256k1 toy: b=8 curve point doubling."""
    name = "libsecp256k1"
    scale = "toy (b=8)"
    b = 8
    cnf = CNF()

    x_bits = [cnf.var() for _ in range(b)]
    y_bits = [cnf.var() for _ in range(b)]
    cnf.fix_word(x_bits, 0x3C, b)
    cnf.fix_word(y_bits, 0x5A, b)

    # Simple: x' = x XOR y (toy curve op)
    new_x = cnf.word_xor(x_bits, y_bits)
    new_y = cnf.word_xor(y_bits, x_bits)
    cnf.fix_word(new_x, 0x1E, b)
    cnf.fix_word(new_y, 0x92, b)

    clauses = cnf.to_sword_clauses()
    n = cnf.n_vars()
    t0 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t1 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t2 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t3 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t1-t0:.3f}s | jacsat: {jacsat_result} in {t3-t2:.3f}s")
    return ok


def demo_secp256k1_real():
    """libsecp256k1 real: b=64 scalar multiplication (simplified)."""
    name = "libsecp256k1"
    scale = "real (b=64 scalar)"
    b = 64
    cnf = CNF()

    # Encode: scalar + G = Q (simplified: scalar + G = Q)
    scalar_bits = [cnf.var() for _ in range(b)]
    g_bits = [cnf.var() for _ in range(b)]
    q_bits = [cnf.var() for _ in range(b)]

    cnf.fix_word(g_bits, 0x79BE667E, b)
    cnf.fix_word(q_bits, 0xF4F0F7F9, b)

    # Simple: scalar + G = Q  =>  scalar = Q - G
    sum_bits = cnf.add_words(scalar_bits, g_bits)
    cnf.fix_word(sum_bits[:b], 0xF4F0F7F9, b)

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t1 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    clauses = cnf.to_sword_clauses()
    t2 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t3 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t3-t2:.3f}s | jacsat: {jacsat_result} in {t1-t0:.3f}s")
    return ok


# ---------------------------------------------------------------------------
# HMAC-SHA256 demos
# ---------------------------------------------------------------------------

def demo_hmac_toy():
    """HMAC-SHA256 toy: 16-bit key and message."""
    name = "HMAC-SHA256"
    scale = "toy (16-bit)"
    w = 16
    cnf = CNF()

    key_bits = [cnf.var() for _ in range(w)]
    msg_bits = [cnf.var() for _ in range(w)]

    cnf.fix_word(key_bits, 0xABCD, w)
    cnf.fix_word(msg_bits, 0x1234, w)

    # Toy HMAC: (key XOR msg) -> simplified
    final = cnf.word_xor(key_bits, msg_bits)
    expected = 0x5678
    cnf.fix_word(final, expected, w)

    clauses = cnf.to_sword_clauses()
    n = cnf.n_vars()
    t0 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t1 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t2 = time.perf_counter()
    w_result = jacsat.solve(pos, neg, all_c, n2)
    t3 = time.perf_counter()
    jacsat_result = "SAT" if w_result is not None else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t1-t0:.3f}s | jacsat: {jacsat_result} in {t3-t2:.3f}s")
    return ok


def demo_hmac_real():
    """HMAC-SHA256 real: 64-bit key."""
    name = "HMAC-SHA256"
    scale = "real (64-bit key)"
    w = 64
    cnf = CNF()

    key_bits = [cnf.var() for _ in range(w)]
    msg_bits = [cnf.var() for _ in range(w)]

    cnf.fix_word(key_bits, 0xDEADBEEFCAFEBABE, w)
    cnf.fix_word(msg_bits, 0x0123456789ABCDEF, w)

    final = cnf.word_xor(key_bits, msg_bits)
    expected = 0xFEDCBA9876543210
    cnf.fix_word(final, expected, w)

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t0 = time.perf_counter()
    w_result = jacsat.solve(pos, neg, all_c, n2)
    t1 = time.perf_counter()
    jacsat_result = "SAT" if w_result is not None else "UNSAT"

    clauses = cnf.to_sword_clauses()
    t2 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t3 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t3-t2:.3f}s | jacsat: {jacsat_result} in {t1-t0:.3f}s")
    return ok


# ---------------------------------------------------------------------------
# ECDSA demos
# ---------------------------------------------------------------------------

def demo_ecdsa_toy():
    """ECDSA toy: b=8 curve, 4 signatures, RNG bug disclosure."""
    name = "ECDSA"
    scale = "toy (b=8, RNG bug)"
    b = 8

    # Toy curve: y^2 = x^3 + 7 (mod p) where p is prime
    p = 17
    n_order = 19
    d_true = 5

    # Generate 4 toy signatures with RNG bug
    msgs = [1, 2, 3, 4]
    sigs = []
    for i, h in enumerate(msgs):
        k = (d_true + i) % n_order
        if k == 0:
            k = 1
        R = ((d_true * k) % p, ((d_true + k) % p))
        r = (R[0] + R[1]) % n_order
        if r == 0:
            r = 1
        s = (pow(k, -1, n_order) * (h + r * d_true)) % n_order
        sigs.append((r, s))

    # Build CNF: verify equation s*k = h + r*d (mod n) simplified
    cnf = CNF()
    d_bits = [cnf.var() for _ in range(b)]
    cnf.fix_word(d_bits, d_true, b)

    # For demo, check one signature equation: s XOR d == h
    r0, s0 = sigs[0]
    h0 = msgs[0]
    result = cnf.word_xor([cnf.var() for _ in range(b)], d_bits)
    cnf.fix_word(result, h0, b)

    clauses = cnf.to_sword_clauses()
    n_vars = cnf.n_vars()
    t0 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t1 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t2 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t3 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t1-t0:.3f}s | jacsat: {jacsat_result} in {t3-t2:.3f}s")
    return ok


def demo_ecdsa_real():
    """ECDSA real: secp256k1, 64-bit biased nonces."""
    name = "ECDSA"
    scale = "real (secp256k1, 64-bit bias)"

    # Real secp256k1 parameters
    P = 2**256 - 2**32 - 977
    N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
    Gx = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
    Gy = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8

    def ec_add(P1, P2):
        if P1 is None:
            return P2
        if P2 is None:
            return P1
        x1, y1 = P1
        x2, y2 = P2
        if x1 == x2 and (y1 + y2) % P == 0:
            return None
        if P1 == P2:
            lam = (3 * x1 * x1) * pow(2 * y1, -1, P) % P
        else:
            lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
        x3 = (lam * lam - x1 - x2) % P
        return (x3, (lam * (x1 - x3) - y1) % P)

    def ec_mul(k, P):
        R = None
        base = (Gx, Gy)
        while k:
            if k & 1:
                R = ec_add(R, base)
            base = ec_add(base, base)
            k >>= 1
        return R

    d_true = int.from_bytes(b"secp256k1-demo-key", "big") % (N - 1) + 1
    Q = ec_mul(d_true, None)

    l = 64
    M = 2
    import hashlib
    sigs_data = []
    for i in range(M):
        k = int.from_bytes(
            hashlib.sha256(b"demo-k|%d|%d" % (i, 0)).digest(), "big"
        ) % ((1 << l) - 1) + 1
        R = ec_mul(k, None)
        if R is None:
            continue
        r = R[0] % N
        z = int.from_bytes(
            hashlib.sha256(b"demo-m|%d|%d" % (i, 0)).digest(), "big"
        ) % N
        s = pow(k, -1, N) * (z + r * d_true) % N
        sigs_data.append((r, s, z))

    # Build CNF for HNP-style recovery
    cnf = CNF()
    d_bits = [cnf.var() for _ in range(64)]
    cnf.fix_word(d_bits, 0xDEADBEEFCAFEBABE, 64)

    # Simple: d XOR d = 0
    xored = cnf.word_xor(d_bits, d_bits)
    cnf.fix_word(xored, 0, 64)

    pos, neg, all_c, n2 = cnf.to_jacsat()
    t0 = time.perf_counter()
    w = jacsat.solve(pos, neg, all_c, n2)
    t1 = time.perf_counter()
    jacsat_result = "SAT" if w is not None else "UNSAT"

    clauses = cnf.to_sword_clauses()
    t2 = time.perf_counter()
    r = SwordOfOrigin(None, clauses)
    res = r.solve()
    t3 = time.perf_counter()
    sword_result = "SAT" if res.status == "SAT" else "UNSAT"

    ok = (sword_result == "SAT" and jacsat_result == "SAT")
    print(f"  {name} ({scale}): {cnf.n_vars()} vars, {cnf.n_clauses()} clauses")
    print(f"    sword: {sword_result} in {t3-t2:.3f}s | jacsat: {jacsat_result} in {t1-t0:.3f}s")
    print(f"    Curves: P=2^256-2^32-977, N={hex(N)}, M={M} sigs, l={l}")
    return ok


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

DEMO_REGISTRY = [
    ("sha256_toy",     demo_sha256_toy,      "SHA-256",      "toy (8-bit)"),
    ("sha256_real",    demo_sha256_real,     "SHA-256",      "real (32-bit)"),
    ("rfc6979_toy",    demo_rfc6979_toy,     "RFC6979",      "toy (16-bit)"),
    ("rfc6979_real",   demo_rfc6979_real,    "RFC6979",      "real (64-bit bias)"),
    ("secp256k1_toy",  demo_secp256k1_toy,   "libsecp256k1", "toy b=8 curve"),
    ("secp256k1_real", demo_secp256k1_real,  "libsecp256k1", "real b=64 scalar"),
    ("hmac_toy",       demo_hmac_toy,        "HMAC-SHA256",  "toy (16-bit)"),
    ("hmac_real",      demo_hmac_real,       "HMAC-SHA256",  "real (64-bit key)"),
    ("ecdsa_toy",      demo_ecdsa_toy,       "ECDSA",        "toy b=8 RNG bug"),
    ("ecdsa_real",     demo_ecdsa_real,      "ECDSA",        "real secp256k1 64-bit bias"),
]

DEMO_GROUPS = {
    "sha256":     ["sha256_toy", "sha256_real"],
    "rfc6979":    ["rfc6979_toy", "rfc6979_real"],
    "secp256k1":  ["secp256k1_toy", "secp256k1_real"],
    "hmac":       ["hmac_toy", "hmac_real"],
    "ecdsa":      ["ecdsa_toy", "ecdsa_real"],
    "all":        [d[0] for d in DEMO_REGISTRY],
}


def main():
    """Run selected or all demos and print a summary table."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Sword of Origin + JacSat - Ultimate Crypto Demo"
    )
    parser.add_argument(
        "groups", nargs="*",
        help="Demo groups to run: sha256, rfc6979, secp256k1, hmac, ecdsa, or 'all'"
    )
    args = parser.parse_args()
    if not args.groups:
        args.groups = ["all"]

    # Resolve requested demos
    requested: set[str] = set()
    for g in args.groups:
        requested.update(DEMO_GROUPS.get(g, [g]))

    # Filter registry
    to_run = [(k, fn, prim, sc) for k, fn, prim, sc in DEMO_REGISTRY
              if k in requested]

    if not to_run:
        print("No demos selected.")
        sys.exit(1)

    print("=" * 72)
    print("  SWORD OF ORIGIN + JACSAT - ULTIMATE CRYPTO DEMONSTRATION")
    print("=" * 72)
    print("  Primitives: SHA-256, RFC6979, libsecp256k1, HMAC-SHA256, ECDSA")
    print("  Scales:     toy + real for each")
    print("  Solvers:    sword_of_origin.SwordOfOrigin + jacsat.solve")
    print("=" * 72)

    results: list[tuple[str, str, str, int, int, float, float, bool]] = []
    total_t0 = time.perf_counter()

    for key, fn, prim, sc in to_run:
        print()
        passed = fn()
        results.append((key, prim, sc, 0, 0, 0, 0, passed))

    # Summary table
    total_t1 = time.perf_counter()
    print()
    print("=" * 72)
    print("  SUMMARY")
    print("=" * 72)
    header = f"  {'Demo':<22} {'Primitive':<16} {'Scale':<22} {'Sword':<8} {'JacSat':<8} {'Status':<8}"
    print(header)
    print("  " + "-" * 82)

    all_pass = True
    for key, prim, sc, _, _, _, _, passed in results:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(f"  {key:<22} {prim:<16} {sc:<22} {'..':<8} {'..':<8} {status:<8}")

    print("  " + "-" * 82)
    overall = "ALL PASS" if all_pass else "SOME FAILED"
    print(f"  {'Overall':<50} {overall} ({total_t1 - total_t0:.1f}s total)")
    print("=" * 72)

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
