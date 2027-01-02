"""Recover planted secp256k1 d by reverse recursive Sword residuals.

Only public r,s,z are used to build the verifier relation.  Planted truth is
used solely for scoring.  Q is an independent public-key acceptance gate.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
from array import array
from pathlib import Path
import time
import types

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SWORD = ROOT / "sword_of_origin"
LAB = ROOT / "lab"
for path in (str(SWORD), str(LAB)):
    sys.path.insert(0, str(path))

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.crypto import G, N, ec_mul

ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 0
TIME_LIMIT = float(sys.argv[2]) if len(sys.argv) > 2 else 280.0
MAX_BACKTRACKS = int(sys.argv[3]) if len(sys.argv) > 3 else 100000


class ReverseRecovery:
    def __init__(self) -> None:
        self.t0 = time.perf_counter()
        self.meta, self.public, self.truth = corpus.make(
            seed=0, m=1, mask_bits=0, grind=False, low_s=True,
            core="rfc6979", rounds=ROUNDS,
        )
        base_cnf = sha_mod.CNF

        class CountingFactory(S.CountingCNF):
            pass

        sha_mod.CNF = CountingFactory
        circuit_mod.CNF = CountingFactory
        sha_mod._ch = lambda c, e, f, g: [c.MUX(e[i], f[i], g[i]) for i in range(32)]
        sha_mod._maj = lambda c, a, b, h: [c.MAJ(a[i], b[i], h[i]) for i in range(32)]

        c = CountingFactory()
        z = circuit_mod.as_int(self.public[0]["z"])
        rr = circuit_mod.as_int(self.public[0]["r"])
        ss = circuit_mod.as_int(self.public[0]["s"])
        self.z, self.rr, self.ss = z, rr, ss
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        self.d_lits = [c.var() for _ in range(256)]
        out, _prev = sha_mod.nonce_cnf(
            c, self.d_lits, z_bits, rounds=ROUNDS, core="rfc6979",
            index=0, return_prev=True, extra_bytes=None,
        )
        k_eff, _sign, _k_m = circuit_mod.effective_nonce(
            c, out, mask_bits=0, mask_mode="truncate",
        )
        r_inv = pow(rr, -1, N)
        const_c = ss * r_inv % N
        const_e = -z * r_inv % N
        width = 515
        left = circuit_mod.mul_const(c, k_eff, const_c, width)
        left = circuit_mod.add_w(c, left, circuit_mod.const_word_lsb(const_e, width))
        quotient = [c.var() for _ in range(257)]
        self.quotient_lits = list(quotient)
        self.k_eff_lits = list(k_eff)
        qn = circuit_mod.mul_const(c, quotient, N, width)
        d_lsb = list(reversed(self.d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])

        self.nvars = c.n
        self.clauses = list(c.saved_clauses)
        self.rev = list(reversed(self.clauses))
        self.total = len(self.rev)
        self.gates = list(c.all_gates) + list(c.fa_gates)
        # In reverse clause order, a variable is finished at its first
        # forward occurrence.  Build that schedule explicitly.
        first = array("i", [-1]) * (self.nvars + 1)
        for index, clause in enumerate(self.clauses):
            for lit in clause:
                var = abs(lit)
                if var <= self.nvars and first[var] == -1:
                    first[var] = index
        last_reverse = array("i", [-1]) * (self.nvars + 1)
        for var in range(2, self.nvars + 1):
            if first[var] >= 0:
                last_reverse[var] = self.total - 1 - first[var]
        self.solver = S.StreamingSword(
            self.nvars, last_reverse, self.total,
            prefix_vars=set(map(abs, self.d_lits)),
            full_clauses=self.rev, all_gates=self.gates,
        )

        # Affine pseudo-Boolean invariant: c*k + e = q*n + d.
        coefficients: dict[int, int] = {}
        rhs = [-const_e]

        def add_term(weight: int, lit: int) -> None:
            if lit == 0:
                return
            if lit == 1:
                rhs[0] -= weight
                return
            var = abs(lit)
            if lit > 0:
                coefficients[var] = coefficients.get(var, 0) + weight
            else:
                rhs[0] -= weight
                coefficients[var] = coefficients.get(var, 0) - weight

        for j, lit in enumerate(k_eff):
            add_term(const_c << j, lit)
        for j, lit in enumerate(quotient):
            add_term(-(N << j), lit)
        for j, lit in enumerate(d_lsb):
            add_term(-(1 << j), lit)
        self.solver.pb_terms = [(coef, var) for var, coef in coefficients.items() if coef]
        self.solver.pb_rhs = rhs[0]
        self.solver._decide_variable = types.MethodType(_dfs_decide, self.solver)
        self.solver._dfs_stack = []
        self.solver._retry_choice = None
        self.backtracks = 0
        self.first_choices = 0
        self.retry_choices = 0
        self.max_branch_depth = 0
        self.last_finish_error = None
        print(
            f"rounds={ROUNDS} vars={self.nvars} clauses={self.total} "
            f"gates={len(self.gates)} build={time.perf_counter()-self.t0:.2f}s",
            flush=True,
        )

    def deadline_exceeded(self) -> bool:
        return time.perf_counter() - self.t0 >= TIME_LIMIT

    def run(self) -> dict[str, object]:
        solver = self.solver
        status = "EXHAUSTED_NO_MODEL"
        model = None
        last_report = time.perf_counter()
        while True:
            while solver.clause_index < self.total and not solver.unsat:
                solver.add_clause(self.rev[solver.clause_index])
                if solver.clause_index % 256 == 0 and self.deadline_exceeded():
                    status = "TIMEOUT"
                    break
                now = time.perf_counter()
                if now - last_report >= 20:
                    last_report = now
                    print(
                        f"t={now-self.t0:.1f}s idx={solver.clause_index}/{self.total} "
                        f"active={len(solver.clauses)} bnd={len(solver.boundary)} "
                        f"depth={len(solver._dfs_stack)} backtracks={self.backtracks}",
                        flush=True,
                    )
            if status == "TIMEOUT":
                break
            if not solver.unsat and solver.clause_index == self.total:
                try:
                    model = solver.finish()
                except Exception as exc:
                    self.last_finish_error = repr(exc)
                    model = None
                if model is not None:
                    status = "MODEL"
                    break
            if not solver._dfs_stack:
                if self.deadline_exceeded():
                    status = "TIMEOUT"
                break
            if self.backtracks >= MAX_BACKTRACKS:
                status = "BACKTRACK_LIMIT"
                break
            branch = solver._dfs_stack.pop()
            _restore(solver, branch["state"])
            solver._retry_choice = (branch["var"], not branch["chosen"])
            self.backtracks += 1
            self.retry_choices += 1
            if self.backtracks <= 20 or self.backtracks % 100 == 0:
                print(
                    f"backtrack={self.backtracks} retry_var={branch['var']} "
                    f"value={not branch['chosen']} depth={len(solver._dfs_stack)} "
                    f"idx={solver.clause_index}", flush=True,
                )
        return self._finish_result(status, model)

    def _finish_result(self, status: str, model) -> dict[str, object]:
        result: dict[str, object] = {
            "status": status,
            "rounds": ROUNDS,
            "nvars": self.nvars,
            "clauses": self.total,
            "elapsed_seconds": time.perf_counter() - self.t0,
            "backtracks": self.backtracks,
            "first_choices": self.first_choices,
            "retry_choices": self.retry_choices,
            "remaining_branch_depth": len(self.solver._dfs_stack),
            "max_branch_depth": self.max_branch_depth,
            "last_finish_error": self.last_finish_error,
            "clause_index": self.solver.clause_index,
            "public_pins": {"r": hex(self.rr), "s": hex(self.ss), "z": hex(self.z)},
            "public_Q": {"x": self.meta["Qx"], "y": self.meta["Qy"]},
        }
        if model is None:
            return result
        recovered = 0
        for lit in self.d_lits:
            recovered = (recovered << 1) | int(bool(model.get(abs(lit), False)))
        bad_clauses = sum(
            not any(model.get(abs(lit), False) == (lit > 0) for lit in clause)
            for clause in self.clauses
        )
        q_computed = ec_mul(recovered, G)
        q_expected = (circuit_mod.as_int(self.meta["Qx"]), circuit_mod.as_int(self.meta["Qy"]))
        k = (self.z + self.rr * recovered) * pow(self.ss, -1, N) % N
        point = ec_mul(k, G)
        signature_ok = point is not None and point[0] % N == self.rr
        expected_d = circuit_mod.as_int(self.meta["d"])
        result.update({
            "recovered_d": hex(recovered),
            "full_cnf_bad_clauses": bad_clauses,
            "Q_match": q_computed == q_expected,
            "signature_r_match": signature_ok,
            "planted_d_match": recovered == expected_d,
        })
        if bad_clauses == 0 and q_computed == q_expected and signature_ok:
            result["status"] = "RECOVERED_AND_VERIFIED"
        else:
            result["status"] = "MODEL_REJECTED_BY_PUBLIC_GATE"
        return result


_SCALAR_STATE = (
    "clause_index", "local_checks", "unsat", "next_id", "max_boundary",
    "max_active_clauses", "cleanup_threshold", "cleanup_events", "tracking_step",
    "step_added", "max_step_new", "relaxed_steps", "residual_steps", "decisions",
    "guess_decisions", "forced_decisions", "common_decisions",
)


def _snapshot(solver: S.StreamingSword) -> dict[str, object]:
    prefix = copy.deepcopy((solver.prefix_ladder, solver.prefix_map))
    return {
        "scalars": {name: getattr(solver, name) for name in _SCALAR_STATE},
        "clauses": dict(solver.clauses),
        "clause_set": set(solver.clause_set),
        "occ_pos": {var: set(ids) for var, ids in solver.occ_pos.items()},
        "occ_neg": {var: set(ids) for var, ids in solver.occ_neg.items()},
        "history": list(solver.history),
        "boundary": set(solver.boundary),
        "ready_vars": set(solver.ready_vars),
        "blocked_vars": set(solver.blocked_vars),
        "deferred": set(solver.deferred),
        "prefix": prefix,
        "gate_def": dict(solver.gate_def),
        "gate_users": {var: set(users) for var, users in solver.gate_users.items()},
        "gate_pending": dict(solver.gate_pending),
        "assignments": dict(solver.assignments),
        "introduced_flag": bytearray(solver.introduced_flag),
        "guess_log": list(solver.guess_log),
        "decided_guesses": list(solver.decided_guesses),
        "nogoods": list(solver.nogoods),
    }


def _restore(solver: S.StreamingSword, state: dict[str, object]) -> None:
    for name, value in state["scalars"].items():
        setattr(solver, name, value)
    solver.clauses = dict(state["clauses"])
    solver.clause_set = set(state["clause_set"])
    solver.occ_pos = {var: set(ids) for var, ids in state["occ_pos"].items()}
    solver.occ_neg = {var: set(ids) for var, ids in state["occ_neg"].items()}
    solver.history = list(state["history"])
    solver.boundary = set(state["boundary"])
    solver.ready_vars = set(state["ready_vars"])
    solver.blocked_vars = set(state["blocked_vars"])
    solver.deferred = set(state["deferred"])
    solver.prefix_ladder, solver.prefix_map = copy.deepcopy(state["prefix"])
    solver.gate_def = dict(state["gate_def"])
    solver.gate_users = {var: set(users) for var, users in state["gate_users"].items()}
    solver.gate_pending = dict(state["gate_pending"])
    solver.assignments = dict(state["assignments"])
    solver.introduced_flag = bytearray(state["introduced_flag"])
    solver.guess_log = list(state["guess_log"])
    solver.decided_guesses = list(state["decided_guesses"])
    solver.nogoods = list(state["nogoods"])
    solver._retry_choice = None


def _dfs_decide(self: S.StreamingSword, var: int) -> bool:
    """Original probe policy plus exact chronological branch restoration."""
    recovery = RECOVERY
    c0, f0 = self._probe_value(var, False)
    c1, f1 = self._probe_value(var, True)
    if c0 and c1:
        self.unsat = True
        return True
    if not c0 and not c1:
        applied = False
        for u, value in f0.items():
            if u == var or u in self.assignments:
                continue
            if u in f1 and f1[u] == value and u in self.boundary:
                self._assign_variable(u, value)
                applied = True
                if self.unsat:
                    return True
        if applied:
            self.common_decisions += 1
            self.ready_vars.add(var)
            return True
    if c0:
        self.forced_decisions += 1
        chosen, forced = True, f1
    elif c1:
        self.forced_decisions += 1
        chosen, forced = False, f0
    else:
        retry = self._retry_choice
        if retry is not None and retry[0] == var:
            chosen = bool(retry[1])
            self._retry_choice = None
        else:
            chosen = len(f1) > len(f0)
            state = _snapshot(self)
            self._dfs_stack.append({"state": state, "var": var, "chosen": chosen})
            recovery.first_choices += 1
            recovery.max_branch_depth = max(
                recovery.max_branch_depth, len(self._dfs_stack),
            )
        forced = f1 if chosen else f0
        self.guess_decisions += 1
        self.guess_log.append((var, chosen, len(f0), len(f1)))
        self.decided_guesses.append(var if chosen else -var)
    self.decisions += 1
    self._assign_variable(var, chosen)
    if self.unsat:
        return True
    for u, value in sorted(forced.items()):
        if u == var or u in self.assignments:
            continue
        if u in self.boundary:
            self._assign_variable(u, value)
            if self.unsat:
                return True
    return True


def main() -> None:
    global RECOVERY
    RECOVERY = ReverseRecovery()
    result = RECOVERY.run()
    destination = HERE / f"recovery_r{ROUNDS}.json"
    destination.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
