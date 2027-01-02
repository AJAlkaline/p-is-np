#!/usr/bin/env python3
"""go.py - one command, no flags to remember.

  python go.py check       sanity-check the lab itself (is the tool broken?)
  python go.py corpus      what is the real 69,596-signature corpus?
  python go.py scan        does the real corpus leak? (~8 min, all tests)
  python go.py prefix 240 [HEXVALUE]   I know the top 240 bits of d
  python go.py key HEXKEY              test a candidate private key

Works from F:\TheOnePiece and from F:\TheOnePiece
fc6979lab; the shell
directory does not matter.  Everything else (bench.py, real_corpus.py,
FLAGS.md) is for tuning.  If you only remember one thing, remember this file
and the verb you wanted.
"""
import os
import sys
import time

# Where am I?  This must not depend on the shell's cwd, because the two
# plausible invocations are `python go.py` (here) and `python ..\go.py`
# (from inside rfc6979lab\), and the earlier string-slicing version resolved
# differently for each.  Resolve the file, then find the directory that has
# the package next to it.
_HERE = os.path.dirname(os.path.abspath(__file__))
_PKG_ROOT = _HERE if os.path.isdir(os.path.join(_HERE, "rfc6979lab")) \
    else os.path.dirname(_HERE)
for _p in (_PKG_ROOT, _HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
# Relative paths (corpus, _runs) then mean the same thing from anywhere.
if os.getcwd() != _PKG_ROOT:
    try:
        os.chdir(_PKG_ROOT)
    except OSError:
        pass

W = 66


def _h(title):
    print("\n" + "=" * W)
    print(title)
    print("=" * W)


def _say(text):
    print("  " + text)


def check():
    """Do the circuit, the corpus generator and the lattice agree?"""
    _h("1. self-test: is the lab internally consistent?")
    from rfc6979lab import corpus, hnp
    from rfc6979lab.circuit import build_signed, model_d, model_bits, as_int
    from rfc6979lab.crypto import N
    from pysat.solvers import Cadical195

    ok = True
    for core, rounds in (("rfc6979", 4), ("libsecp", 9), ("sha256", 2)):
        meta, pub, truth = corpus.make(seed=0, m=1, mask_bits=4,
                                       grind=(core == "libsecp"), low_s=True,
                                       core=core, rounds=rounds)
        # pin_d=True: this checks that the circuit *agrees with the signer*,
        # not that SAT can invert SHA.  Free-d is the experiment, not the test.
        inst = build_signed(meta, pub, truth, core=core, rounds=rounds,
                            pin_d=True, pin_full=True, m=1, counter_bits=5,
                            pin_counter=True)
        s = Cadical195(bootstrap_with=inst["cnf"].clauses)
        sat = s.solve()
        d = model_d(s.get_model(), inst["d_lits"]) if sat else None
        c = ([sum(b << j for j, b in enumerate(model_bits(s.get_model(), cl)))
              for cl in inst["counter_lits"]][:1] if sat else [])
        c_true = [as_int(tr.get("c", 0)) for tr in truth][:1]
        s.delete()
        good = sat and d == as_int(meta["d"]) and c == c_true
        ok &= good
        _say("circuit  %-8s rounds=%-2d  solved=%s  key_recovered=%s  "
             "counter=%s" % (core, rounds, "yes" if sat else "no",
                             "yes" if good else "NO", c))

    meta, pub, truth = corpus.make(seed=0, m=64, mask_bits=4, grind=False,
                                   low_s=True, core="rfc6979", rounds=64)
    t = [as_int(p["r"]) * pow(as_int(p["s"]), -1, N) % N for p in pub]
    u = [as_int(p["z"]) * pow(as_int(p["s"]), -1, N) % N for p in pub]
    ks = [as_int(tr["k_eff"]) for tr in truth]
    leaks = [k >> 248 for k in ks]
    res = hnp.recover_prefix(t, u, leaks, 8, N, tries=32)
    ok &= res.ok
    _say("lattice  64 sigs x 8-bit leak        key_recovered=%s"
         % ("yes" if res.ok else "NO"))
    print("\n  VERDICT: %s" % ("all three pillars agree" if ok
                               else "SOMETHING IS BROKEN - read above"))
    return ok


def corpus_report():
    """Fingerprint the real signatures; no solving needed."""
    _h("2. the real corpus: what kind of signer made it?")
    from rfc6979lab import real_corpus as rc
    rows = rc.load(rc.DEFAULT_CORPUS)
    n = len(rows)
    R = [r for r, _s, _z in rows]
    S = [s for _r, s, _z in rows]
    low_s = sum(s <= rc.N // 2 for s in S)
    low_r = sum(r < rc.P // 2 for r in R)
    _say("signatures            %d, all under one key" % n)
    _say("repeated nonce        %d  (0 = no lucky break available)"
         % (n - len({r for r, _s, _z in rows})))
    _say("repeated message      %d" % (n - len({z for _r, _s, z in rows})))
    _say("canonical low-S       %d/%d = %.1f%%"
         % (low_s, n, 100.0 * low_s / n))
    _say("canonical low-R       %d/%d = %.1f%%"
         % (low_r, n, 100.0 * low_r / n))
    q, k = rc.verify_rows(rows, rc.parse_pubkey_hex("02%064x" % rc.XQ), 500)
    _say("pubkey check          %d/%d     (x=%s...)" % (q, k, "79f7ebdb"))
    print("""
  Reading: 100% low-R + 100% low-S is not luck, it is a grind loop.  This
  is Bitcoin Core / libsecp256k1 deterministic signing, not a random RNG.
  So there is no reuse bug to exploit, and the nonces are uniform by design.
  That is why the next step (scan) comes back empty if the signer is honest.""")


def scan(deep=True):
    """Ask every leak question that can be answered from public data alone.

    Four families, in increasing cost: repeated nonce, high zeros, low
    zeros / divisibility by 2, and divisibility by odd primes.  A leak in any
    family narrows the key to a small interval and the lattice finds it.
    'null' under every family is a real result: the signer is unbiased.
    """
    _h("3. does the real corpus leak? (a leak would hand us the key)")
    from rfc6979lab import real_corpus as rc
    rows = rc.load(rc.DEFAULT_CORPUS)
    print()
    _say("%d signatures.  Each hypothesis below is stated as a fact about" % len(rows))
    _say("every nonce; 'null' means the fact is false (good for the signer),")
    _say("'HIT' means it is true and the printed d is the private key.")
    t0 = time.time()
    for title, kw in (
            ("nonces are small: |k| <= 2^252", dict(kind="msb", max_exp=4)),
            ("nonces are small: |k| <= 2^248", dict(kind="msb", max_exp=8)),
            ("nonces share low zero bits (2^3 .. 2^16)",
             dict(kind="lsb", max_exp=16)),
            ("nonces share low zero bits (2^20 .. 2^128)",
             dict(kind="lsb", max_exp=128)),
            ("nonces are multiples of an odd prime", dict(kind="factors"))):
        print()
        _say("-- " + title)
        rc.scan(rows, **kw)
    _say("")
    _say("total %.1fs.  If every line above says 'null', this corpus has no" % (time.time() - t0))
    _say("lattice-visible bias and the key must be attacked structurally,")
    _say("not statistically.  That is a result, not a failure.")


def _visible_bytes(rounds):
    """Which of d's 32 bytes the (truncated) HMAC actually reads."""
    import hashlib
    from rfc6979lab.sha256_cnf import libsecp_rounds_py
    d = int.from_bytes(hashlib.sha256(b"probe").digest(), "big")
    z = b"\x11" * 32
    base = libsecp_rounds_py(d, z, b"\x00" * 32, rounds)
    used = []
    for i in range(32):
        d2 = d ^ (0x80 << (8 * (31 - i)))
        if libsecp_rounds_py(d2, z, b"\x00" * 32, rounds) != base:
            used.append(i)
    return used


def prefix(top_n, value=None, rounds=9):
    """Top T bits of d known.  What does that actually buy?"""
    _h("4. prefix: top %d bits of d known, rounds=%d" % (top_n, rounds))
    from rfc6979lab import corpus
    from rfc6979lab.circuit import build_signed, model_d, model_bits, as_int
    from pysat.solvers import Cadical195

    used = _visible_bytes(rounds)
    _say("the hash reads %d of d's 32 bytes at rounds=%d: %s"
         % (len(used), rounds, used if len(used) < 32 else "all"))
    if len(used) < 32:
        _say("  -> this instance is a %d-bit key, not a 256-bit key."
             % (8 * len(used)))
        _say("  -> anything you conclude about 'prefixes' here is about a")
        _say("     toy function.  Use rounds>=16 for the real question.")
    _say("information accounting (important):")
    _say("  the nonce k is GIVEN, so the signature equation already pins d;")
    _say("  the prefix is not what supplies the missing bits.  What the")
    _say("  prefix changes is how much of the arithmetic search is skipped.")
    _say("  the honest way to read a timing below is 'solver effort', not")
    _say("  'bits of information recovered'.")
    print()

    # agree flag only when the caller supplied a prefix
    meta, pub, truth = corpus.make(seed=0, m=1, mask_bits=0, grind=True,
                                   low_s=True, core="libsecp", rounds=rounds)
    d_true = as_int(meta["d"])
    pre = d_true >> (256 - top_n) if value is None else (value & ((1 << top_n) - 1))
    if top_n and pre != d_true >> (256 - top_n):
        _say("WARNING: your prefix disagrees with the planted key; a correct")
        _say("         UNSAT below is the expected answer, not a bug.")
    t0 = time.time()
    inst = build_signed(meta, pub, truth, core="libsecp", rounds=rounds, m=1,
                        tail=True, counter_bits=5, pin_counter=True,
                        top_n=top_n, top_val=pre)
    bt = time.time() - t0
    _say("built %d vars / %d clauses in %.0fs; %d bits still unknown"
         % (inst["cnf"].n, len(inst["cnf"].clauses), bt, 256 - top_n))
    s = Cadical195(bootstrap_with=inst["cnf"].clauses)
    t0 = time.time()
    sat = s.solve()
    st = time.time() - t0
    d = model_d(s.get_model(), inst["d_lits"]) if sat else None
    s.delete()
    if not sat:
        _say("UNSAT in %.1fs  (no key with that prefix exists in this model)"
             % st)
        return
    _say("SAT in %.1fs" % st)
    _say("recovered d = %064x" % d)
    if top_n == 256:
        _say("(nothing was free: this is the planted key)" if d == d_true
             else "(MODEL IS WRONG: please report)")
    elif d == d_true:
        _say("the recovered d equals the planted key")
    else:
        _say("the recovered d is A consistent key, not necessarily the")
        _say("planted one -- see 'information accounting' above")


def key(hexkey):
    """Score a candidate private key against the real corpus."""
    _h("5. candidate key: does it explain the real signatures?")
    from rfc6979lab import real_corpus as rc
    d = int(hexkey.replace("0x", ""), 16)
    rows = rc.load(rc.DEFAULT_CORPUS, limit=500)
    hits, hist = rc.check_convention(rows, d, sample=len(rows))
    print()
    best = max(hits, key=hits.get)
    if hits[best] == 500:
        _say("ANSWER: real key.  Convention '%s' explains all 500 rows."
             % best)
        print("\n  d = %064x" % d)
        print("  WIF (compressed) = %s" % _wif(d))
        print("  WIF (uncompressed) = %s" % _wif(d, compressed=False))
    elif hits[best] > 0:
        _say("PARTIAL: %s explains %d/500. Not the key, or wrong convention."
             % (best, hits[best]))
    else:
        _say("no convention explains any row: this is not the key")
    return hits[best]


def _wif(d, compressed=True):
    import hashlib
    payload = b"\x80" + d.to_bytes(32, "big") + (b"\x01" if compressed else b"")
    chk = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    n = int.from_bytes(payload + chk, "big")
    A = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = A[r] + s
    return "1" * (len(payload) + 4 - len((payload + chk).lstrip(b"\0"))) + s


def main(argv):
    argv = argv[1:]
    if not argv:
        print(__doc__)
        return 0
    cmd, rest = argv[0].lower(), argv[1:]
    if cmd == "check":
        return 0 if check() else 1
    if cmd in ("corpus", "stats"):
        corpus_report()
        return 0
    if cmd == "scan":
        scan()
        return 0
    if cmd in ("prefix", "amplifier"):
        if not rest:
            print("usage: python go.py prefix T        (T = known high bits)")
            print("       python go.py prefix T 0xHEX  (your known prefix)")
            return 2
        n = int(rest[0])
        v, rounds = None, 9
        for tok in rest[1:]:
            if tok.startswith("rounds="):
                rounds = int(tok.split("=", 1)[1])
            else:
                v = int(tok.replace("0x", ""), 16)
        prefix(n, v, rounds)
        return 0
    if cmd == "key":
        if not rest:
            print("usage: python go.py key <64-hex private key>")
            return 2
        return 0 if key(rest[0]) == 500 else 1
    print("unknown command %r; try: check corpus scan prefix key" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
