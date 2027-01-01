"""Measure the exact full-round CNF size without retaining clauses or gates."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab")):
    sys.path.insert(0, str(path))

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.crypto import N


class SizeOnlyCNF(S.MinimalGates, S.CNF):
    """Same gate/variable topology, but discard every emitted clause."""

    def __init__(self):
        self.n = 1
        self.clauses = []
        self.clause_count = 0
        self.literal_count = 0

    def var(self):
        self.n += 1
        return self.n

    def _emit(self, clause):
        self.clause_count += 1
        self.literal_count += len(clause)

    def add_clause(self, lits):
        seen = set()
        out = []
        for literal in lits:
            if literal == 1:
                return
            if literal == 0:
                continue
            literal = int(literal)
            if -literal in seen:
                return
            if literal not in seen:
                seen.add(literal)
                out.append(literal)
        if not out:
            u = self.var()
            self._emit([u])
            self._emit([-u])
            return
        self._emit(out)


def main():
    started = time.perf_counter()
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=64,
    )
    base_sha_cnf = sha_mod.CNF
    base_circuit_cnf = circuit_mod.CNF
    base_ch = sha_mod._ch
    base_maj = sha_mod._maj
    sha_mod.CNF = SizeOnlyCNF
    circuit_mod.CNF = SizeOnlyCNF
    sha_mod._ch = lambda c, e, f, g: [c.MUX(e[i], f[i], g[i]) for i in range(32)]
    sha_mod._maj = lambda c, a, b, h: [c.MAJ(a[i], b[i], h[i]) for i in range(32)]
    try:
        c = SizeOnlyCNF()
        z, r, s = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        d_lits = [c.var() for _ in range(256)]
        out, _prev = sha_mod.nonce_cnf(
            c, d_lits, z_bits, rounds=64, core="rfc6979",
            index=0, return_prev=True, extra_bytes=None,
        )
        k_eff, _sign, _k_m = circuit_mod.effective_nonce(
            c, out, mask_bits=0, mask_mode="truncate",
        )
        r_inv = pow(r, -1, N)
        const_c = s * r_inv % N
        const_e = -z * r_inv % N
        width = 515
        left = circuit_mod.mul_const(c, k_eff, const_c, width)
        left = circuit_mod.add_w(c, left, circuit_mod.const_word_lsb(const_e, width))
        quotient = [c.var() for _ in range(257)]
        qn = circuit_mod.mul_const(c, quotient, N, width)
        d_lsb = list(reversed(d_lits))
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
    finally:
        sha_mod.CNF = base_sha_cnf
        circuit_mod.CNF = base_circuit_cnf
        sha_mod._ch = base_ch
        sha_mod._maj = base_maj

    # This is deliberately only a rough lower-bound-style storage indicator.
    # It excludes integer objects, gate metadata, solver indices, hash tables,
    # residual state, and Python allocator overhead.
    tuple_base = sys.getsizeof(())
    minimal_clause_containers = (
        c.clause_count * (tuple_base + 8) + c.literal_count * 8
    )
    output = {
        "rounds": 64,
        "nvars": c.n,
        "clauses": c.clause_count,
        "literal_occurrences": c.literal_count,
        "size_only_build_seconds": time.perf_counter() - started,
        "clauses_materialized": False,
        "gates_materialized": False,
        "rough_minimal_clause_container_bytes": minimal_clause_containers,
        "rough_minimal_clause_container_gib": minimal_clause_containers / (1 << 30),
        "storage_estimate_excludes": [
            "literal integer objects",
            "gate metadata",
            "solver occurrence indices",
            "residual clauses and hash tables",
            "allocator overhead",
        ],
    }
    destination = HERE / "full_round_cnf_size.json"
    destination.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps(output, indent=2), flush=True)
    print(f"wrote {destination.name}", flush=True)


if __name__ == "__main__":
    main()
