"""CNF assembly and solver adapters for the RFC6979 inverter experiments."""
from __future__ import annotations

import time

from sha256_cnf import CNF, nonce_cnf

SOLVERS = ("cadical", "jacsat")


def build(meta, public, truth, *, core="rfc6979", rounds=64,
          pin_d=False, pin_full=False, pin_leak=False, leak_zero=False,
          m=None, counter_bits=5, pin_counter=False):
    """Build a shared-d CNF for m signatures (no ECDSA tail).

    d            : 256 vars shared by every signature (unless pin_d)
    z_i          : constants, taken from public[i]["z"]
    nonce_i      : SHA/HMAC/DRBG output bytes (32 bytes of 8 literals)
    leak_i       : top nibble of the *effective* nonce (bug + low-S applied)

    Modelling the effective nonce is what makes a pinned truth instance
    satisfiable: the corpus signer uses k = DRBG(...) mod 2^(256-mask_bits)
    (truncate) or the first DRBG output with that many high zero bits
    (filter), and then publishes s = min(s_0, n-s_0).  The circuit therefore
    ignores/forces the discarded high DRBG bits and selects k or n-k with one
    fresh literal (see effective_nonce).
    """
    m = m or len(public)
    mask_bits, mask_mode = _mask_params(meta)
    c = CNF()
    d_lits = [c.var() for _ in range(256)]
    if pin_d:
        _pin_bits(c, d_lits, as_int(meta["d"]))

    leak_lits = []
    full_lits = []
    sign_lits = []
    counter_lits = []
    out_lits = []
    for i in range(m):
        z = as_int(public[i]["z"])
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        cv = as_int(truth[i].get("c", 0)) if "c" in truth[i] else 0
        if core == "libsecp":
            idx = 0
            if pin_counter:
                if cv >= (1 << counter_bits):
                    raise ValueError(
                        "truth counter %d does not fit in counter_bits=%d; "
                        "pinning would truncate it silently -- rerun with "
                        "--counter-bits %d" % (cv, counter_bits,
                                              max(1, cv.bit_length())))
                c_lits = [(cv >> j) & 1 for j in range(counter_bits)]
            else:
                c_lits = [c.var() for _ in range(counter_bits)]
            extra = counter_extra_bytes(c_lits)
        else:
            idx = cv if mask_mode == "filter" else 0
            c_lits = []
            extra = None
        counter_lits.append(c_lits)
        out, prev = nonce_cnf(c, d_lits, z_bits, rounds=rounds, core=core,
                              index=idx, return_prev=True, extra_bytes=extra)
        out_lits.append(out)
        if mask_bits and mask_mode == "filter":
            for p in prev:
                c.add_clause(_top_bits(p, mask_bits))   # rejected: not all zero
        k_eff, sign, _k_m = effective_nonce(
            c, out, mask_bits=mask_bits, mask_mode=mask_mode)
        nib = _nibble(k_eff)
        leak_lits.append(nib)
        sign_lits.append(sign)
        if pin_leak or leak_zero:
            vals = 0 if leak_zero else (as_int(truth[i]["k_eff"]) >> 252) & 0xF
            _pin_bits(c, nib, vals)
        if pin_full:
            # all 256 bits of the DRBG output, pre mask / pre low-S
            tv = as_int(truth[i].get("k_raw", truth[i]["k_drbg"]))
            _pin_bytes(c, out, tv)
            full_lits += [lit for byte in out for lit in byte]

    return {"cnf": c, "d_lits": d_lits, "leak_lits": leak_lits,
            "full_lits": full_lits, "sign_lits": sign_lits,
            "counter_lits": counter_lits, "out_lits": out_lits,
            "m": m, "core": core, "rounds": rounds,
            "mask_bits": mask_bits, "mask_mode": mask_mode}


def solve_cadical(c, *, time_limit=None):
    from pysat.solvers import Cadical195
    t0 = time.time()
    s = Cadical195(bootstrap_with=c.clauses)
    # pysat solve_limited uses a budget in conflicts, not seconds; no timer.
    sat = s.solve()
    model = s.get_model() if sat else None
    s.delete()
    return sat, model, time.time() - t0


def _solver_dir():
    """Locate the bundled Skeleton Key directory ("deadman/skeleton_key",
    formerly deadman/solver: jacsat, unified_sat, anf_lift, gate_lift).

    The lab is usable both as deadman/lab/rfc6979lab and from a copied-out
    tree; walk up to the first directory that actually contains the solver
    instead of hard-coding a path relative to one checkout layout.  The old
    `solver` name is still accepted for copied-out trees.
    """
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    env = os.environ.get("RFC6979_SOLVER_DIR")
    if env and os.path.isfile(os.path.join(env, "jacsat.py")):
        return env
    p = here
    for _ in range(8):
        for name in ("skeleton_key", "solver"):
            for rel in (name, os.path.join("deadman", name)):
                cand = os.path.join(p, rel)
                if (os.path.isfile(os.path.join(cand, "jacsat.py")) and
                        os.path.isfile(os.path.join(cand, "unified_sat.py"))):
                    return cand
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    raise ImportError("cannot locate deadman/skeleton_key (the Skeleton Key) "
                      "next to %s" % here)


def solve_jacsat(c, *, budget=1 << 30):
    """Use the live Skeleton Key solver from deadman/skeleton_key/."""
    import sys
    root = _solver_dir()
    if root not in sys.path:
        sys.path.insert(0, root)
    import jacsat  # noqa: E402

    t0 = time.time()
    cls = []
    for cl in c.clauses:
        if not cl:
            continue
        cls.append([(abs(l) - 1, l > 0) for l in cl])
    pos, neg, all_c, n = jacsat.pack_cols(cls, c.n, budget=budget)
    w = jacsat.solve(pos, neg, all_c, n)
    dt = time.time() - t0
    if w is None:
        return False, None, dt
    # bit v = value of zero-indexed variable v
    return True, w, dt




def solve_unified(c, *, max_window_bits=None, max_chunks=None, use_lift=True,
                  max_lift_cols=None, max_lift_rows=None):
    """Unified GF(2)+truth-table solver from deadman/skeleton_key/unified_sat.py.

    Caps are RESOURCE caps, not "2^bits" magic:
      * max_lift_cols  = number of monomials (= dense GF(2) columns) kept;
      * max_lift_rows  = number of active clauses (= rows) kept;
      * max_window_bits= log2 of a truth table (2^b entries per local window).
    The dense rref cost is ~ rows * cols^2 / 64 machine words, so we pick a
    ~256 MiB matrix budget and keep truth tables at 2^16 (large circuits) or
    2^20 (small, exact instances).
    """
    import os
    import sys
    root = _solver_dir()
    if root not in sys.path:
        sys.path.insert(0, root)
    import jacsat  # deadman/skeleton_key/jacsat.py
    from unified_sat import solve_unified as _solve, SearchBudgetExceeded

    if max_lift_cols is None:
        max_lift_cols = 4096 if c.n > 50_000 else 1 << 16
    if max_lift_rows is None:
        # 256 MiB dense-int budget; rows are cols-bit Python ints
        max_lift_rows = max(2000, (1 << 28) // max(1, max_lift_cols))
        max_lift_rows = min(max_lift_rows, 80000)
    if max_window_bits is None:
        max_window_bits = 16 if c.n > 10_000 else 20

    cls = []
    for cl in c.clauses:
        cls.append([(abs(l) - 1, l > 0) for l in cl])
    pos, neg, all_c, n = jacsat.pack_cols(cls, c.n)
    t0 = time.time()
    try:
        w = _solve(pos, neg, all_c, n, max_window_bits=max_window_bits,
                   max_chunks=max_chunks, use_lift=use_lift,
                   max_lift_cols=max_lift_cols, max_lift_rows=max_lift_rows)
        return (w is not None), w, time.time() - t0
    except SearchBudgetExceeded:
        return None, None, time.time() - t0


def model_bits(model, lits, jacsat=False):
    if jacsat:
        return [(model >> (abs(l) - 1)) & 1 for l in lits]
    ms = set(x for x in model if x > 0)
    return [1 if (l > 0 and l in ms) or (l < 0 and -l not in ms) else 0 for l in lits]


def model_d(model, d_lits, jacsat=False):
    bits = model_bits(model, d_lits, jacsat)
    return int("".join(map(str, bits)), 2)


def model_nonce(model, byte_lits, jacsat=False):
    out = bytearray()
    for byte in byte_lits:
        bits = model_bits(model, byte, jacsat)
        out.append(int("".join(map(str, bits)), 2))
    return bytes(out)


# ---------------------------------------------------------- ECDSA tail
def add_w(c, a, b):
    n = len(a); out = [0] * n; carry = 0
    rec = getattr(c, "record_fa_chain", None)
    chain = [] if rec is not None else None
    for i in range(n):
        s, nxt = c.FA(a[i], b[i], carry)
        if chain is not None:
            chain.append((a[i], b[i], carry, s, nxt))
        out[i] = s
        carry = nxt
    if chain is not None:
        rec(chain)
    return out


def naf_digits(k):
    digits = []
    position = 0
    while k:
        if k & 1:
            digit = 2 - (k & 3)
            if digit == -1:
                k += 1
            digits.append((position, digit))
            k >>= 1
        else:
            k >>= 1
        position += 1
    return digits


def mul_const(c, x, k, width):
    digits = naf_digits(k)
    if not digits:
        return [0] * width
    rows = []
    offset = 0
    for position, digit in digits:
        row = [0] * width
        if digit == 1:
            for j, b in enumerate(x):
                if j + position < width:
                    row[j + position] = b
        else:
            for j in range(width - position):
                b = x[j] if j < len(x) else 0
                row[j + position] = c.notl(b)
            offset = (offset + (1 << position)) & ((1 << width) - 1)
        rows.append(row)
    if offset:
        rows.append(const_word_lsb(offset, width))
    acc = rows[0]
    for row in rows[1:]:
        acc = add_w(c, acc, row)
    return acc


def const_word_lsb(v, width):
    return [(v >> i) & 1 for i in range(width)]


def _bits_of_bytes_lsb(byte_lits):
    bits = []
    for bi in range(len(byte_lits) - 1, -1, -1):
        byte = byte_lits[bi]
        for j in range(7, -1, -1):
            bits.append(byte[j])
    return bits


N_ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141


def as_int(x) -> int:
    """Accept both ints and 0x-prefixed hex strings (corpus rows do both)."""
    return x if isinstance(x, int) else int(x, 16)


def _fix(c, lit, value: int):
    """Assert a literal to 0/1, folding constants exactly."""
    value = 1 if value else 0
    if lit == value:
        return
    if value:
        c.add_clause([lit])
    else:
        c.add_clause([c.notl(lit)])


def _sub_const(c, x_lsb, k: int, width: int = 256):
    """k - x mod 2**width for LSB-first literals x < 2**width."""
    out = []
    carry = 1                    # k + (2**w - 1 - x) + 1 == k - x  (mod 2**w)
    for i in range(width):
        bit, carry = c.FA((k >> i) & 1, c.notl(x_lsb[i]), carry)
        out.append(bit)
    return out


def _top_bits(byte_lits, b: int):
    """The b most-significant bits of a big-endian byte-literal list."""
    bits = []
    for byte in byte_lits:
        bits.extend(byte)
        if len(bits) >= b:
            break
    if len(bits) < b:
        raise ValueError("b exceeds nonce width")
    return bits[:b]


def _nibble(k_lsb):
    """Top four bits of an LSB-first 256-bit literal list, MSB first."""
    return [k_lsb[255], k_lsb[254], k_lsb[253], k_lsb[252]]


def _pin_bits(c, lits, value: int):
    n = len(lits)
    for j, lit in enumerate(lits):
        _fix(c, lit, (value >> (n - 1 - j)) & 1)


def _pin_bytes(c, out_bytes, value: int):
    for byte_i, byte in enumerate(out_bytes):
        for bit_i, lit in enumerate(byte):
            _fix(c, lit, (value >> (255 - (8 * byte_i + bit_i))) & 1)


def _mask_params(meta):
    mb = as_int(meta.get("mask_bits", 0))
    mm = meta.get("mask_mode", "truncate") or "truncate"
    if mm not in ("truncate", "filter", "honest"):
        raise ValueError(mm)
    return mb, mm


def counter_extra_bytes(counter_lits, width: int = 32):
    """libsecp extra-entropy bytes: LE32 counter literal list || 0^28.

    ``counter_lits`` is LSB-first: index i is integer bit i.  RFC6979/Bitcoin
    Core passes the 32-byte little-endian counter as ``data32`` in the seed
    ``key32 || msg32 || data32``.  Byte literals here are MSB-first, so bit i
    lands at byte[i//8], position 7 - (i % 8).
    """
    out = [[0] * 8 for _ in range(width)]
    for i, lit in enumerate(counter_lits):
        if i >= 8 * width:
            raise ValueError("counter wider than extra data")
        out[i // 8][7 - (i % 8)] = lit
    return out


def effective_nonce(c, out_bytes, *, mask_bits=0, mask_mode="truncate",
                    signed=True):
    """The nonce the published signature actually uses.

    corpus.py's bug family (mask_bits=b):
      truncate : k = DRBG output mod 2**(256-b).  The discarded high bits are
                 simply not part of the nonce; a circuit must not constrain
                 them.  (mask_mode='honest' with b=0 is the same code path.)
      filter   : k = DRBG output, accepted only because its top b bits were
                 zero.  Those bits are genuine constraints (see build()).

    Low-S normalisation publishes s = min(s_0, n-s_0), so with respect to the
    published s the effective nonce is +-k.  One fresh selector literal models
    the sign.  It is not a free parameter in a satisfying model of a signature:
    s*k_eff == z + r*d (mod n) has exactly one working sign for any d, and the
    ECDSA x-coordinate check is sign-blind.  Callers may pin it when the
    signer's normalisation decision is known.

    Returns (k_eff_lsb, sign_lit, k_masked_lsb).
    """
    raw = _bits_of_bytes_lsb(out_bytes)          # 256 bits, LSB first
    keep = 256 - mask_bits
    if mask_bits and mask_mode == "truncate":
        k_m = list(raw[:keep]) + [0] * mask_bits
    elif mask_bits and mask_mode == "filter":
        for i in range(keep, 256):
            _fix(c, raw[i], 0)
        k_m = list(raw)
    else:
        k_m = list(raw)

    if not signed:
        return k_m, None, k_m
    sign = c.var()
    neg = _sub_const(c, k_m, N_ORDER, 256)       # n - k_m
    k_eff = [c.MUX(sign, neg[i], k_m[i]) for i in range(256)]
    return k_eff, sign, k_m


def add_tail(c, d_lits_msb, k_eff_lsb, r, s, z, n=N_ORDER, width=515):
    """s*k_eff == z + r*d + q'*n over Z, with q' free in [0, 2n).

    k_eff_lsb is the effective nonce (see effective_nonce), LSB first.  We
    shift by n^2 so that a possibly negative quotient becomes a positive
    258-bit one:

        s*k_eff + n^2 == z + r*d + q'*n,       0 <= q' < 2n.

    The offset also avoids a needless UNSAT for the ~half of signatures whose
    raw quotient is negative.
    """
    d_lsb = list(reversed(d_lits_msb))
    A = mul_const(c, k_eff_lsb, s, width)
    A = add_w(c, A, const_word_lsb(n * n, width))
    Rd = mul_const(c, d_lsb, r, width)
    q = [c.var() for _ in range(258)]
    Qn = mul_const(c, q, n, width)
    B = add_w(c, Rd, Qn)
    B = add_w(c, B, const_word_lsb(z, width))
    eq = 0
    for i in range(width):
        eq = c.OR(eq, c.XOR(A[i], B[i]))
    c.add_clause([c.notl(eq)])
    return eq, q


def build_signed(meta, public, truth, *, core="rfc6979", rounds=64,
                 pin_d=False, pin_full=False, pin_leak=False, leak_zero=False,
                 m=None, tail=True, counter_bits=5, pin_counter=False,
                 top_n=0, top_val=None):
    """Nonce circuit (RFC6979) + 256-bit ECDSA linear tail for m signatures.

    top_n/top_val pin the ``top_n`` most-significant bits of d, i.e. the
    "stage-3 gives me a prefix, find the rest" configuration:
        top_val is those bits **right-aligned** in an n-bit integer
                (top_n=8, val=0x2B means d starts with 10101011).
        If top_val is None the prefix is read from the planted meta["d"].
    Any remaining low bits are free for the solver, so this is exactly the
    amplifier test: does knowing T high bits make the low bits cheap?
    """
    try:                                # package: python -m rfc6979lab...
        from .sha256_cnf import CNF, nonce_cnf
    except ImportError:                 # script: python bench.py / corpus.py
        from sha256_cnf import CNF, nonce_cnf
    m = m or len(public)
    mask_bits, mask_mode = _mask_params(meta)
    c = CNF()
    d_lits = [c.var() for _ in range(256)]
    if pin_d:
        _pin_bits(c, d_lits, as_int(meta["d"]))
    elif top_n:
        if not 0 < top_n <= 256:
            raise ValueError("top_n must be in 1..256")
        if top_val is None:
            prefix = as_int(meta["d"]) >> (256 - top_n)
        else:
            prefix = as_int(top_val) & ((1 << top_n) - 1)
        for j in range(top_n):
            _fix(c, d_lits[j], (prefix >> (top_n - 1 - j)) & 1)
    leak_lits, sign_lits, eqs = [], [], []
    counter_lits = []
    out_lits = []
    for i in range(m):
        z = as_int(public[i]["z"])
        rr = as_int(public[i]["r"])
        ss = as_int(public[i]["s"])
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        cv = as_int(truth[i].get("c", 0)) if "c" in truth[i] else 0
        if core == "libsecp":
            idx = 0
            if pin_counter:
                if cv >= (1 << counter_bits):
                    raise ValueError(
                        "truth counter %d does not fit in counter_bits=%d; "
                        "pinning would truncate it silently -- rerun with "
                        "--counter-bits %d" % (cv, counter_bits,
                                              max(1, cv.bit_length())))
                c_lits = [(cv >> j) & 1 for j in range(counter_bits)]
            else:
                c_lits = [c.var() for _ in range(counter_bits)]
            extra = counter_extra_bytes(c_lits)
        else:
            idx = cv if mask_mode == "filter" else 0
            c_lits = []
            extra = None
        counter_lits.append(c_lits)
        out, prev = nonce_cnf(c, d_lits, z_bits, rounds=rounds, core=core,
                              index=idx, return_prev=True, extra_bytes=extra)
        out_lits.append(out)
        if mask_bits and mask_mode == "filter":
            for p in prev:
                c.add_clause(_top_bits(p, mask_bits))   # rejected: not all zero
        k_eff, sign, _k_m = effective_nonce(
            c, out, mask_bits=mask_bits, mask_mode=mask_mode)
        nib = _nibble(k_eff)
        leak_lits.append(nib)
        sign_lits.append(sign)
        if pin_leak or leak_zero:
            vals = 0 if leak_zero else (as_int(truth[i]["k_eff"]) >> 252) & 0xF
            _pin_bits(c, nib, vals)
        if pin_full:
            # all 256 bits of the DRBG output, pre mask / pre low-S
            tv = as_int(truth[i].get("k_raw", truth[i]["k_drbg"]))
            _pin_bytes(c, out, tv)
        if tail:
            eq, _q = add_tail(c, d_lits, k_eff, rr, ss, z)
            eqs.append(eq)
    return {"cnf": c, "d_lits": d_lits, "leak_lits": leak_lits,
            "sign_lits": sign_lits, "counter_lits": counter_lits,
            "eqs": eqs, "out_lits": out_lits, "m": m, "core": core,
            "rounds": rounds, "mask_bits": mask_bits, "mask_mode": mask_mode}
