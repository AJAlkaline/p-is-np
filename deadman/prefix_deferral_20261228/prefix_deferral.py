"""Test deferred, no-backtracking prefix search with exact local 2SAT propagation."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass
from itertools import combinations, product
from pathlib import Path
import random
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from local_block_rule_20261228.local_block_analysis import (
    Clause,
    brute_sat,
    centered_block_sides,
    incident_block,
    parity_triangle_counterexample,
    simplify,
    variables,
    verify,
)


@dataclass(frozen=True)
class Decision:
    var: int
    value: bool
    kind: str


@dataclass
class RunResult:
    status: str
    model: dict[int, bool] | None
    decisions: list[Decision]
    guesses: int
    local_checks: int
    max_residual_clauses: int


class DeferredPrefixSearch:
    """Polynomial-budget, no-backtracking SAT search; may return INCONCLUSIVE.

    Deterministic moves are unit propagation, pure-literal assignment, and exact
    centered-block literal forcing. Before guessing, every later variable is
    scanned for a deterministic move, maximizing the chance for deferral to help.
    """

    def __init__(
        self,
        nvars: int,
        clauses: Sequence[Clause],
        order: Sequence[int] | None = None,
        local_mode: str = "all",
        guess_value: bool = False,
        guess_strategy: str = "first",
        use_pure: bool = True,
    ) -> None:
        if local_mode not in ("all", "over7"):
            raise ValueError("local_mode must be 'all' or 'over7'")
        if guess_strategy not in ("first", "last"):
            raise ValueError("guess_strategy must be 'first' or 'last'")
        self.nvars = nvars
        self.original = tuple(tuple(c) for c in clauses)
        self.order = tuple(order or range(1, nvars + 1))
        if set(self.order) != set(range(1, nvars + 1)):
            raise ValueError("order must be a permutation of all variables")
        self.local_mode = local_mode
        self.guess_value = guess_value
        self.guess_strategy = guess_strategy
        self.use_pure = use_pure
        self.assigned: dict[int, bool] = {}
        self.decisions: list[Decision] = []
        self.guesses = 0
        self.local_checks = 0
        self.max_residual_clauses = len(self.original)
        self.check_budget = max(100, 4 * nvars * nvars + 4 * nvars)

    def run(self) -> RunResult:
        residual = self.original
        while True:
            self.max_residual_clauses = max(self.max_residual_clauses, len(residual))
            if any(len(clause) == 0 for clause in residual):
                status = "INCONCLUSIVE" if self.guesses else "UNSAT"
                return self.result(status, None)
            if not residual:
                model = {var: self.assigned.get(var, False) for var in self.order}
                if not verify(self.original, model):
                    raise AssertionError("constructed model failed verification")
                return self.result("SAT", model)

            unit = next((clause[0] for clause in residual if len(clause) == 1), None)
            if unit is not None:
                residual = self.assign(residual, abs(unit), unit > 0, "unit")
                continue

            if self.use_pure:
                signs: dict[int, set[bool]] = {}
                for clause in residual:
                    for lit in clause:
                        signs.setdefault(abs(lit), set()).add(lit > 0)
                pure = next(
                    ((var, next(iter(values))) for var, values in signs.items()
                     if len(values) == 1),
                    None,
                )
                if pure is not None:
                    residual = self.assign(residual, pure[0], pure[1], "pure")
                    continue

            candidates = [
                var for var in self.order
                if var not in self.assigned and any(abs(lit) == var for c in residual for lit in c)
            ]
            forced: tuple[int, bool] | None = None
            for var in candidates:
                block = incident_block(residual, var)
                if self.local_mode == "over7" and len(block) <= 7:
                    continue
                if self.local_checks >= self.check_budget:
                    return self.result("ABORTED", None)
                self.local_checks += 1
                false_side, true_side = centered_block_sides(block, var)
                if not false_side and not true_side:
                    status = "INCONCLUSIVE" if self.guesses else "UNSAT"
                    return self.result(status, None)
                if false_side != true_side:
                    forced = (var, true_side)
                    break
            if forced is not None:
                residual = self.assign(residual, forced[0], forced[1], "local")
                continue

            if not candidates:
                raise AssertionError("nonempty residual has no candidate variable")
            var = candidates[0] if self.guess_strategy == "first" else candidates[-1]
            self.guesses += 1
            residual = self.assign(residual, var, self.guess_value, "guess")

    def assign(self, residual: Sequence[Clause], var: int, value: bool, kind: str) -> Sequence[Clause]:
        if var in self.assigned:
            raise AssertionError("variable assigned twice")
        self.assigned[var] = value
        self.decisions.append(Decision(var, value, kind))
        return simplify(residual, var, value)

    def result(self, status: str, model: dict[int, bool] | None) -> RunResult:
        return RunResult(
            status=status,
            model=model,
            decisions=list(self.decisions),
            guesses=self.guesses,
            local_checks=self.local_checks,
            max_residual_clauses=self.max_residual_clauses,
        )


def model_count(nvars: int, clauses: Sequence[Clause]) -> int:
    total = 0
    for bits in product((False, True), repeat=nvars):
        model = {var: bits[var - 1] for var in range(1, nvars + 1)}
        total += verify(clauses, model)
    return total


def random_exact3(nvars: int, count: int, rng: random.Random) -> tuple[Clause, ...]:
    pool = [
        tuple(var if sign else -var for var, sign in zip(vertices, signs))
        for vertices in combinations(range(1, nvars + 1), 3)
        for signs in product((False, True), repeat=3)
    ]
    return tuple(rng.sample(pool, min(count, len(pool))))


def grouped_formula(k: int) -> tuple[int, tuple[Clause, ...]]:
    return 3 * k, tuple((3 * i + 1, 3 * i + 2, 3 * i + 3) for i in range(k))


def clique_formula(nvars: int) -> tuple[Clause, ...]:
    return tuple(tuple(c) for c in combinations(range(1, nvars + 1), 3))


def check_return_contract(nvars: int, clauses: Sequence[Clause], result: RunResult) -> None:
    if result.status == "SAT":
        if result.model is None or not verify(clauses, result.model):
            raise AssertionError("unverified SAT result")
    elif result.status == "UNSAT":
        if result.guesses:
            raise AssertionError("UNSAT was returned after a guess")
        if nvars <= 12 and brute_sat(clauses):
            raise AssertionError("false UNSAT result")
    elif result.status not in ("INCONCLUSIVE", "ABORTED"):
        raise AssertionError(("unknown status", result.status))


def structured_tests() -> None:
    for k in (1, 4, 8, 12):
        nvars, clauses = grouped_formula(k)
        for mode in ("over7", "all"):
            result = DeferredPrefixSearch(nvars, clauses, local_mode=mode).run()
            check_return_contract(nvars, clauses, result)
            if result.status != "SAT":
                raise AssertionError(("grouped family failed", k, mode, result.status))
        print(f"G_k k={k}: SAT, {len(result.decisions)} assignments, {result.guesses} guesses")

    for nvars in (4, 6, 8, 10):
        clauses = clique_formula(nvars)
        result = DeferredPrefixSearch(nvars, clauses, local_mode="all").run()
        check_return_contract(nvars, clauses, result)
        if result.status != "SAT":
            raise AssertionError(("positive clique family failed", nvars, result.status))
        print(f"F_n n={nvars}: SAT, {len(result.decisions)} assignments, {result.guesses} guesses")

    parity = parity_triangle_counterexample()
    parity_vars = max(variables(parity))
    result = DeferredPrefixSearch(parity_vars, parity, local_mode="all").run()
    check_return_contract(parity_vars, parity, result)
    if brute_sat(parity) or result.status == "SAT":
        raise AssertionError("parity ground truth mismatch")
    print(
        f"odd parity triangle: exact UNSAT ground truth; no-backtrack={result.status}, "
        f"guesses={result.guesses}, local_checks={result.local_checks}"
    )


def random_tests(trials: int = 300) -> tuple[int, tuple[Clause, ...], dict[int, bool], RunResult]:
    rng = random.Random(20261228)
    stats = {
        "SAT solved": 0,
        "SAT missed": 0,
        "UNSAT certified": 0,
        "UNSAT inconclusive": 0,
        "ABORTED": 0,
    }
    showcase: tuple[int, tuple[Clause, ...], dict[int, bool], RunResult] | None = None

    for trial in range(trials):
        nvars = rng.randint(3, 7)
        clauses = random_exact3(nvars, rng.randint(4, 20), rng)
        result = DeferredPrefixSearch(nvars, clauses, local_mode="all").run()
        check_return_contract(nvars, clauses, result)
        count = model_count(nvars, clauses)
        if count:
            if result.status == "SAT":
                stats["SAT solved"] += 1
            elif result.status == "INCONCLUSIVE":
                stats["SAT missed"] += 1
            elif result.status == "ABORTED":
                stats["ABORTED"] += 1
            else:
                raise AssertionError("false UNSAT on random SAT instance")
        else:
            if result.status == "UNSAT":
                stats["UNSAT certified"] += 1
            elif result.status == "INCONCLUSIVE":
                stats["UNSAT inconclusive"] += 1
            elif result.status == "ABORTED":
                stats["ABORTED"] += 1
            else:
                raise AssertionError("false SAT on random UNSAT instance")

        if (
            showcase is None
            and nvars >= 4
            and count == 1
            and result.status == "INCONCLUSIVE"
            and result.decisions
            and result.decisions[0].kind == "guess"
        ):
            witness = next(
                {var: bits[var - 1] for var in range(1, nvars + 1)}
                for bits in product((False, True), repeat=nvars)
                if verify(clauses, {var: bits[var - 1] for var in range(1, nvars + 1)})
            )
            showcase = (nvars, clauses, witness, result)

    print("random exact-3CNF, stronger all-variable propagation:")
    for key, value in stats.items():
        print(f"  {key}: {value}")

    if showcase is None:
        raise AssertionError("no unique-model no-backtracking counterexample found")
    nvars, clauses, witness, result = showcase
    first = result.decisions[0]
    wrong_residual = simplify(clauses, first.var, first.value)
    if brute_sat(wrong_residual):
        raise AssertionError("showcase first guess was not globally wrong")
    block = incident_block(clauses, first.var)
    sides = centered_block_sides(block, first.var)
    if sides != (True, True):
        raise AssertionError("showcase central bit was locally determined")

    print("unique-model counterexample:")
    print(f"  variables: {nvars}; clauses: {len(clauses)}; unique model: {witness}")
    print(f"  CNF: {clauses}")
    print(
        f"  first guess x{first.var}={first.value}; locally both sides viable={sides}; "
        "globally wrong residual=UNSAT"
    )
    opposite = DeferredPrefixSearch(
        nvars, clauses, local_mode="all", guess_value=not first.value
    ).run()
    check_return_contract(nvars, clauses, opposite)
    print(f"  opposite initial polarity: {opposite.status}, guesses={opposite.guesses}")
    return nvars, clauses, witness, result


def main() -> None:
    structured_tests()
    nvars, clauses, _, _ = random_tests()
    print("counterexample strategy variants:")
    for mode in ("over7", "all"):
        for strategy in ("first", "last"):
            for value in (False, True):
                result = DeferredPrefixSearch(
                    nvars,
                    clauses,
                    local_mode=mode,
                    guess_strategy=strategy,
                    guess_value=value,
                ).run()
                check_return_contract(nvars, clauses, result)
                print(
                    f"  mode={mode}, guess={strategy}, value={value}: "
                    f"{result.status}, guesses={result.guesses}"
                )
    print("all return contracts and counterexample strategy variants checked")


if __name__ == "__main__":
    main()
