"""hybrid.py -- a dispatcher over three engines, with cost laws, not vibes.

Engines
    scan    derive.py      class image:  2**b truncated-DRBG evaluations
    lattice hnp.py         nonce-prefix leaks: poly(m), needs ell*m >= ~480
    sat     fixedpoint.py  class fixed point as CNF:  T0 * 2**(alpha*b)

Each law is a function of measured constants, so a new measurement changes a
decision without changing the code.  alpha is *not* claimed: it is read from
analysis/hybrid_alpha*.json when a probe produced one, else from a provisional
band printed with every decision.  `frontier` shows decisions as a grid over
alpha, which is the honest form of the question.

    python -m rfc6979lab.hybrid table
    python -m rfc6979lab.hybrid frontier
    python -m rfc6979lab.hybrid explain --rounds 10 --ell 8 --m 80
    python -m rfc6979lab.hybrid run --corpus DIR --budget 600
"""
from __future__ import annotations

import argparse
import json
import os
import time

from .crypto import N
from .derive import (make_nonce, detect_mask, verify_mask, derive_key,
                     load_corpus, project, _I)

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.dirname(os.path.dirname(HERE))
ANALYSIS = os.path.join(BUNDLE, "analysis")

# ---------------------------------------------------------------- constants
LEAK_FRONTIER = 480          # ell*m, measured: 80x6 ok, 64x6 fail
HNP_POLY = 2.0e4             # seconds at the frontier (dim ~100, pure Python)
T0_PINNED = 12.5             # seconds; fully pinned instance (a LOWER bound)


def profiles():
    """c_h = per-lane seconds per class; P = lanes running concurrently."""
    return {
        "python": dict(c_h=2.7e-3, P=1, note="derive.py as shipped"),
        "pc": dict(c_h=1.0e-6, P=8, note="scalar C, 8 threads"),
        "simd": dict(c_h=3.0e-8, P=32, note="bitsliced AVX-512"),
        "gpu": dict(c_h=3.0e-9, P=1000, note="bitsliced GPU, small farm"),
        "farm": dict(c_h=3.0e-9, P=100000, note="mining-scale GPU farm"),
    }


def visible_bits(core: str, rounds: int, counter_bits: int = 0) -> int:
    r = max(0, int(rounds))
    if core in ("libsecp", "rfc6979"):
        b = 0 if r == 0 else (8 if r < 9 else min(256, 32 * (r - 8)))
        return b + (counter_bits if core == "libsecp" else 0)
    if core in ("sha256", "hmac1"):
        return min(256, 32 * min(r, 8))
    raise ValueError(core)


# ------------------------------------------------------------------ the laws
def load_state():
    st = dict(alpha=0.30, T0=T0_PINNED, source="provisional (probe pending)",
              rows=None)
    for name in ("hybrid_alpha.json", "hybrid_alpha_r10b.json",
                 "hybrid_alpha_r10.json"):
        p = os.path.join(ANALYSIS, name)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if isinstance(d, list):
            rows = d
        else:
            rows = d.get("rows", [])
            if isinstance(rows, dict):
                rows = rows.get("rows", [])
        if rows:
            st["rows"] = rows
        if isinstance(d, dict) and d.get("alpha"):
            st["alpha"] = d["alpha"]
            st["T0"] = d.get("T0", T0_PINNED)
            st["source"] = p
    return st


def cost_scan(b, profile, st):
    p = profiles()[profile]
    return 2.0 ** b * p["c_h"] / p["P"]


def cost_sat(b, profile, st, alpha=None):
    a = st["alpha"] if alpha is None else alpha
    p = profiles()[profile]
    return st["T0"] * 2.0 ** (a * b) / p["P"] ** a


def cost_lattice(m, ell):
    if ell <= 0 or m <= 0:
        return None
    return HNP_POLY * max(1.0, m / 100.0)


# ------------------------------------------------------------------- decide
def decide(rounds, *, m=1, ell=0, core="libsecp", counter_bits=0,
           profile="gpu", budget=None, alpha=None, st=None):
    st = st or load_state()
    b = visible_bits(core, rounds, counter_bits)
    alts = {"scan": cost_scan(b, profile, st),
            "sat": cost_sat(b, profile, st, alpha)}
    leak = cost_lattice(m, ell)
    alts["lattice"] = leak if (leak is not None and m * ell >= LEAK_FRONTIER) \
        else None
    engine = min((k for k, v in alts.items() if v is not None), key=alts.get)
    eta = alts[engine]
    if engine == "lattice":
        why = ("nonce-prefix leak ell*m=%d >= %d: lattice is poly(m) and does "
               "not care about rounds" % (m * ell, LEAK_FRONTIER))
    elif engine == "scan":
        why = ("b=%d class bits: 2**b DRBG evaluations are cheaper than "
               "T0*2**(alpha*b) at this size" % b)
    else:
        why = ("b=%d class bits: T0*2**(alpha*b) with alpha=%.2f, T0=%.1fs "
               "beats 2**b enumeration on %s"
               % (b, st["alpha"] if alpha is None else alpha, st["T0"],
                  profile))
    return dict(engine=engine, eta=eta, why=why, b=b, alternatives=alts,
                alpha=st["alpha"] if alpha is None else alpha,
                alpha_source=st["source"],
                within_budget=(budget is None or eta <= budget))


def _fmt(sec):
    if sec is None:
        return "-"
    if sec != sec or sec == float("inf"):
        return "inf"
    if sec < 1e-9:
        return "%.1fns" % (sec * 1e9)
    if sec < 1e-3:
        return "%.0fus" % (sec * 1e6)
    for unit, div in (("y", 3.15e7), ("d", 86400.0), ("h", 3600.0),
                      ("min", 60.0)):
        if sec >= div:
            v = sec / div
            return ("%.1e%s" % (v, unit)) if v >= 1e4 \
                else ("%.1f%s" % (v, unit))
    return ("%.1fs" % sec) if sec >= 1 else ("%.0fms" % (sec * 1e3))


# -------------------------------------------------------------------- ledger
def ledger_path():
    return os.path.join(ANALYSIS, "hybrid_decisions.jsonl")


def log_decision(rec):
    os.makedirs(ANALYSIS, exist_ok=True)
    with open(ledger_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


# ----------------------------------------------------------------------- CLI
def cmd_table(a):
    st = load_state()
    profs = [a.profile] if a.profile else ["python", "pc", "simd", "gpu",
                                           "farm"]
    print("alpha=%.2f T0=%.1fs source=%s lattice frontier ell*m >= %d"
          % (st["alpha"], st["T0"], st["source"], LEAK_FRONTIER))
    print()
    print("| rounds | b | " + " | ".join(profs) + " |")
    print("|---:|---:|" + "---:|" * len(profs))
    for rounds in a.rounds:
        b = visible_bits("libsecp", rounds)
        cells = []
        for p in profs:
            d = decide(rounds, profile=p, st=st)
            cells.append("%s %s" % (d["engine"], _fmt(d["eta"])))
        print("| %d | %d | %s |" % (rounds, b, " | ".join(cells)))
    print()
    print("`frontier` repeats this against alpha, which is what is unmeasured.")
    return 0


def cmd_frontier(a):
    st = load_state()
    prof = a.scan_profile or a.profile or "gpu"
    alphas = [float(x) for x in a.alphas.split(",")]
    print("frontier: scan on %s (c_h=%g s, P=%d), SAT T0=%.1fs, alpha grid %s"
          % (prof, profiles()[prof]["c_h"], profiles()[prof]["P"],
             st["T0"], alphas))
    print()
    print("| rounds | b | scan | " + " | ".join("sat a=%.2f" % x for x in alphas)
          + " |")
    print("|---:|---:|---:|" + "---:|" * len(alphas))
    for rounds in a.rounds:
        b = visible_bits("libsecp", rounds)
        sc = cost_scan(b, prof, st)
        cells = ["%.3g" % sc if sc < 1e6 else _fmt(sc)]
        for al in alphas:
            sa = cost_sat(b, prof, st, al)
            cells.append(_fmt(sa) if sa >= 1e-3 else "%.3g" % sa)
        print("| %d | %d | %s |" % (rounds, b, " | ".join(cells)))
    print()
    print("Crossovers, read off the row (scan is alpha-independent):")
    for rounds in a.rounds:
        b = visible_bits("libsecp", rounds)
        sc = cost_scan(b, prof, st)
        win = [al for al in alphas if cost_sat(b, prof, st, al) <= sc]
        print("  r=%-2d b=%-3d  SAT wins for alpha <= %s"
              % (rounds, b, ("%.2f" % max(win)) if win else "none tested"))
    print()
    print("T0 is a LOWER bound (fully pinned floor), so SAT cells are")
    print("optimistic; scan cells are exact hardware scaling.")
    return 0


def cmd_explain(a):
    d = decide(a.rounds, m=a.m, ell=a.ell, core=a.core,
               counter_bits=a.counter_bits, profile=a.profile,
               budget=a.budget)
    print("rounds=%d core=%s m=%d ell=%d profile=%s -> b=%d"
          % (a.rounds, a.core, a.m, a.ell, a.profile, d["b"]))
    for k, v in sorted(d["alternatives"].items(),
                       key=lambda kv: (kv[1] is None, kv[1])):
        print("  %-8s %s" % (k, _fmt(v) if v is not None else "not applicable"))
    print("  choose   %s  eta %s" % (d["engine"], _fmt(d["eta"])))
    print("  why      %s" % d["why"])
    print("  alpha    %.2f (%s)" % (d["alpha"], d["alpha_source"]))
    if a.budget is not None and not d["within_budget"]:
        print("  budget   %.0fs -> sniff: report the plan, do not start"
              % a.budget)
    log_decision(dict(kind="explain", rounds=a.rounds, core=a.core, m=a.m,
                      ell=a.ell, profile=a.profile, b=d["b"],
                      engine=d["engine"], eta=d["eta"], why=d["why"],
                      alpha=d["alpha"], alpha_source=d["alpha_source"],
                      ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    return 0 if d["within_budget"] else 1


def cmd_run(a):
    meta, rows = load_corpus(a.corpus) if a.corpus else ({}, [])
    if not rows:
        raise SystemExit("run needs --corpus (corpus.save dir or JSONL)")
    rounds = a.rounds if a.rounds is not None else meta.get("rounds")
    core = a.core or meta.get("core") or "libsecp"
    if rounds is None:
        raise SystemExit("corpus has no meta.json: pass --rounds")
    rounds = int(rounds)
    mask_bits = a.mask_bits if a.mask_bits is not None else \
        meta.get("mask_bits", 0)
    d = decide(rounds, m=len(rows), ell=a.ell, core=core,
               counter_bits=a.counter_bits, profile=a.profile,
               budget=a.budget)
    print("corpus %s rounds=%d core=%s rows=%d -> b=%d engine=%s eta=%s"
          % (a.corpus, rounds, core, len(rows), d["b"], d["engine"],
             _fmt(d["eta"])))
    print("  " + d["why"])
    log_decision(dict(kind="run", corpus=a.corpus, rounds=rounds, core=core,
                      rows=len(rows), b=d["b"], engine=d["engine"],
                      eta=d["eta"], why=d["why"],
                      ts=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    if a.budget is not None and not d["within_budget"]:
        print("  OVER budget %.0fs: plan only" % a.budget)
        return 1
    if d["engine"] == "lattice":
        print("  lattice path: `python -m rfc6979lab.bench hnp --dir ... "
              "--m %d --ell %d` (needs the truth nonce prefixes)"
              % (len(rows), a.ell))
        return 0

    planted = _I(meta["d"]) if "d" in meta else None
    nonce = make_nonce(core, rounds, a.counter)
    z0, r0, s0 = rows[0]
    z32 = (z0 % (1 << 256)).to_bytes(32, "big")
    mask = detect_mask(nonce, z32, (planted or 0x5EED) % (1 << 256))
    if not verify_mask(nonce, mask, z32):
        print("  MASK CHECK FAILED: corpus does not match core/rounds/counter")
        return 3
    seeded = project(planted, mask) if planted is not None else None
    if seeded is not None:
        print("  planted key present: lane probe class %#x "
              "(the plan's ETA is for the unseeded scan)" % seeded)

    if d["engine"] == "scan":
        t0 = time.time()
        dd, v, tried, sec = derive_key(
            z0, r0, s0, nonce=nonce, mask=mask, mask_bits=mask_bits,
            mask_mode=a.mask_mode, seeded=seeded,
            max_tried=None if (a.full or seeded is not None) else a.max_tried)
        print("  scan probe: %s class=%s tried=%d (%.1fs wall)"
              % (("d=" + format(dd, "064x")) if dd else "miss",
                 hex(v) if v is not None else "-", tried,
                 time.time() - t0))
    else:
        from . import fixedpoint as F
        inst = F.build_lane(rounds, 1, free_positions=[], corpus_seed=0)
        sat, sec, st, why = F.time_lane(inst, a.conf_cap)
        print("  sat lane probe (%d conflicts cap): %s  %.1fs  conf=%s"
              % (a.conf_cap, "SAT" if sat else
                 ("CAP" if sat is None else "UNSAT"), sec,
                 st.get("conflicts")))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("table")
    t.add_argument("--rounds", default="0,8,9,10,11,12,13,14,16")
    t.add_argument("--profile", default=None, choices=list(profiles()))
    t.set_defaults(fn=cmd_table)

    f = sub.add_parser("frontier")
    f.add_argument("--rounds", default="8,9,10,11,12,13")
    f.add_argument("--alphas", default="0.12,0.20,0.30,0.50,0.90")
    f.add_argument("--profile", default="gpu", choices=list(profiles()))
    f.add_argument("--scan-profile", default=None, choices=list(profiles()))
    f.set_defaults(fn=cmd_frontier)

    e = sub.add_parser("explain")
    e.add_argument("--rounds", type=int, required=True)
    e.add_argument("--m", type=int, default=1)
    e.add_argument("--ell", type=int, default=0)
    e.add_argument("--core", default="libsecp",
                   choices=["libsecp", "rfc6979", "sha256", "hmac1"])
    e.add_argument("--counter-bits", type=int, default=0)
    e.add_argument("--profile", default="gpu", choices=list(profiles()))
    e.add_argument("--budget", type=float, default=None)
    e.set_defaults(fn=cmd_explain)

    r = sub.add_parser("run")
    r.add_argument("--corpus", required=True)
    r.add_argument("--rounds", type=int, default=None)
    r.add_argument("--core", default=None,
                   choices=["libsecp", "rfc6979", "sha256", "hmac1"])
    r.add_argument("--ell", type=int, default=0)
    r.add_argument("--counter", type=int, default=0)
    r.add_argument("--counter-bits", type=int, default=0)
    r.add_argument("--mask-bits", type=int, default=None)
    r.add_argument("--mask-mode", default="truncate",
                   choices=["truncate", "filter", "honest"])
    r.add_argument("--profile", default="gpu", choices=list(profiles()))
    r.add_argument("--budget", type=float, default=None)
    r.add_argument("--max-tried", type=int, default=4096)
    r.add_argument("--conf-cap", type=int, default=5000)
    r.add_argument("--full", action="store_true")
    r.set_defaults(fn=cmd_run)

    a = ap.parse_args(argv)
    if a.cmd in ("table", "frontier"):
        a.rounds = [int(x) for x in a.rounds.split(",")]
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
