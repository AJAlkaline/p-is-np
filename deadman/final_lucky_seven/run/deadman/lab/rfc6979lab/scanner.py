"""scanner.py -- purpose-built fixed-point CNF for a read-truncated signer.

This replaces the generic `build_signed` tail for the class-search problem.
The unknown is only the visible class v (b = 8*len(mask) bits).  For each
signature (z_i, r_i, s_i):

    k_i  = DRBG(embed(v), z_i, counter_i)          (nonce circuit)
    k'_i = (+- k_i) by one low-S sign selector
    d_i  = (s_i * k'_i - z_i) * r_i^{-1}  (mod N)   (constant arithmetic)

and the constraint is

    projection(d_i, mask) == v       and        d_i < N
    d_0 == d_1 == ...                 for m >= 2

There is no independent 256-bit `d` vector and no 524-bit
`s*k - z - r*d - q*N` equation.  The reduction `d_i in [0, N)` is done by a
256-bit quotient Q_i and one subtractor:

    P_i = a_i * k'_i + b_i      (a_i = s_i r_i^{-1}, b_i = -z_i r_i^{-1} mod N)
    P_i = Q_i * N + d_i        with 0 <= d_i < N

so each row pays two constant multiplications (a_i*k'_i and N*Q_i), not three.
The quotient is internal; the solver only sees the shared class bits.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from .sha256_cnf import CNF, nonce_cnf
from .crypto import N, G, ec_mul
from .circuit import (
    as_int, effective_nonce, counter_extra_bytes,
    const_word_lsb, mul_const, add_w,
)
from .derive import load_corpus, detect_mask, verify_mask, project, make_nonce
from . import derive as RD


def _fix(c, lit, value):
    value = 1 if value else 0
    if lit == value:
        return
    if value:
        c.add_clause([lit])
    else:
        c.add_clause([c.notl(lit)])


def _eq(c, a, b):
    """Assert literal a == b (constants fold through add_clause)."""
    if a == b:
        return
    c.add_clause([c.notl(a), b])
    c.add_clause([a, c.notl(b)])


def _sub_w(c, a, b, width):
    """a - b over `width` bits, LSB-first.  Returns (diff, carry_out).

    Computed as a + (1 - b) + 1; carry_out == 1 iff a >= b (no borrow).
    """
    out = []
    carry = 1
    for i in range(width):
        s, carry = c.FA(a[i], c.notl(b[i]), carry)
        out.append(s)
    return out, carry


def _lt_const(c, x_lsb, const, width):
    """Return a literal (or constant) that is true iff x < const, 0<=x,const<2^width.

    x < N  <=>  x + (2^width - N) < 2^width, i.e. no carry out of the add.
    """
    a = (1 << width) - const
    carry = 0
    for i in range(width):
        carry = c.MAJ(x_lsb[i], (a >> i) & 1, carry)
    return c.notl(carry)


def build_scanner(rows, *, core, rounds, mask, mask_bits=0, mask_mode="truncate",
                  m=None, counter_bits=5, counters=None, signs=None,
                  projection=True):
    """Build the fixed-point CNF.

    rows   : list of (z, r, s) integers, or dicts with z/r/s
    mask   : visible-byte indices (0 = MSB of the 32-byte key)
    m      : number of rows to conjoin (default: len(rows))
    counters: optional per-row fixed int counters (libsecp); None = free
    signs  : optional per-row fixed sign selectors (0 -> +k, 1 -> -k)
    """
    if not mask:
        raise ValueError("empty visible-byte mask (b=0 is not a scanner)")
    mask = sorted(int(x) for x in mask)
    if any(not 0 <= x < 32 for x in mask):
        raise ValueError("mask bytes must be 0..31")
    if mask_mode == "honest":
        mask_bits = 0
    if mask_bits and mask_mode == "filter":
        raise ValueError("scanner supports truncate/honest masking; "
                         "filter needs a retry index")
    if mask_bits and mask_mode != "truncate":
        raise ValueError("unsupported mask_mode=%r" % (mask_mode,))
    rows = list(rows)
    if m is None:
        m = len(rows)
    if m < 1 or m > len(rows):
        raise ValueError("bad m=%r for %d rows" % (m, len(rows)))
    sel = []
    for row in rows[:m]:
        if isinstance(row, dict):
            sel.append((as_int(row["z"]), as_int(row["r"]), as_int(row["s"])))
        else:
            sel.append((as_int(row[0]), as_int(row[1]), as_int(row[2])))

    c = CNF()
    # integer bit position -> shared class literal
    class_at_pos = {}
    for byte in mask:
        for k in range(8):                 # k=0 is byte MSB
            p = 8 * (31 - byte) + (7 - k)   # p=0 is key LSB
            class_at_pos[p] = c.var()
    # d_lits is MSB-first, matching circuit.build_signed / nonce_cnf.
    d_lits = [class_at_pos.get(255 - j, 0) for j in range(256)]

    row_info = []
    for i, (z, r, s) in enumerate(sel):
        rn = r % N
        sn = s % N
        zn = z % N
        if rn == 0:
            raise ValueError("row %d has r=0 mod N" % i)
        rinv = pow(rn, -1, N)
        a_coef = sn * rinv % N
        b_coef = (-zn * rinv) % N

        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        c_lits = []
        extra = None
        if core == "libsecp":
            if counters is not None and i < len(counters) and counters[i] is not None:
                cv = int(counters[i])
                c_lits = [(cv >> j) & 1 for j in range(counter_bits)]
            else:
                c_lits = [c.var() for _ in range(counter_bits)]
            extra = counter_extra_bytes(c_lits)

        out, prev = nonce_cnf(c, d_lits, z_bits, rounds=rounds, core=core,
                              index=0, return_prev=True, extra_bytes=extra)
        k_eff, sign_lit, k_m = effective_nonce(c, out, mask_bits=mask_bits,
                                               mask_mode=mask_mode, signed=True)
        if signs is not None and i < len(signs) and signs[i] is not None:
            _fix(c, sign_lit, int(signs[i]))

        # P_i = a_i * k_eff + b_i   (exact integer, both < N, width 512)
        prod = mul_const(c, k_eff, a_coef, 512)
        P = add_w(c, prod, const_word_lsb(b_coef, 512))

        # P_i = Q_i * N + d_i,  d_i in [0, N)
        q_lits = [c.var() for _ in range(256)]
        QN = mul_const(c, q_lits, N, 512)
        D, carry = _sub_w(c, P, QN, 512)
        c.add_clause([carry])                     # P >= Q*N
        for bit in D[256:]:
            c.add_clause([c.notl(bit)])          # difference < 2^256
        d_lsb = D[:256]
        c.add_clause([_lt_const(c, d_lsb, N, 256)])

        # projection(d_i, mask) == v
        if projection:
            for pos, vlit in class_at_pos.items():
                _eq(c, d_lsb[pos], vlit)

        row_info.append({
            "z": z, "r": r, "s": s,
            "sign_lit": sign_lit,
            "counter_lits": c_lits,
            "d_lsb": d_lsb,
            "q_lsb": q_lits,
            "k_lsb": k_eff,
        })

    if m >= 2:
        base = row_info[0]["d_lsb"]
        for i in range(1, m):
            for j in range(256):
                _eq(c, base[j], row_info[i]["d_lsb"][j])

    return {
        "cnf": c, "mask": mask, "bits": 8 * len(mask),
        "class_at_pos": class_at_pos,
        "class_lits": [class_at_pos[pos] for pos in sorted(class_at_pos)],
        "rows": row_info, "m": m, "core": core, "rounds": rounds,
        "mask_bits": mask_bits, "mask_mode": mask_mode,
        "counter_bits": counter_bits,
        "d_lits": row_info[0]["d_lsb"],
        "sign_lits": [ri["sign_lit"] for ri in row_info],
        "counter_lits": [ri["counter_lits"] for ri in row_info],
        "vars": c.n, "clauses": len(c.clauses),
    }


def _model_bits(model, lits):
    pos = set(x for x in model if x > 0)
    out = []
    for l in lits:
        out.append(1 if (l > 0 and l in pos) or (l < 0 and -l not in pos) else 0)
    return out


def extract_candidate(inst, model):
    """Pull the full candidate d, class bits, counters and sign selectors."""
    dbits = _model_bits(model, inst["d_lits"])
    d = sum((b & 1) << j for j, b in enumerate(dbits))
    couters = []
    for cl in inst["counter_lits"]:
        if not cl:
            couters.append(None)
            continue
        bs = _model_bits(model, cl)
        couters.append(sum((b & 1) << j for j, b in enumerate(bs)))
    signs = []
    for sl in inst["sign_lits"]:
        signs.append(int(_model_bits(model, [sl])[0]))
    cls = {}
    for pos, lit in inst["class_at_pos"].items():
        cls[pos] = int(_model_bits(model, [lit])[0])
    v = 0
    # reconstruct class value in mask order (byte0..; MSB-first within byte)
    for byte in inst["mask"]:
        for k in range(8):
            pos = 8 * (31 - byte) + (7 - k)
            v = (v << 1) | cls[pos]
    return {"d": d, "class": v, "class_bits": cls,
            "counters": couters, "signs": signs}


def _verify_row(d, row, nonce, mask_bits, mask_mode):
    z, r, s = row
    z32 = (z % (1 << 256)).to_bytes(32, "big")
    k = nonce(d, z32)
    if mask_bits and mask_mode == "truncate":
        k %= 1 << (256 - mask_bits)
    if k % N == 0:
        return False
    R = ec_mul(k % N, G)
    if R is None or R[0] % N != r % N:
        return False
    return ((s * k - z - r * d) % N == 0) or \
           ((-s * k - z - r * d) % N == 0)


def verify_candidate(inst, cand, rows=None, qx=None, qy=None):
    """Full external check.  The CNF deliberately omits x(kG)=r and Q=dG."""
    d = cand["d"]
    if not (0 < d < N):
        return False, {"why": "d range"}
    if inst["bits"] and project(d, inst["mask"]) != cand["class"]:
        return False, {"why": "class projection mismatch"}
    for pos, lit in inst["class_at_pos"].items():
        if ((d >> pos) & 1) != cand["class_bits"].get(pos, 0):
            return False, {"why": "class literal mismatch"}
    pt = ec_mul(d, G)
    if qx is not None and (pt is None or pt[0] != qx):
        return False, {"why": "dG.x != Qx"}
    if qy is not None and (pt is None or pt[1] != qy):
        return False, {"why": "dG.y != Qy"}
    use_rows = rows if rows is not None else \
        [(r["z"], r["r"], r["s"]) for r in inst["rows"]]
    for i, row in enumerate(use_rows):
        if inst["core"] == "libsecp":
            ctr = cand["counters"][i]
            if ctr is None:
                continue
            nonce = make_nonce(inst["core"], inst["rounds"], ctr)
        else:
            nonce = make_nonce(inst["core"], inst["rounds"], 0)
        if not _verify_row(d, row, nonce, inst["mask_bits"],
                           inst["mask_mode"]):
            return False, {"why": "row %d fail" % i, "counter": None
                           if inst["core"] != "libsecp" else ctr}
    return True, {"Qx": pt[0], "Qy": pt[1]}


def solve_scanner(inst, *, qx=None, qy=None, conflicts=200_000,
                  max_models=8, verbose=False):
    """Run Cadical195 on a built scanner instance.

    Returns (status, result, stats) with status in SAT / UNSAT / CAP.
    """
    try:
        from pysat.solvers import Cadical195
    except Exception as exc:                      # pragma: no cover
        raise SystemExit("solve_scanner needs python-sat: %s" % exc)
    cnf = inst["cnf"]
    solver = Cadical195(bootstrap_with=cnf.clauses)
    t0 = time.time()
    models = 0
    while True:
        if conflicts is not None:
            solver.conf_budget(int(conflicts))
            res = solver.solve_limited()
        else:
            res = solver.solve()
        if res is None:
            st = solver.accum_stats()
            solver.delete()
            return "CAP", None, {
                "seconds": time.time() - t0, "models": models,
                "conflicts": st.get("conflicts"),
                "decisions": st.get("decisions"),
                "propagations": st.get("propagations"),
                "vars": cnf.n, "clauses": len(cnf.clauses),
            }
        if res is False:
            st = solver.accum_stats()
            solver.delete()
            return "UNSAT", None, {
                "seconds": time.time() - t0, "models": models,
                "conflicts": st.get("conflicts"),
                "decisions": st.get("decisions"),
                "vars": cnf.n, "clauses": len(cnf.clauses),
            }
        model = solver.get_model()
        models += 1
        cand = extract_candidate(inst, model)
        ok, info = verify_candidate(inst, cand, qx=qx, qy=qy)
        if ok:
            st = solver.accum_stats()
            solver.delete()
            cand["ok"] = True
            cand["info"] = info
            return "SAT", cand, {
                "seconds": time.time() - t0, "models": models,
                "conflicts": st.get("conflicts"),
                "decisions": st.get("decisions"),
                "propagations": st.get("propagations"),
                "vars": cnf.n, "clauses": len(cnf.clauses),
            }
        if verbose:
            print("  spurious model %d: %s" % (models, info), flush=True)
        # block this semantic assignment
        lits = list(inst["d_lits"]) + list(inst["class_at_pos"].values())
        for sl in inst["sign_lits"]:
            lits.append(sl)
        for cl in inst["counter_lits"]:
            lits.extend(cl)
        vals = _model_bits(model, lits)
        clause = []
        for lit, val in zip(lits, vals):
            if lit in (0, 1):
                continue
            clause.append(cnf.notl(lit) if val else lit)
        if not clause:
            solver.delete()
            return "UNSAT", None, {"seconds": time.time() - t0,
                                   "models": models}
        solver.add_clause(clause)
        if max_models and models >= max_models:
            st = solver.accum_stats()
            solver.delete()
            return "CAP", None, {
                "seconds": time.time() - t0, "models": models,
                "conflicts": st.get("conflicts"),
                "decisions": st.get("decisions"),
                "vars": cnf.n, "clauses": len(cnf.clauses),
            }


def _cli():
    ap = argparse.ArgumentParser(description="class fixed-point scanner")
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--pub", default=None)
    ap.add_argument("--rounds", type=int, default=None)
    ap.add_argument("--core", default=None)
    ap.add_argument("--row", type=int, default=0)
    ap.add_argument("--m", type=int, default=2)
    ap.add_argument("--counter-bits", type=int, default=5)
    ap.add_argument("--mask-bits", type=int, default=None)
    ap.add_argument("--mask-mode", default=None)
    ap.add_argument("--conflicts", type=int, default=200_000)
    ap.add_argument("--max-models", type=int, default=8)
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    meta, rows = load_corpus(a.corpus)
    rounds = a.rounds if a.rounds is not None else meta.get("rounds")
    core = a.core or meta.get("core") or "libsecp"
    mask_bits = a.mask_bits if a.mask_bits is not None else \
        int(meta.get("mask_bits", 0) or 0)
    mask_mode = a.mask_mode or meta.get("mask_mode", "truncate") or "truncate"
    if rounds is None:
        raise SystemExit("pass --rounds or give a corpus with meta.json")
    z0 = rows[a.row][0]
    z32 = (z0 % (1 << 256)).to_bytes(32, "big")
    probe = as_int(meta["d"]) if "d" in meta else 0x5EED5EED5EED5EED
    nonce0 = make_nonce(core, rounds, 0)
    mask = detect_mask(nonce0, z32, probe % (1 << 256))
    if not verify_mask(nonce0, mask, z32):
        raise SystemExit("mask check failed")
    qx = qy = None
    if a.pub:
        from .derive import _I
        pk = a.pub.strip().lower()
        if pk.startswith("0x"):
            pk = pk[2:]
        if len(pk) == 66 and pk[:2] in ("02", "03"):
            qx = int(pk[2:], 16)
        elif len(pk) == 64:
            qx = int(pk, 16)
        elif "Qx" in meta:
            qx = _I(meta["Qx"])
    elif "Qx" in meta:
        qx = as_int(meta["Qx"])
    t0 = time.time()
    inst = build_scanner(rows[a.row:], core=core, rounds=rounds, mask=mask,
                        mask_bits=mask_bits, mask_mode=mask_mode, m=a.m,
                        counter_bits=a.counter_bits)
    print("scanner: m=%d core=%s rounds=%d b=%d vars=%d clauses=%d "
          "build=%.2fs" % (inst["m"], core, rounds, inst["bits"],
                           inst["vars"], inst["clauses"], time.time() - t0))
    status, cand, stats = solve_scanner(
        inst, qx=qx, conflicts=a.conflicts, max_models=a.max_models,
        verbose=a.verbose)
    print("status=%s stats=%s" % (status, json.dumps(stats, sort_keys=True)))
    if cand:
        print("d=%064x" % cand["d"])
        print("class=%0*x" % ((inst["bits"] + 3) // 4, cand["class"]))
        print("counters=%s signs=%s" % (cand["counters"], cand["signs"]))
    return 0 if status == "SAT" else 1


if __name__ == "__main__":
    raise SystemExit(_cli())
