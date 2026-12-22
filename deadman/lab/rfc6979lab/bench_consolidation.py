"""Benchmarks for the exact consolidation and ROBDD bucket backends."""
from __future__ import annotations

import time

from .bdd import solve_bdd_circuit, solve_bdd_cnf, verify_bdd_trace
from .consolidation import Circuit, cnf_factors, evaluate_relation, solve, solve_cnf, verify_trace


def _ripple_sum(c: Circuit, a: list[int], b: list[int]) -> list[int]:
    carry = c.const(False)
    out: list[int] = []
    for x, y in zip(a, b):
        xy = c.xor_(x, y)
        out.append(c.xor_(xy, carry))
        carry = c.or_(c.and_(x, y), c.and_(carry, xy))
    return out


def build_adder(nbits: int, target: int) -> Circuit:
    c = Circuit()
    a = [c.input() for _ in range(nbits)]
    b = [c.input() for _ in range(nbits)]
    sums = _ripple_sum(c, a, b)
    for i in range(nbits):
        c.assert_(sums[i] if ((target >> i) & 1) else -sums[i])
    return c


def build_parity(nbits: int) -> Circuit:
    c = Circuit()
    xs = [c.input() for _ in range(nbits)]
    acc = xs[0]
    for x in xs[1:]:
        acc = c.xor_(acc, x)
    c.assert_(acc)
    return c


def build_carry_chain(nbits: int, target: bool) -> Circuit:
    """A pure carry chain: carry out of a majority chain, final bit asserted."""
    c = Circuit()
    a = [c.input() for _ in range(nbits)]
    b = [c.input() for _ in range(nbits)]
    carry = c.const(False)
    for i in range(nbits):
        xy = c.xor_(a[i], b[i])
        carry = c.or_(c.and_(a[i], b[i]), c.and_(carry, xy))
    c.assert_(carry if target else -carry)
    return c


def build_arx_block(width: int = 8) -> Circuit:
    c = Circuit()
    a = [c.input() for _ in range(width)]
    b = [c.input() for _ in range(width)]
    sums = _ripple_sum(c, a, b)
    rotated = [sums[(i - 3) % width] for i in range(width)]
    out = [c.xor_(rotated[i], b[(i - 1) % width]) for i in range(width)]
    for i in range(width):
        c.assert_(out[i] if ((0xA5 >> i) & 1) else -out[i])
    return c


def benchmark_circuit(name: str, c: Circuit) -> tuple[bool, int, int, int, float, float]:
    t0 = time.perf_counter()
    table = solve(c.factors, nvars=c.nvars)
    t_table = time.perf_counter() - t0
    assert verify_trace(table.trace, c.factors)
    if table.sat:
        assert table.model is not None
        assert all(evaluate_relation(rel, table.model) for rel in c.factors)

    t0 = time.perf_counter()
    bdd = solve_bdd_circuit(c)
    t_bdd = time.perf_counter() - t0
    assert verify_bdd_trace(bdd.trace, c.factors)
    assert bdd.sat == table.sat
    if bdd.sat:
        assert bdd.model is not None
        assert all(evaluate_relation(rel, bdd.model) for rel in c.factors)

    print(
        f"{name:12s} nvars={c.nvars:4d} factors={len(c.factors):4d} "
        f"sat={str(table.sat):5s} table_width={table.width:3d} "
        f"table_cost={table.schedule_cost} table_time={t_table:8.4f}s "
        f"bdd_width={bdd.width:3d} bdd_nodes={bdd.node_count:6d} "
        f"bdd_cost={bdd.schedule_cost} bdd_time={t_bdd:8.4f}s"
    )
    return table.sat, table.width, bdd.width, bdd.node_count, t_table, t_bdd


def build_sha256_round1() -> tuple[int, list[list[int]]]:
    """A one-round SHA-256 preimage CNF (shared sha256_cnf encoder).

    The 16 message words are free variables and the 8 output words are pinned
    to the reference compression of a fixed block, so the instance is
    satisfiable with witness ``block``.  The BDD backend's model-extraction
    conjunction spans all internal gate variables and exhausts memory, so the
    row records ``bdd=oom`` and the table backend only.
    """
    from .sha256_cnf import CNF, IV, _compress_py, compress

    block = [(0x6A09E667 + 32 * i) & 0xFFFFFFFF for i in range(16)]
    h_lits = [[(x >> i) & 1 for i in range(32)] for x in IV]
    c = CNF()
    msg = [[c.var() for _ in range(32)] for _ in range(16)]
    out = compress(c, h_lits, msg, rounds=1)
    expected = _compress_py(IV, block, rounds=1)
    for wi, word in enumerate(out):
        for bi, lit in enumerate(word):
            want = (expected[wi] >> bi) & 1
            if lit in (0, 1):
                assert (lit == 1) == bool(want)
                continue
            c.add_clause([lit if want else -lit])
    return c.n, c.clauses


def benchmark_cnf(name: str, nvars: int, clauses: list[list[int]]) -> None:
    factors = cnf_factors(nvars, clauses)
    t0 = time.perf_counter()
    table = solve_cnf(nvars, clauses)
    t_table = time.perf_counter() - t0
    assert verify_trace(table.trace, factors)
    if table.sat:
        assert table.model is not None
        assert all(evaluate_relation(rel, table.model) for rel in factors)

    t0 = time.perf_counter()
    try:
        bdd = solve_bdd_cnf(nvars, clauses)
        t_bdd = time.perf_counter() - t0
        assert verify_bdd_trace(bdd.trace, factors)
        assert bdd.sat == table.sat
        bdd_desc = (
            f"bdd_width={bdd.width:3d} bdd_nodes={bdd.node_count:6d} "
            f"bdd_cost={bdd.schedule_cost} bdd_time={t_bdd:8.4f}s"
        )
    except (MemoryError, RecursionError):
        bdd_desc = "bdd_width= -- bdd_nodes=     -- bdd_cost= -- bdd_time=oom"

    print(
        f"{name:12s} nvars={nvars:4d} factors={len(factors):4d} "
        f"sat={str(table.sat):5s} table_width={table.width:3d} "
        f"table_cost={table.schedule_cost} table_time={t_table:8.4f}s "
        f"{bdd_desc}"
    )


def main() -> None:
    print("structured consolidation benchmarks")
    benchmark_circuit("adder4", build_adder(4, 3))
    benchmark_circuit("adder8", build_adder(8, 0x5A))
    benchmark_circuit("adder12", build_adder(12, 0xA5A5))
    benchmark_circuit("carry8", build_carry_chain(8, True))
    benchmark_circuit("parity8", build_parity(8))
    benchmark_circuit("parity16", build_parity(16))
    benchmark_circuit("parity24", build_parity(24))
    benchmark_circuit("arx4", build_arx_block(4))
    benchmark_circuit("arx8", build_arx_block(8))
    nvars, clauses = build_sha256_round1()
    benchmark_cnf("sha256r1", nvars, clauses)


if __name__ == "__main__":
    main()
