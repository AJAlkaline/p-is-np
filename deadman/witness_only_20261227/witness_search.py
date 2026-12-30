"""Witness-only 3SAT search: actual witness extension versus verifier-only search.

No ROBDD is built.  The search keeps one residual CNF, follows one branch at a
time, and stops at the first verified model.  It is exact if allowed to finish,
but can take exponential time.  Hard budgets cause an explicit abort.

The forced-positive family demonstrates that existence of a witness and a fast
verifier do not tell a fixed-order search which branch contains that witness.
No prior repository file is modified.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from dataclasses import dataclass, replace
from itertools import product
import random
from typing import Iterable, Sequence


Clause = tuple[int, ...]
Residual = tuple[Clause, ...]


def normalise_cnf(clauses: Iterable[Sequence[int]]) -> Residual:
    result: list[Clause] = []
    for clause in clauses:
        literals = {int(lit) for lit in clause}
        if any(-lit in literals for lit in literals):
            continue
        result.append(tuple(sorted(literals, key=lambda lit: (abs(lit), lit < 0))))
    return tuple(sorted(set(result)))


def restrict_cnf(clauses: Residual, var: int, value: bool) -> Residual:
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
    return all(
        any(model[abs(lit) - 1] == (lit > 0) for lit in clause)
        for clause in clauses
    )


def extend_prefix_with_witness(
    clauses: Residual,
    order: Sequence[int],
    prefix: Sequence[bool],
    witness: Sequence[bool],
) -> tuple[tuple[bool, ...], tuple[bool, ...]]:
    """Extend a viable prefix using an actual compatible satisfying witness.

    This is deliberately trivial: knowing the witness already solves search.
    Merely knowing that such a witness exists is not enough to call this function.
    """
    nvars = len(witness)
    if len(order) != nvars or set(order) != set(range(nvars)):
        raise ValueError("order must be a permutation of zero-based variables")
    if len(prefix) >= nvars:
        raise ValueError("only a strict prefix can be extended")
    for level, bit in enumerate(prefix):
        if witness[order[level]] != bit:
            raise ValueError("witness does not match the prefix")
    if not verify_cnf(clauses, witness):
        raise ValueError("witness does not satisfy the CNF")
    next_bit = witness[order[len(prefix)]]
    return tuple(prefix) + (next_bit,), tuple(witness)


@dataclass(frozen=True)
class SearchLimits:
    max_states: int
    max_verifier_calls: int

    def __post_init__(self) -> None:
        if min(self.max_states, self.max_verifier_calls) < 0:
            raise ValueError("search limits must be nonnegative")


@dataclass
class SearchStats:
    states: int = 0
    verifier_calls: int = 0
    pruned_states: int = 0


class SearchBudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class SearchResult:
    model: tuple[bool, ...] | None
    stats: SearchStats


class VerifierOnlySearch:
    """False-first DFS with exact residual pruning and a model verifier."""

    def __init__(
        self,
        nvars: int,
        clauses: Iterable[Sequence[int]],
        order: Sequence[int] | None = None,
        limits: SearchLimits | None = None,
    ) -> None:
        self.nvars = int(nvars)
        if self.nvars < 0:
            raise ValueError("nvars must be nonnegative")
        raw = tuple(tuple(int(lit) for lit in clause) for clause in clauses)
        for clause in raw:
            for lit in clause:
                if lit == 0 or not 1 <= abs(lit) <= self.nvars:
                    raise ValueError(f"literal {lit} is outside the CNF")
        self.original = normalise_cnf(raw)
        self.order = tuple(range(self.nvars)) if order is None else tuple(order)
        if len(self.order) != self.nvars or set(self.order) != set(range(self.nvars)):
            raise ValueError("order must be a permutation of zero-based variables")
        self.limits = limits or SearchLimits(10_000_000, 10_000_000)
        self._model = [False] * self.nvars
        self._stats = SearchStats()

    def _enter_state(self) -> None:
        if self._stats.states >= self.limits.max_states:
            raise SearchBudgetExceeded("search-state budget exceeded")
        self._stats.states += 1

    def _candidate(self) -> tuple[bool, ...] | None:
        if self._stats.verifier_calls >= self.limits.max_verifier_calls:
            raise SearchBudgetExceeded("verifier-call budget exceeded")
        self._stats.verifier_calls += 1
        if verify_cnf(self.original, self._model):
            return tuple(self._model)
        return None

    def _search(self, level: int, residual: Residual) -> tuple[bool, ...] | None:
        self._enter_state()
        if level == self.nvars:
            return self._candidate()
        if not residual:
            # Every clause is already satisfied; unassigned variables are free.
            model = self._candidate()
            if model is None:
                raise RuntimeError("internal error: satisfied residual rejected")
            return model
        if any(not clause for clause in residual):
            # Every completion contains this falsified clause.
            self._stats.pruned_states += 1
            return None

        var = self.order[level]
        for value in (False, True):
            self._model[var] = value
            model = self._search(level + 1, restrict_cnf(residual, var, value))
            if model is not None:
                return model
        self._model[var] = False
        return None

    def search(self) -> SearchResult:
        model = self._search(0, self.original)
        return SearchResult(model=model, stats=replace(self._stats))


def forced_positive_family(k: int) -> tuple[int, Residual, tuple[int, ...], tuple[int, ...]]:
    """Four 3-clauses per x_i force x_i true; auxiliary a,b are unconstrained.

    Variable numbering is x_1,...,x_k,a,b.  The models are exactly all x_i=true,
    with a,b arbitrary.  Numeric order is bad for false-first DFS; a,b,x order
    exposes each wrong x_i immediately by an empty residual clause.
    """
    if k < 1:
        raise ValueError("k must be positive")
    nvars = k + 2
    a, b = k + 1, k + 2  # one-based DIMACS variables
    clauses: list[Clause] = []
    for i in range(1, k + 1):
        clauses.extend(((i, a, b), (i, a, -b), (i, -a, b), (i, -a, -b)))
    bad_order = tuple(range(nvars))
    good_order = (k, k + 1, *range(k))
    return nvars, normalise_cnf(clauses), bad_order, good_order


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
        source = normalise_cnf(clauses)
        order = list(range(nvars))
        rng.shuffle(order)
        result = VerifierOnlySearch(
            nvars,
            source,
            order,
            SearchLimits(100_000, 100_000),
        ).search()
        models = [m for m in product((False, True), repeat=nvars) if verify_cnf(source, m)]
        if (result.model is not None) != bool(models):
            raise AssertionError(("wrong SAT verdict", trial))
        if result.model is not None and not verify_cnf(source, result.model):
            raise AssertionError(("bad returned model", trial))

        if models:
            witness = models[0]
            prefix: tuple[bool, ...] = ()
            for _ in range(nvars):
                prefix, returned = extend_prefix_with_witness(source, order, prefix, witness)
                if returned != witness:
                    raise AssertionError("witness extension should retain the same witness")
            expected_prefix = tuple(witness[var] for var in order)
            if prefix != expected_prefix:
                raise AssertionError("witness-guided path does not match its witness")

    print(
        f"witness-only self-test: {trials} random CNFs, search and "
        "actual-witness extension checked"
    )


def scaling_test() -> None:
    print(" k  bad_states  bad_verifier_calls  good_states  good_verifier_calls")
    for k in range(1, 11):
        nvars, clauses, bad_order, good_order = forced_positive_family(k)
        bad = VerifierOnlySearch(nvars, clauses, bad_order).search()
        good = VerifierOnlySearch(nvars, clauses, good_order).search()
        if bad.model is None or good.model is None:
            raise AssertionError("forced-positive family must be SAT")
        expected_bad_states = 8 * (1 << k) - 7
        expected_bad_calls = 4 * ((1 << k) - 1) + 1
        if bad.stats.states != expected_bad_states:
            raise AssertionError(("bad states", k, bad.stats.states, expected_bad_states))
        if bad.stats.verifier_calls != expected_bad_calls:
            raise AssertionError(("bad calls", k, bad.stats.verifier_calls, expected_bad_calls))
        if good.stats.states != 2 * k + 3 or good.stats.verifier_calls != 2:
            raise AssertionError(("unexpected good-order cost", k, good.stats))
        print(
            f"{k:2d} {bad.stats.states:11d} {bad.stats.verifier_calls:19d} "
            f"{good.stats.states:12d} {good.stats.verifier_calls:20d}"
        )

    nvars, clauses, bad_order, _ = forced_positive_family(12)
    try:
        VerifierOnlySearch(
            nvars,
            clauses,
            bad_order,
            SearchLimits(1_000, 100_000),
        ).search()
    except SearchBudgetExceeded as error:
        print(f"Polynomially capped k=12 witness search: explicit abort ({error}).")
    else:
        raise AssertionError("the deliberately small search budget should be exceeded")


if __name__ == "__main__":
    self_test()
    scaling_test()
