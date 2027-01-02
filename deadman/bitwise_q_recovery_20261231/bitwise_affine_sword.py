"""Forward bit-recursive affine residuals for ReverseSwordOfOrigin.

The arithmetic front end processes one public input bit at a time, maintains
exact quotient/remainder residuals, and then emits the private remainder one
bit at a time. A candidate is accepted only after functional gate completion
and verification against every original CNF clause. Otherwise the exact
reverse-residual solver remains the fallback.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (
    str(ROOT / "sword_of_origin"),
    str(ROOT / "reverse_residual_recovery_20261231"),
    str(ROOT / "word_level_recovery_20261231"),
):
    if path not in sys.path:
        sys.path.insert(0, path)

from reverse_sword import ReverseSwordOfOrigin
from word_sword import (
    WordLevelReverseSwordOfOrigin,
    _evaluate_gate,
    _get_lit,
    _put_bit,
)


@dataclass(frozen=True)
class BitwiseAffineDivisionConstraint:
    """L = quotient * modulus + remainder, with 0 <= remainder < modulus."""

    left: int
    modulus: int
    quotient_lits_msb: tuple[int, ...]
    remainder_lits_msb: tuple[int, ...]

    def derive(self):
        if self.left < 0 or self.modulus <= 0:
            raise ValueError("invalid affine division constraint")

        # Forward residual for binary long division:
        #   A_j = 2 * R_(j-1) + input_bit_j
        #   q_j = [A_j >= modulus]
        #   R_j = A_j - q_j * modulus
        # The invariant 0 <= R_j < modulus holds after every bit.
        input_width = max(1, self.left.bit_length())
        quotient = 0
        remainder = 0
        division_steps = []
        for index in reversed(range(input_width)):
            input_bit = (self.left >> index) & 1
            accumulator = 2 * remainder + input_bit
            quotient_bit = int(accumulator >= self.modulus)
            remainder = accumulator - quotient_bit * self.modulus
            quotient = (quotient << 1) | quotient_bit
            if not 0 <= remainder < self.modulus:
                raise AssertionError("bit residual left the scalar domain")
            division_steps.append({
                "input_bit_index": index,
                "input_bit": input_bit,
                "quotient_bit": quotient_bit,
                "remainder_after": hex(remainder),
            })

        if quotient * self.modulus + remainder != self.left:
            raise AssertionError("bitwise division identity failed")
        if quotient >= 1 << len(self.quotient_lits_msb):
            raise ValueError("derived quotient does not fit its CNF vector")
        if remainder >= 1 << len(self.remainder_lits_msb):
            raise ValueError("derived remainder does not fit its CNF vector")

        # Emit d from its most significant to least significant bit.  This is
        # another exact forward residual: subtract each selected place value
        # and require the final residual to be zero.
        residual = remainder
        remainder_bits = []
        remainder_steps = []
        width = len(self.remainder_lits_msb)
        for output_index in range(width):
            place = 1 << (width - 1 - output_index)
            bit = int(residual >= place)
            if bit:
                residual -= place
            remainder_bits.append(bit)
            remainder_steps.append({
                "d_bit_index": width - 1 - output_index,
                "bit": bit,
                "residual_after": hex(residual),
            })
        if residual != 0:
            raise AssertionError("private-bit residual did not reach zero")
        if sum(bit << (width - 1 - i) for i, bit in enumerate(remainder_bits)) != remainder:
            raise AssertionError("private-bit reconstruction mismatch")

        return quotient, remainder, {
            "construction": "forward_recursive_binary_division_and_remainder_bits",
            "input_bits_processed": input_width,
            "quotient_bits_derived": len(division_steps),
            "private_bits_derived": len(remainder_bits),
            "private_bit_order": "MSB_to_LSB",
            "division_identity_verified": True,
            "remainder_domain_verified": True,
            "final_private_residual_zero": True,
            "division_steps": division_steps,
            "remainder_steps": remainder_steps,
        }


class ForwardBitwiseReverseSwordOfOrigin(WordLevelReverseSwordOfOrigin):
    """Sword front end with verified forward bit-recursive affine residuals."""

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
        q_width = len(self.arithmetic.quotient_lits_msb)
        d_width = len(self.arithmetic.remainder_lits_msb)
        for index, lit in enumerate(self.arithmetic.quotient_lits_msb):
            _put_bit(model, lit, (quotient >> (q_width - 1 - index)) & 1)
        for step, lit in zip(
            derivation["remainder_steps"], self.arithmetic.remainder_lits_msb
        ):
            _put_bit(model, lit, step["bit"])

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
        if d_width != derivation["private_bits_derived"]:
            raise AssertionError("private-bit count mismatch")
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
            result.method = "forward_recursive_bit_residual+functional_gate_completion"
            return result
        # Do not silently turn an arithmetic/front-end failure into UNSAT.
        return ReverseSwordOfOrigin.solve(self)
