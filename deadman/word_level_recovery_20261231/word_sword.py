"""Word-level arithmetic front end for ReverseSwordOfOrigin.

The shortcut is accepted only when it constructs a complete assignment that
satisfies every original CNF clause. Otherwise solving falls back to the exact
reverse residual implementation. No unverified arithmetic result is returned.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "reverse_residual_recovery_20261231")):
    sys.path.insert(0, str(path))

import lucky_seven as ls
from reverse_sword import ReverseSwordOfOrigin


@dataclass(frozen=True)
class AffineDivisionConstraint:
    """L = quotient * modulus + remainder, with 0 <= remainder < modulus."""

    left: int
    modulus: int
    quotient_lits_msb: tuple[int, ...]
    remainder_lits_msb: tuple[int, ...]
    limb_bits: int = 32

    def derive(self):
        if self.left < 0 or self.modulus <= 0 or self.limb_bits <= 0:
            raise ValueError("invalid affine division constraint")
        base = 1 << self.limb_bits
        limb_count = max(1, (self.left.bit_length() + self.limb_bits - 1) // self.limb_bits)
        quotient = 0
        remainder = 0
        digits = []
        # Schoolbook long division. The invariant before each step is
        # remainder < modulus, hence accumulator < modulus * base and the
        # next quotient digit is strictly less than base.
        for index in reversed(range(limb_count)):
            input_limb = (self.left >> (index * self.limb_bits)) & (base - 1)
            accumulator = remainder * base + input_limb
            digit = accumulator // self.modulus
            if not 0 <= digit < base:
                raise AssertionError("word division digit exceeds limb width")
            remainder = accumulator - digit * self.modulus
            quotient = (quotient << self.limb_bits) | digit
            digits.append(digit)
        if not 0 <= remainder < self.modulus:
            raise AssertionError("word division remainder outside scalar domain")
        if quotient * self.modulus + remainder != self.left:
            raise AssertionError("word division identity failed")
        if quotient >= 1 << len(self.quotient_lits_msb):
            raise ValueError("derived quotient does not fit its CNF bit vector")
        if remainder >= 1 << len(self.remainder_lits_msb):
            raise ValueError("derived remainder does not fit its CNF bit vector")
        return quotient, remainder, {
            "limb_bits": self.limb_bits,
            "input_limbs": limb_count,
            "quotient_digits_msb": digits,
            "division_identity_verified": True,
            "remainder_domain_verified": True,
        }


def _put_bit(model, lit, bit):
    if lit in (0, 1):
        if int(lit) != int(bool(bit)):
            raise AssertionError("constant literal mismatch")
        return
    model[abs(lit)] = bool(bit) if lit > 0 else not bool(bit)


def _get_lit(model, lit):
    if lit == 0:
        return False
    if lit == 1:
        return True
    value = model[abs(lit)]
    return value if lit > 0 else not value


def _evaluate_gate(kind, inputs):
    if kind == "and":
        return inputs[0] and inputs[1]
    if kind == "or":
        return inputs[0] or inputs[1]
    if kind == "xor":
        return inputs[0] != inputs[1]
    if kind == "xor3":
        return inputs[0] ^ inputs[1] ^ inputs[2]
    if kind == "mux":
        return inputs[1] if inputs[0] else inputs[2]
    if kind == "maj":
        return sum(inputs) >= 2
    raise ValueError(f"unsupported gate kind: {kind}")


class WordLevelReverseSwordOfOrigin(ReverseSwordOfOrigin):
    """Reverse Sword with an optional verified word-arithmetic SAT shortcut."""

    def __init__(self, nvars, clauses, *, arithmetic=None, **kwargs):
        self.ordered_gates = list(kwargs.get("gates") or ())
        super().__init__(nvars, clauses, **kwargs)
        self.arithmetic = arithmetic
        self.word_report = {"attempted": False, "model_accepted": False}

    def _attempt_word_model(self):
        if self.arithmetic is None:
            return None
        self.word_report["attempted"] = True
        try:
            quotient, remainder, derivation = self.arithmetic.derive()
        except (ValueError, AssertionError) as exc:
            self.word_report["derivation_rejected"] = repr(exc)
            return None
        self.word_report["derivation"] = derivation
        model = {1: True}
        for index, lit in enumerate(self.arithmetic.quotient_lits_msb):
            bit = (quotient >> (len(self.arithmetic.quotient_lits_msb) - 1 - index)) & 1
            _put_bit(model, lit, bit)
        for index, lit in enumerate(self.arithmetic.remainder_lits_msb):
            bit = (remainder >> (len(self.arithmetic.remainder_lits_msb) - 1 - index)) & 1
            _put_bit(model, lit, bit)
        try:
            evaluated = 0
            for kind, output, inputs in self.ordered_gates:
                if kind == "fa":
                    continue
                values = [_get_lit(model, lit) for lit in inputs]
                model[output] = bool(_evaluate_gate(kind, values))
                evaluated += 1
        except (KeyError, ValueError) as exc:
            self.word_report["gate_completion_rejected"] = repr(exc)
            return None
        for var in range(1, self.nvars + 1):
            model.setdefault(var, False)
        bad = sum(not any(
            model.get(abs(lit), False) == (lit > 0) for lit in clause
        ) for clause in self.raw)
        self.word_report["gates_evaluated"] = evaluated
        self.word_report["full_cnf_bad_clauses"] = bad
        if bad:
            return None
        self.word_report.update({
            "model_accepted": True,
            "derived_quotient": hex(quotient),
            "derived_remainder": hex(remainder),
        })
        return model

    def solve(self):
        model = self._attempt_word_model()
        if model is not None:
            result = self._result("SAT", model)
            result.method = "word_level_long_division+functional_gate_completion"
            return result
        return super().solve()
