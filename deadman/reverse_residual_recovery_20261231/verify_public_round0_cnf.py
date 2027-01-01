"""Evaluate the zero-round CNF on the independently recovered public witness."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab"), str(HERE)):
    sys.path.insert(0, str(path))

from recover_reverse import ReverseRecovery
from rfc6979lab import circuit as circuit_mod
from rfc6979lab.crypto import G, N, ec_mul
import lucky_seven as ls


def main():
    recovery = json.loads((HERE / "public_round0_recovery.json").read_text(encoding="utf-8"))
    d = int(recovery["recovered_d"], 16)
    k_eff = int(recovery["k_eff"], 16)
    instance = ReverseRecovery()
    assert instance.meta["rounds"] == 0

    model = {1: True}
    for j, lit in enumerate(instance.d_lits):
        model[abs(lit)] = bool((d >> (255 - j)) & 1)
    for j, lit in enumerate(instance.k_eff_lits):
        if lit not in (0, 1):
            model[abs(lit)] = bool((k_eff >> j) & 1) if lit > 0 else not bool((k_eff >> j) & 1)

    r_inv = pow(instance.rr, -1, N)
    const_c = instance.ss * r_inv % N
    const_e = -instance.z * r_inv % N
    numerator = const_c * k_eff + const_e - d
    assert numerator % N == 0
    quotient = numerator // N
    assert 0 <= quotient < (1 << 257)
    for j, lit in enumerate(instance.quotient_lits):
        model[abs(lit)] = bool((quotient >> j) & 1)

    def value(lit):
        if lit == 0:
            return False
        if lit == 1:
            return True
        raw = model[abs(lit)]
        return raw if lit > 0 else not raw

    gate_count = 0
    for kind, output, inputs in instance.gates:
        # fa_gates duplicate functional information already represented by
        # their XOR3 and MAJ gates and have two outputs, so skip them here.
        if kind == "fa":
            continue
        xs = [value(lit) for lit in inputs]
        if kind == "and":
            result = xs[0] and xs[1]
        elif kind == "or":
            result = xs[0] or xs[1]
        elif kind == "xor":
            result = xs[0] != xs[1]
        elif kind == "xor3":
            result = xs[0] ^ xs[1] ^ xs[2]
        elif kind == "mux":
            result = xs[1] if xs[0] else xs[2]
        elif kind == "maj":
            result = sum(xs) >= 2
        else:
            raise AssertionError(kind)
        model[output] = bool(result)
        gate_count += 1

    for var in range(1, instance.nvars + 1):
        model.setdefault(var, False)
    bad = [clause for clause in instance.clauses if not any(
        model.get(abs(lit), False) == (lit > 0) for lit in clause
    )]
    q_ok = ec_mul(d, G) == (
        circuit_mod.as_int(instance.meta["Qx"]),
        circuit_mod.as_int(instance.meta["Qy"]),
    )
    output = {
        "rounds": 0,
        "public_witness_source": "public_round0_recovery.json",
        "gates_evaluated": gate_count,
        "quotient": hex(quotient),
        "full_cnf_clauses": len(instance.clauses),
        "full_cnf_bad_clauses": len(bad),
        "first_bad_clauses": bad[:3],
        "Q_match": q_ok,
        "planted_d_match": d == circuit_mod.as_int(instance.meta["d"]),
        "note": "This independently constructs a witness; it is not a Sword solve result.",
    }
    destination = HERE / "public_round0_cnf_witness.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    assert not bad and q_ok


if __name__ == "__main__":
    main()
