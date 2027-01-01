"""Exhaustive regression and encoding checks for dual-endpoint probing."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import itertools
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "recursive_carry_stream_20261231"),
    str(ROOT / "full_round_recovery_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streaming as S
from carry_stream_sword import index_gate_records
from dual_endpoint_builder import build_dual_endpoint
from full_round_worker import build_full_round
from targeted_carry_sword import TargetedCarrySword
from test_carry_stream_sword import (
    reverse_schedule, test_random_cnfs, test_resource_aborts_are_not_unsat,
)


def solve_full_adder(av, bv, cv, wrong_output=False):
    c = S.CountingCNF()
    a, b, cin = c.var(), c.var(), c.var()
    sum_lit, carry = c.FA(a, b, cin)
    for lit, value in ((a, av), (b, bv), (cin, cv)):
        c.add_clause([lit if value else -lit])
    expected_sum = av ^ bv ^ cv
    expected_carry = int(av + bv + cv >= 2)
    if wrong_output:
        expected_carry ^= 1
    c.add_clause([sum_lit if expected_sum else -sum_lit])
    c.add_clause([carry if expected_carry else -carry])
    clauses = c.saved_clauses
    kinds, inputs, roles, adders, _stats = index_gate_records(c.n, c.all_gates)
    solver = TargetedCarrySword(
        c.n, reverse_schedule(c.n, clauses), len(clauses),
        gate_kinds=kinds, gate_inputs=inputs, adder_role=roles,
        all_gates=adders, full_clauses=None, target_probe_product=0,
        active_clause_cap=100000, generated_clause_cap=100000,
    )
    solver.ready_batch = 1
    solver.decision_guess = False
    for clause in reversed(clauses):
        solver.add_clause(clause)
    model = solver.finish()
    if not wrong_output:
        assert not solver.unsat and model is not None
        assert model[abs(sum_lit)] == bool(expected_sum)
        assert model[carry] == bool(expected_carry)
    else:
        assert solver.unsat and model is None
    return solver


def test_targeted_full_adders():
    attempts = 0
    for av, bv, cv in itertools.product((0, 1), repeat=3):
        solver = solve_full_adder(av, bv, cv)
        attempts += solver.targeted_probe_attempts
        assert solver.guess_decisions == 0
        assert solver.probe_calls == 2 * solver.targeted_probe_attempts
        # Each wrong carry must be rejected, including through probe lookahead.
        solve_full_adder(av, bv, cv, wrong_output=True)
    assert attempts > 0
    return {"correct_rows": 8, "wrong_carry_rows_rejected": 8, "targeted_attempts": attempts}


def test_dual_encoding_one_round():
    baseline = build_full_round(factory_base=S.CountingCNF, rounds=1)
    dual = build_dual_endpoint(rounds=1)
    # Fresh endpoint variables can inhibit downstream constant/literal folding.
    # Check the exact endpoint relations rather than assuming equal tail size.
    assert len(dual["d_lits"]) == len(dual["nonce_msb"]) == 256
    assert len(set(dual["d_lits"] + dual["nonce_msb"])) == 512
    assert not set(dual["d_lits"]) & set(dual["nonce_msb"])
    assert dual["shared_d_identity_checked"]
    assert tuple(reversed(dual["d_lsb"])) == tuple(dual["d_lits"])
    assert not dual["planted_d_pinned_in_cnf"]
    assert not dual["planted_nonce_pinned_in_cnf"]
    start = dual["alias_clause_start"]
    end = dual["alias_clause_end"]
    alias_clauses = dual["clauses"][start:end]
    def normalize(literals):
        seen = set()
        output = []
        for literal in literals:
            if literal == 1:
                return None  # tautology: CountingCNF emits no clause
            if literal == 0:
                continue
            if -literal in seen:
                return None
            if literal not in seen:
                seen.add(literal)
                output.append(literal)
        return tuple(output)

    expected = []
    for computed_byte, nonce_byte in zip(
        dual["computed_nonce_bytes"], dual["nonce_bytes"],
    ):
        for computed, nonce in zip(computed_byte, nonce_byte):
            for clause in ((S.CNF.notl(nonce), computed), (nonce, S.CNF.notl(computed))):
                normalized = normalize(clause)
                if normalized is not None:
                    expected.append(normalized)
    actual_tuples = [tuple(clause) for clause in alias_clauses]
    assert actual_tuples == expected, (
        "lengths", len(actual_tuples), len(expected),
        "constants", sum(lit in (0, 1) for byte in dual["computed_nonce_bytes"] for lit in byte),
        "first_mismatch", next(
        ((i, actual_tuples[i], expected[i]) for i in range(min(len(actual_tuples), len(expected)))
         if actual_tuples[i] != expected[i]),
        "length-only mismatch",
        ),
    )
    return {
        "rounds": 1,
        "baseline_variables": baseline["nvars"],
        "dual_variables": dual["nvars"],
        "total_variable_delta_from_endpoint_reencoding": dual["nvars"] - baseline["nvars"],
        "total_clause_delta_from_endpoint_reencoding": len(dual["clauses"]) - len(baseline["clauses"]),
        "explicit_nonce_variables": 256,
        "alias_clause_pairs_checked": 256,
        "alias_clauses_checked": len(alias_clauses),
        "shared_d_identity_checked": True,
        "endpoint_variables_disjoint": True,
        "planted_values_pinned": False,
    }


def main():
    random_runs = test_random_cnfs()
    abort_cases = test_resource_aborts_are_not_unsat()
    adders = test_targeted_full_adders()
    encoding = test_dual_encoding_one_round()
    output = {
        "status": "PASS",
        "inherited_random_cnf_direction_runs": random_runs,
        "inherited_resource_abort_cases": abort_cases,
        "targeted_full_adders": adders,
        "dual_encoding": encoding,
        "guessing_enabled": False,
    }
    (HERE / "test_results.json").write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
