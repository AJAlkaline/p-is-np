"""Bounded full-round CNF build and exact Sword fallback worker."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "reverse_residual_recovery_20261231"),
    str(ROOT / "word_level_recovery_20261231"),
    str(ROOT / "lab"),
):
    sys.path.insert(0, str(path))

import streaming as S
from word_sword import WordLevelReverseSwordOfOrigin
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.crypto import G, N, ec_mul


SOLVER_LIMIT = float(sys.argv[1]) if len(sys.argv) > 1 else 40.0


def build_full_round(factory_base=S.CountingCNF, rounds=64):
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=rounds,
    )
    base_sha_cnf = sha_mod.CNF
    base_circuit_cnf = circuit_mod.CNF
    base_ch = sha_mod._ch
    base_maj = sha_mod._maj

    class CountingFactory(factory_base):
        pass

    sha_mod.CNF = CountingFactory
    circuit_mod.CNF = CountingFactory
    sha_mod._ch = lambda c, e, f, g: [c.MUX(e[i], f[i], g[i]) for i in range(32)]
    sha_mod._maj = lambda c, a, b, h: [c.MAJ(a[i], b[i], h[i]) for i in range(32)]
    try:
        c = CountingFactory()
        z, r, s = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        d_lits = [c.var() for _ in range(256)]
        out, _prev = sha_mod.nonce_cnf(
            c, d_lits, z_bits, rounds=rounds, core="rfc6979",
            index=0, return_prev=True, extra_bytes=None,
        )
        k_eff, _sign, _k_m = circuit_mod.effective_nonce(
            c, out, mask_bits=0, mask_mode="truncate",
        )
        r_inv = pow(r, -1, N)
        const_c = s * r_inv % N
        const_e = -z * r_inv % N
        width = 515
        left = circuit_mod.mul_const(c, k_eff, const_c, width)
        left = circuit_mod.add_w(c, left, circuit_mod.const_word_lsb(const_e, width))
        quotient = [c.var() for _ in range(257)]
        qn = circuit_mod.mul_const(c, quotient, N, width)
        d_lsb = list(reversed(d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return {
            "meta": meta,
            "z": z,
            "r": r,
            "s": s,
            "nvars": c.n,
            "clauses": getattr(c, "saved_clauses", []),
            "total_clauses": getattr(c, "clause_count", getattr(getattr(c, "solver", None), "clause_index", 0)),
            "gates": list(getattr(c, "all_gates", ())) + list(getattr(c, "fa_gates", ())),
            "last_use": getattr(c, "last_use", None),
            "d_lits": d_lits,
            "d_lsb": d_lsb,
            "k_eff_lits": list(k_eff),
            "quotient_lits": list(quotient),
            "const_c": const_c,
            "const_e": const_e,
        }
    finally:
        sha_mod.CNF = base_sha_cnf
        circuit_mod.CNF = base_circuit_cnf
        sha_mod._ch = base_ch
        sha_mod._maj = base_maj


def main():
    total_started = time.perf_counter()
    print("BUILD_START rounds=64", flush=True)
    instance = build_full_round()
    build_seconds = time.perf_counter() - total_started
    print(
        f"BUILD_DONE nvars={instance['nvars']} clauses={len(instance['clauses'])} "
        f"seconds={build_seconds:.3f}",
        flush=True,
    )

    # No constant affine left-hand side exists without guessing the full-round
    # nonce. arithmetic=None therefore exercises the exact reverse fallback.
    solver = WordLevelReverseSwordOfOrigin(
        instance["nvars"], instance["clauses"], arithmetic=None,
        gates=instance["gates"], preprocess="index", global_xor=False,
        residual_anf=False, elimination_rup=True,
        branch_clause_limit=5000, max_branch_depth=64,
        time_limit=SOLVER_LIMIT, local_check_budget=20000,
    )
    print(f"SOLVER_START budget={SOLVER_LIMIT}", flush=True)
    started = time.perf_counter()
    stopped = threading.Event()

    def report_progress():
        while not stopped.wait(10.0):
            print(
                f"PROGRESS t={time.perf_counter()-started:.1f} "
                f"phase={getattr(solver, 'phase', 'unknown')} "
                f"steps={getattr(solver, 'steps', 0)} "
                f"remaining={len(getattr(solver, 'remaining', ()))} "
                f"residual={len(getattr(solver, 'residual', ()))} "
                f"max={getattr(solver, 'max_total', 0)} "
                f"depth={getattr(solver, 'branch_depth', 0)}",
                flush=True,
            )

    monitor = threading.Thread(target=report_progress, daemon=True)
    monitor.start()
    try:
        result = solver.solve()
    finally:
        stopped.set()
        monitor.join(timeout=1.0)
    solve_seconds = time.perf_counter() - started
    output = {
        "status": result.status,
        "method": result.method,
        "rounds": 64,
        "nvars": instance["nvars"],
        "clauses": len(instance["clauses"]),
        "arithmetic_metadata_available": False,
        "word_shortcut_attempted": solver.word_report["attempted"],
        "planted_witness_supplied_to_solver": False,
        "solver_budget_seconds": SOLVER_LIMIT,
        "build_seconds": build_seconds,
        "solve_seconds": solve_seconds,
        "elapsed_seconds": time.perf_counter() - total_started,
        "steps": result.steps,
        "max_new": result.max_new,
        "max_total": result.max_total,
        "max_residual_clauses": result.stats.max_residual_clauses,
        "max_boundary_variables": result.stats.max_boundary_variables,
        "eliminations": result.stats.eliminations,
        "recursive": {k: v for k, v in solver.shared.items() if k != "started"},
    }
    if result.model is not None:
        recovered = 0
        for lit in instance["d_lits"]:
            recovered = (recovered << 1) | int(bool(result.model.get(abs(lit), False)))
        bad = sum(
            not any(result.model.get(abs(lit), False) == (lit > 0) for lit in clause)
            for clause in instance["clauses"]
        )
        q_ok = ec_mul(recovered, G) == (
            circuit_mod.as_int(instance["meta"]["Qx"]),
            circuit_mod.as_int(instance["meta"]["Qy"]),
        )
        k = (instance["z"] + instance["r"] * recovered) * pow(instance["s"], -1, N) % N
        point = ec_mul(k, G)
        sig_ok = point is not None and point[0] % N == instance["r"]
        output.update({
            "recovered_d": hex(recovered),
            "full_cnf_bad_clauses": bad,
            "Q_match": q_ok,
            "signature_r_match": sig_ok,
            "planted_d_match_scored_after_recovery": (
                recovered == circuit_mod.as_int(instance["meta"]["d"])
            ),
        })
        output["status"] = (
            "RECOVERED_AND_VERIFIED" if bad == 0 and q_ok and sig_ok
            else "MODEL_REJECTED_BY_PUBLIC_GATE"
        )
    destination = HERE / "full_round_solver_worker.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("WORKER_RESULT " + json.dumps(output), flush=True)


if __name__ == "__main__":
    main()
