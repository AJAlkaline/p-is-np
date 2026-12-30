"""Generic verifier-guided Shannon ROBDD construction with hard budgets.

The polynomial CNF verifier evaluates complete assignments.  The compiler uses
Shannon expansion in a fixed variable order, memoizes syntactically identical
restricted CNFs, and reduces nodes through a unique table.  It is exact whenever
it returns a Compilation.

Polynomial resource limits do NOT preserve universal completeness: exceeding a
limit raises CompilationBudgetExceeded instead of returning an approximate
answer.  No existing repository file is modified by this module.
"""
from __future__ import annotations

# Keep imports of repository modules, if this file is extended later, from
# writing bytecode into any pre-existing source directory.
import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass, replace
from itertools import product
import random
from typing import Iterable, Sequence


Clause = tuple[int, ...]
Residual = tuple[Clause, ...]


def normalise_cnf(clauses: Iterable[Sequence[int]]) -> Residual:
    """Canonicalize syntax without changing the represented Boolean function."""
    result: list[Clause] = []
    for clause in clauses:
        literals = {int(lit) for lit in clause}
        if any(-lit in literals for lit in literals):
            # A tautological clause imposes no constraint.
            continue
        result.append(tuple(sorted(literals, key=lambda lit: (abs(lit), lit < 0))))
    return tuple(sorted(set(result)))


def restrict_cnf(clauses: Residual, var: int, value: bool) -> Residual:
    """Restrict a zero-based variable, preserving the exact residual function."""
    satisfied_literal = var + 1 if value else -(var + 1)
    restricted: list[Clause] = []
    for clause in clauses:
        if satisfied_literal in clause:
            continue
        restricted.append(tuple(
            lit for lit in clause if lit != -satisfied_literal
        ))
    return normalise_cnf(restricted)


def verify_cnf(clauses: Residual, model: Sequence[bool]) -> bool:
    """Polynomial-time verification of one complete assignment."""
    for clause in clauses:
        if not any(model[abs(lit) - 1] == (lit > 0) for lit in clause):
            return False
    return True


@dataclass(frozen=True)
class CompilationLimits:
    max_states: int
    max_nodes: int
    max_verifier_calls: int

    def __post_init__(self) -> None:
        if min(self.max_states, self.max_nodes, self.max_verifier_calls) < 0:
            raise ValueError("compilation limits must be nonnegative")


@dataclass
class BuildStats:
    states: int = 0
    memo_hits: int = 0
    verifier_calls: int = 0
    nodes: int = 0


class CompilationBudgetExceeded(RuntimeError):
    """No exact compilation is returned when a declared budget is exceeded."""


@dataclass(frozen=True)
class Compilation:
    nvars: int
    order: tuple[int, ...]
    root: int
    # Terminals are IDs 0 (false) and 1 (true); these two entries are None.
    nodes: tuple[tuple[int, int, int] | None, ...]
    stats: BuildStats


class VerifierShannonCompiler:
    """Build an exact fixed-order ROBDD using a polynomial leaf verifier."""

    def __init__(
        self,
        nvars: int,
        clauses: Iterable[Sequence[int]],
        order: Sequence[int] | None = None,
        limits: CompilationLimits | None = None,
    ) -> None:
        self.nvars = int(nvars)
        if self.nvars < 0:
            raise ValueError("nvars must be nonnegative")
        raw_clauses = tuple(tuple(int(lit) for lit in clause) for clause in clauses)
        for clause in raw_clauses:
            for lit in clause:
                if lit == 0 or not 1 <= abs(lit) <= self.nvars:
                    raise ValueError(f"literal {lit} is outside the CNF")
        self.original = normalise_cnf(raw_clauses)
        self.order = tuple(range(self.nvars)) if order is None else tuple(order)
        if set(self.order) != set(range(self.nvars)) or len(self.order) != self.nvars:
            raise ValueError("order must contain every zero-based variable exactly once")
        self.limits = limits or CompilationLimits(1_000_000, 100_000, 1_000_000)
        self._nodes: list[tuple[int, int, int] | None] = [None, None]
        self._unique: dict[tuple[int, int, int], int] = {}
        self._memo: dict[tuple[int, Residual], int] = {}
        self._model = [False] * self.nvars
        self._stats = BuildStats()

    def _enter_state(self) -> None:
        if self._stats.states >= self.limits.max_states:
            raise CompilationBudgetExceeded("state budget exceeded")
        self._stats.states += 1

    def _call_verifier(self) -> bool:
        if self._stats.verifier_calls >= self.limits.max_verifier_calls:
            raise CompilationBudgetExceeded("verifier-call budget exceeded")
        self._stats.verifier_calls += 1
        return verify_cnf(self.original, self._model)

    def _mk(self, level: int, low: int, high: int) -> int:
        if low == high:
            return low
        key = (level, low, high)
        cached = self._unique.get(key)
        if cached is not None:
            return cached
        if self._stats.nodes >= self.limits.max_nodes:
            raise CompilationBudgetExceeded("node budget exceeded")
        uid = len(self._nodes)
        self._nodes.append((level, low, high))
        self._unique[key] = uid
        self._stats.nodes += 1
        return uid

    def _build(self, level: int, residual: Residual) -> int:
        self._enter_state()
        key = (level, residual)
        cached = self._memo.get(key)
        if cached is not None:
            self._stats.memo_hits += 1
            return cached

        if level == self.nvars:
            # This is the only semantic oracle used: polynomial evaluation of a
            # complete assignment.  No UNSAT or residual-equivalence oracle is
            # assumed at internal nodes.
            result = int(self._call_verifier())
        else:
            var = self.order[level]
            self._model[var] = False
            low = self._build(level + 1, restrict_cnf(residual, var, False))
            self._model[var] = True
            high = self._build(level + 1, restrict_cnf(residual, var, True))
            self._model[var] = False
            result = self._mk(level, low, high)

        self._memo[key] = result
        return result

    def compile(self) -> Compilation:
        root = self._build(0, self.original)
        return Compilation(
            nvars=self.nvars,
            order=self.order,
            root=root,
            nodes=tuple(self._nodes),
            stats=replace(self._stats),
        )


def clause_grouped_order(nvars: int, clauses: Iterable[Sequence[int]]) -> tuple[int, ...]:
    """A deterministic heuristic: group first-seen variables by input clause."""
    if nvars < 0:
        raise ValueError("nvars must be nonnegative")
    order: list[int] = []
    seen: set[int] = set()
    for clause in clauses:
        for lit in clause:
            var = abs(int(lit)) - 1
            if 0 <= var < nvars and var not in seen:
                seen.add(var)
                order.append(var)
    order.extend(var for var in range(nvars) if var not in seen)
    return tuple(order)


def compile_with_order_fallback(
    nvars: int,
    clauses: Iterable[Sequence[int]],
    limits: CompilationLimits,
    orders: Sequence[Sequence[int]] | None = None,
) -> Compilation:
    """Try candidate orders under hard budgets; exact on success, never approximate.

    Polynomially many candidates with polynomial per-order limits give an
    explicitly polynomial-time *partial* compiler.  If every candidate exceeds
    its budget, this function raises CompilationBudgetExceeded.  No claim is
    made that the default heuristics cover every CNF.
    """
    base = tuple(tuple(int(lit) for lit in clause) for clause in clauses)
    if orders is None:
        grouped = clause_grouped_order(nvars, base)
        orders = (tuple(range(nvars)), grouped)

    attempted: set[tuple[int, ...]] = set()
    last_error: CompilationBudgetExceeded | None = None
    for candidate in orders:
        order = tuple(candidate)
        if order in attempted:
            continue
        attempted.add(order)
        try:
            return VerifierShannonCompiler(nvars, base, order, limits).compile()
        except CompilationBudgetExceeded as error:
            last_error = error
    if last_error is not None:
        raise CompilationBudgetExceeded("all candidate orders exhausted") from last_error
    raise ValueError("at least one distinct candidate order is required")


def evaluate(compilation: Compilation, model: Sequence[bool]) -> bool:
    if len(model) != compilation.nvars:
        raise ValueError("model has the wrong length")
    edge = compilation.root
    while edge not in (0, 1):
        record = compilation.nodes[edge]
        if record is None:
            raise RuntimeError("invalid nonterminal edge")
        level, low, high = record
        var = compilation.order[level]
        edge = high if model[var] else low
    return bool(edge)


def self_test(trials: int = 50, seed: int = 20261227) -> None:
    rng = random.Random(seed)
    for trial in range(trials):
        nvars = rng.randint(1, 5)
        clauses: list[Clause] = []
        for _ in range(rng.randint(0, 10)):
            width = rng.randint(0, min(3, nvars))
            variables = rng.sample(range(1, nvars + 1), width)
            clauses.append(tuple(
                var if rng.choice((False, True)) else -var for var in variables
            ))
        order = list(range(nvars))
        rng.shuffle(order)
        compilation = VerifierShannonCompiler(
            nvars,
            clauses,
            order,
            CompilationLimits(100_000, 100_000, 100_000),
        ).compile()
        expected_source = normalise_cnf(clauses)
        for model in product((False, True), repeat=nvars):
            expected = verify_cnf(expected_source, model)
            if evaluate(compilation, model) != expected:
                raise AssertionError(("wrong ROBDD value", trial, model))

    try:
        VerifierShannonCompiler(
            2,
            [(1, 2)],
            limits=CompilationLimits(1, 100, 100),
        ).compile()
    except CompilationBudgetExceeded:
        pass
    else:
        raise AssertionError("a one-state budget should stop the construction")

    if not evaluate(VerifierShannonCompiler(0, []).compile(), ()):
        raise AssertionError("empty CNF should be true")
    if evaluate(VerifierShannonCompiler(0, [()]).compile(), ()):
        raise AssertionError("an empty clause should be false")
    try:
        VerifierShannonCompiler(1, [(0,)])
    except ValueError:
        pass
    else:
        raise AssertionError("zero is not a valid DIMACS literal")

    print(
        f"verifier-guided self-test: {trials} random CNFs, "
        "all assignments checked; bounded abort verified"
    )


if __name__ == "__main__":
    self_test()
