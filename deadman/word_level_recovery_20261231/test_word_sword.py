"""Validation for word-level division, gate completion, and exact fallback."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "reverse_residual_recovery_20261231"),
    str(ROOT / "lab"),
    str(HERE),
):
    sys.path.insert(0, str(path))

from word_sword import AffineDivisionConstraint, WordLevelReverseSwordOfOrigin
from run_word_sword import solve_candidate
from folded_round0_sword import build_instance
from rfc6979lab.crypto import N
from rfc6979lab.sha256_cnf import nonce_bytes_py
import lucky_seven as ls


def constraint_for(left, modulus=N):
    return AffineDivisionConstraint(
        left=left, modulus=modulus,
        quotient_lits_msb=tuple(range(2, 259)),
        remainder_lits_msb=tuple(range(300, 556)), limb_bits=32,
    )


def brute(nvars, clauses):
    for bits in product((False, True), repeat=nvars):
        model = dict(enumerate(bits, 1))
        if ls.verify(clauses, model):
            return True
    return False


def main():
    rng = random.Random(20261231)
    division_cases = 0
    quotients = [0, 1, (1 << 257) - 1]
    remainders = [0, 1, N - 1]
    for quotient in quotients:
        for remainder in remainders:
            left = quotient * N + remainder
            q, r, report = constraint_for(left).derive()
            assert (q, r) == (quotient, remainder)
            assert report["division_identity_verified"]
            division_cases += 1
    for _ in range(200):
        quotient = rng.getrandbits(257)
        remainder = rng.randrange(N)
        left = quotient * N + remainder
        q, r, _report = constraint_for(left).derive()
        assert (q, r) == (quotient, remainder)
        division_cases += 1

    k_raw = int.from_bytes(
        nonce_bytes_py(0, bytes(32), core="rfc6979", rounds=0), "big",
    ) % N
    accepted = solve_candidate(k_raw, time_limit=5)
    assert accepted["status"] == "RECOVERED_AND_VERIFIED", accepted
    assert accepted["method"] == "word_level_long_division+functional_gate_completion"
    assert accepted["full_cnf_bad_clauses"] == 0
    assert accepted["word_report"]["model_accepted"]
    rejected = solve_candidate((-k_raw) % N, time_limit=5)
    assert rejected["status"] == "MODEL_REJECTED_BY_PUBLIC_GATE", rejected
    assert rejected["full_cnf_bad_clauses"] == 0
    assert rejected["arithmetic_identity_match"]
    assert not rejected["Q_match"]

    # A contradictory extra clause must prevent the arithmetic shortcut from
    # returning SAT, even though long division itself succeeds.
    instance = build_instance(k_raw)
    arithmetic = AffineDivisionConstraint(
        left=instance["left_value"], modulus=N,
        quotient_lits_msb=tuple(reversed(instance["quotient_lits"])),
        remainder_lits_msb=tuple(instance["d_lits"]), limb_bits=32,
    )
    _q, remainder, _report = arithmetic.derive()
    first = instance["d_lits"][0]
    first_bit = (remainder >> 255) & 1
    contradictory = -first if first_bit else first
    solver = WordLevelReverseSwordOfOrigin(
        instance["nvars"], tuple(instance["clauses"]) + ((contradictory,),),
        arithmetic=arithmetic, gates=instance["gates"],
        preprocess="index", global_xor=False, residual_anf=False,
        time_limit=5,
    )
    assert solver._attempt_word_model() is None
    assert solver.word_report["full_cnf_bad_clauses"] >= 1
    assert not solver.word_report["model_accepted"]

    # With no arithmetic metadata, the subclass must use the ordinary exact
    # reverse solver and agree with exhaustive enumeration.
    fallback_cases = 50
    for trial in range(fallback_cases):
        nvars = rng.randint(1, 6)
        clauses = []
        for _ in range(rng.randint(1, 14)):
            width = rng.randint(1, min(3, nvars))
            variables = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(v if rng.random() < 0.5 else -v for v in variables))
        expected = brute(nvars, clauses)
        result = WordLevelReverseSwordOfOrigin(
            nvars, tuple(clauses), arithmetic=None, time_limit=10,
        ).solve()
        assert result.status in {"SAT", "UNSAT"}
        assert (result.status == "SAT") == expected
        if result.status == "SAT":
            assert ls.verify(clauses, result.model)

    output = {
        "division_cases": division_cases,
        "word_model_accepted": accepted["status"],
        "wrong_nonce_sign": rejected["status"],
        "contradictory_cnf_shortcut_rejected": True,
        "fallback_random_cases": fallback_cases,
        "all_fallback_verdicts_match_brute_force": True,
        "all_returned_models_verified": True,
    }
    destination = HERE / "word_test_results.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
