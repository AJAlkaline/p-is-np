"""Benchmarks for the exact consolidation and ROBDD bucket backends."""
from __future__ import annotations

import time

from .bdd import solve_bdd_circuit, verify_bdd_trace
from .consolidation import Circuit, evaluate_relation, solve, verify_trace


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


def main() -> None:
    print("structured consolidation benchmarks")
    benchmark_circuit("adder4", build_adder(4, 3))
    benchmark_circuit("adder8", build_adder(8, 0x5A))
    benchmark_circuit("parity8", build_parity(8))
    benchmark_circuit("parity16", build_parity(16))
    benchmark_circuit("arx8", build_arx_block(8))


if __name__ == "__main__":
    main()
