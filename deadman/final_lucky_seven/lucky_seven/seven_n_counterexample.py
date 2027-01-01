"""Deliberate exact-3CNF counterexamples to the total-<=7N invariant.

Construction: a linear 3-uniform hypergraph on N variables with G = 7N/4
gates.  Each gate {a,b,c} enforces an XOR relation by its four exact-3
falsifying clauses, giving exactly 4G = 7N clauses.  Gates share at most
one variable, so there are no units/pure literals, the centered-block 2SAT
test is satisfiable on both sides, and RUP/width-3 cleanup of the initial
formula removes nothing.  For every variable the first exact elimination
plus full cleanup still has more than 7N clauses.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

from itertools import combinations, product
import json
from pathlib import Path
import random

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucky_seven as ls


def build_linear_hypergraph(n, gates, rng, tries=200000):
    for _ in range(20):
        edges = []
        used_pairs = set()
        remaining = [0] * (n + 1)
        base = gates * 3 // n
        extra = gates * 3 - base * n
        for var in range(1, n + 1):
            remaining[var] = base + (1 if var <= extra else 0)
        steps = 0
        while sum(remaining) > 0 and steps < tries:
            steps += 1
            candidates = [v for v in range(1, n + 1) if remaining[v] > 0]
            rng.shuffle(candidates)
            placed = False
            for a in candidates[:min(len(candidates), 8)]:
                others = [v for v in range(1, n + 1) if v != a and remaining[v] > 0]
                rng.shuffle(others)
                for i in range(min(len(others), 10)):
                    b = others[i]
                    if (min(a, b), max(a, b)) in used_pairs:
                        continue
                    for j in range(i + 1, min(len(others), 12)):
                        c = others[j]
                        if (min(a, c), max(a, c)) in used_pairs:
                            continue
                        if (min(b, c), max(b, c)) in used_pairs:
                            continue
                        edge = tuple(sorted((a, b, c)))
                        edges.append(edge)
                        for u in edge:
                            remaining[u] -= 1
                        for u, v in combinations(edge, 2):
                            used_pairs.add((u, v))
                        placed = True
                        break
                    if placed:
                        break
                if placed:
                    break
            if not placed:
                break
        if sum(remaining) == 0 and len(edges) == gates:
            return edges
    raise AssertionError("could not build linear hypergraph")


def xor3_clauses(a, b, c, parity):
    result = []
    for bits in product((0, 1), repeat=3):
        if (bits[0] ^ bits[1] ^ bits[2]) != parity:
            result.append(
                tuple(var if bit == 0 else -var for var, bit in zip((a, b, c), bits))
            )
    return result


def build_counterexample(n):
    assert n % 4 == 0
    gates = 7 * n // 4
    rng = random.Random(1000 + n)
    edges = build_linear_hypergraph(n, gates, rng)
    clauses = []
    for a, b, c in edges:
        clauses.extend(xor3_clauses(a, b, c, rng.randint(0, 1)))
    return tuple(clauses), edges


def analyze(n):
    clauses, edges = build_counterexample(n)
    assert len(clauses) == 7 * n
    assert all(len(clause) == 3 for clause in clauses)
    pairs = set()
    for edge in edges:
        for pair in combinations(sorted(edge), 2):
            assert pair not in pairs
            pairs.add(pair)
    assert not any(len(clause) == 1 for clause in clauses)
    positive = {v: 0 for v in range(1, n + 1)}
    negative = {v: 0 for v in range(1, n + 1)}
    for clause in clauses:
        for lit in clause:
            if lit > 0:
                positive[lit] += 1
            else:
                negative[-lit] += 1
    assert all(positive[v] > 0 and negative[v] > 0 for v in range(1, n + 1))
    block_both_sat = True
    for var in range(1, n + 1):
        false_side, true_side = ls.centered_block_sides(
            ls.incident_block(clauses, var), var
        )
        if not (false_side and true_side):
            block_both_sat = False
    assert block_both_sat
    initial_rup, rup_removed = ls.rup_reduce(clauses)
    initial_combined, combined_removed = ls.combined_reduce(clauses, 20000, 3)
    assert len(initial_rup) == 7 * n
    assert len(initial_combined) == 7 * n
    assert not rup_removed and not combined_removed

    rows = {}
    for target in range(1, n + 1):
        raw = ls.eliminate(clauses, target)
        rup, rup_removed_target = ls.rup_reduce(raw.after)
        combined, combined_certs = ls.combined_reduce(raw.after, 20000, 3)
        rows[target] = {
            "raw_total": len(raw.after),
            "rup_total": len(rup),
            "combined_total": len(combined),
            "rup_removed": len(rup_removed_target),
            "combined_removed": len(combined_certs),
            "occurrences": raw.positive + raw.negative,
            "new_after_combined": len(set(combined) - set(clauses)),
        }
    minimum = min(row["combined_total"] for row in rows.values())
    minimum_rup = min(row["rup_total"] for row in rows.values())
    best_targets = [
        target for target, row in rows.items() if row["combined_total"] == minimum
    ]
    return {
        "n": n,
        "clauses": len(clauses),
        "limit_7N": 7 * n,
        "linear": True,
        "units": 0,
        "pure_literals": 0,
        "block_both_sat": block_both_sat,
        "initial_rup_total": len(initial_rup),
        "initial_combined_total": len(initial_combined),
        "minimum_rup_total": minimum_rup,
        "minimum_combined_total": minimum,
        "best_targets": best_targets,
        "all_targets_exceed_7N": all(row["combined_total"] > 7 * n for row in rows.values()),
        "all_rup_exceed_7N": all(row["rup_total"] > 7 * n for row in rows.values()),
        "min_target_row": rows[best_targets[0]],
        "rows": rows,
    }


def main():
    output = {"family": "linear XOR3 exact-3CNF with 4G = 7N clauses", "cases": []}
    for n in (28, 32):
        print(f"analyzing N={n} ...", flush=True)
        case = analyze(n)
        output["cases"].append(case)
        print(
            f"N={n}: m={case['clauses']}, limit={case['limit_7N']}, "
            f"initial combined={case['initial_combined_total']}, "
            f"min RUP total={case['minimum_rup_total']}, "
            f"min combined total={case['minimum_combined_total']}, "
            f"all exceed={case['all_targets_exceed_7N']}",
            flush=True,
        )
        assert case["all_targets_exceed_7N"]
    destination = Path(__file__).with_name("seven_n_counterexample_results.json")
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"wrote {destination.name}")


if __name__ == "__main__":
    main()
