"""Validate gate-aware reverse Sword on random planted Boolean circuits."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from itertools import product
import json
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "reverse_residual_recovery_20261231")):
    sys.path.insert(0, str(path))

from streaming import CountingCNF
from reverse_sword import ReverseSwordOfOrigin
import lucky_seven as ls


def evaluate(kind, inputs, values):
    def value(lit):
        if lit == 0:
            return 0
        if lit == 1:
            return 1
        raw = values[abs(lit)]
        return int(raw if lit > 0 else not raw)
    xs = [value(lit) for lit in inputs]
    if kind == "and":
        return xs[0] & xs[1]
    if kind == "or":
        return xs[0] | xs[1]
    if kind == "xor":
        return xs[0] ^ xs[1]
    if kind == "xor3":
        return xs[0] ^ xs[1] ^ xs[2]
    if kind == "mux":
        return xs[1] if xs[0] else xs[2]
    if kind == "maj":
        return int(sum(xs) >= 2)
    raise AssertionError(kind)


def brute(nvars, clauses, gates):
    # Every auxiliary is functionally determined by the five primary inputs.
    for bits in product((False, True), repeat=5):
        model = {1: False, **dict(enumerate(bits, 2))}
        for kind, out, inputs in gates:
            model[out] = bool(evaluate(kind, inputs, model))
        for var in range(1, nvars + 1):
            model.setdefault(var, False)
        if ls.verify(clauses, model):
            return True
    return False


def main():
    rng = random.Random(20261231)
    trials = 100
    total_gates = 0
    for trial in range(trials):
        c = CountingCNF()
        source = [c.var() for _ in range(5)]
        gates = []
        for _ in range(18):
            kind = rng.choice(("and", "or", "xor", "xor3", "mux", "maj"))
            arity = 2 if kind in {"and", "or", "xor"} else 3
            inputs = []
            for _ in range(arity):
                lit = rng.choice(source)
                inputs.append(-lit if rng.random() < 0.35 else lit)
            before = c.n
            if kind == "and":
                out = c.AND(*inputs)
            elif kind == "or":
                out = c.OR(*inputs)
            elif kind == "xor":
                out = c.XOR(*inputs)
            elif kind == "xor3":
                out = c.XOR3(*inputs)
            elif kind == "mux":
                out = c.MUX(*inputs)
            else:
                out = c.MAJ(*inputs)
            if c.n > before:
                gates.append((kind, out, tuple(inputs)))
                source.append(out)
        assert gates, "random circuit unexpectedly folded every gate"
        final = source[-1]
        planted = {var: bool(rng.getrandbits(1)) for var in range(2, 7)}
        for kind, out, inputs in gates:
            planted[out] = bool(evaluate(kind, inputs, planted))
        expected_output = planted[final]
        base_bad = [c for c in c.saved_clauses if not any(
            planted.get(abs(lit), False) == (lit > 0) for lit in c
        )]
        assert not base_bad, (trial, final, expected_output, base_bad[:3], gates)
        input_pins = [var if planted[var] else -var for var in range(2, 7)]
        for sat_pin in (True, False):
            for lit in input_pins:
                c.add_clause([lit])
            pin = expected_output if sat_pin else not expected_output
            c.add_clause([final if pin else -final])
            clauses = tuple(c.saved_clauses)
            expected = brute(c.n, clauses, gates)
            solver = ReverseSwordOfOrigin(
                c.n, clauses, gates=c.all_gates,
                branch_clause_limit=1, time_limit=30,
            )
            result = solver.solve()
            assert result.status in {"SAT", "UNSAT"}, (trial, sat_pin, result.status)
            assert (result.status == "SAT") == expected, (trial, sat_pin, expected)
            assert expected == sat_pin, (trial, sat_pin, "bad planted test construction")
            if result.status == "SAT":
                assert ls.verify(clauses, result.model)
            total_gates += solver.shared["gate_eliminations"]
            del c.saved_clauses[-6:]
        # Without input pins, gate outputs are not all removed by propagation,
        # so this exercises the functional-projection path itself.
        clauses = tuple(c.saved_clauses)
        solver = ReverseSwordOfOrigin(
            c.n, clauses, gates=c.all_gates,
            branch_clause_limit=5000, time_limit=30,
        )
        result = solver.solve()
        assert result.status == "SAT" and ls.verify(clauses, result.model)
        total_gates += solver.shared["gate_eliminations"]
    assert total_gates > 0
    output = {
        "planted_circuits": trials,
        "pinned_sat_and_unsat_instances": 2 * trials,
        "unpinned_sat_instances": trials,
        "gate_eliminations": total_gates,
        "all_models_verified": True,
        "all_verdicts_match_brute_force": True,
    }
    destination = HERE / "gate_test_results.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)


if __name__ == "__main__":
    main()
