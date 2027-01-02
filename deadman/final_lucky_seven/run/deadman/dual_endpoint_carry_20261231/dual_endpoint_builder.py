"""Build the public RFC6979 circuit with symbolic d and nonce endpoints."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for path in (str(ROOT / "sword_of_origin"), str(ROOT / "lab")):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import streaming as S
from rfc6979lab import corpus, circuit as circuit_mod, sha256_cnf as sha_mod
from rfc6979lab.crypto import N


def build_dual_endpoint(rounds=64, factory_base=S.CountingCNF):
    """Share symbolic d across RFC6979 and ECDSA; expose 256 free nonce bits.

    The fresh nonce variables are constrained bit-for-bit to the computed
    RFC6979 output. They are not pinned to the planted nonce. The same d_lits
    objects are used in the nonce circuit and in the ECDSA right-hand side.
    """
    meta, public, _truth = corpus.make(
        seed=0, m=1, mask_bits=0, grind=False, low_s=True,
        core="rfc6979", rounds=rounds,
    )
    base_sha_cnf = sha_mod.CNF
    base_circuit_cnf = circuit_mod.CNF
    base_ch = sha_mod._ch
    base_maj = sha_mod._maj

    class CountingFactory(factory_base):
        pass

    sha_mod.CNF = CountingFactory
    circuit_mod.CNF = CountingFactory
    sha_mod._ch = lambda c, e, f, g: [c.MUX(e[i], f[i], g[i]) for i in range(32)]
    sha_mod._maj = lambda c, a, b, h: [c.MAJ(a[i], b[i], h[i]) for i in range(32)]
    try:
        c = CountingFactory()
        z, r, s = (circuit_mod.as_int(public[0][key]) for key in ("z", "r", "s"))
        z_bits = [(z >> (255 - j)) & 1 for j in range(256)]
        d_lits = [c.var() for _ in range(256)]
        shared_d_ids = tuple(d_lits)
        computed_out, _prev = sha_mod.nonce_cnf(
            c, d_lits, z_bits, rounds=rounds, core="rfc6979",
            index=0, return_prev=True, extra_bytes=None,
        )
        assert tuple(d_lits) == shared_d_ids

        # Each out byte contains eight MSB-first literals. Fresh variables are
        # explicit symbolic nonce endpoint bits, constrained exactly to output.
        computed_nonce_snapshot = tuple(
            tuple(int(lit) for lit in byte) for byte in computed_out
        )
        nonce_bytes = [[c.var() for _ in range(8)] for _ in range(32)]
        nonce_msb = [lit for byte in nonce_bytes for lit in byte]
        assert len(nonce_msb) == 256 and len(set(nonce_msb)) == 256
        alias_clause_start = c.clause_count
        for computed_byte, nonce_byte in zip(computed_out, nonce_bytes):
            assert len(computed_byte) == 8
            for computed_bit, nonce_bit in zip(computed_byte, nonce_byte):
                c.add_clause([c.notl(nonce_bit), computed_bit])
                c.add_clause([nonce_bit, c.notl(computed_bit)])
        alias_clause_end = c.clause_count

        k_eff, sign_lit, k_masked = circuit_mod.effective_nonce(
            c, nonce_bytes, mask_bits=0, mask_mode="truncate",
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
        assert tuple(reversed(d_lsb)) == shared_d_ids
        right = circuit_mod.add_w(c, qn, d_lsb + [0] * (width - 256))
        for a, b in zip(left, right):
            c.add_clause([c.notl(a), b])
            c.add_clause([a, c.notl(b)])
        return {
            "meta": meta,
            "z": z,
            "r": r,
            "s": s,
            "nvars": c.n,
            "clauses": getattr(c, "saved_clauses", []),
            "total_clauses": getattr(c, "clause_count", 0),
            "gates": list(getattr(c, "all_gates", ())) + list(getattr(c, "fa_gates", ())),
            "last_use": getattr(c, "last_use", None),
            "d_lits": d_lits,
            "d_lsb": d_lsb,
            "computed_nonce_bytes": computed_nonce_snapshot,
            "nonce_bytes": nonce_bytes,
            "nonce_msb": nonce_msb,
            "nonce_lsb": circuit_mod._bits_of_bytes_lsb(nonce_bytes),
            "k_eff_lits": list(k_eff),
            "sign_lit": sign_lit,
            "k_masked_lits": list(k_masked),
            "quotient_lits": list(quotient),
            "const_c": const_c,
            "const_e": const_e,
            "alias_clause_start": alias_clause_start,
            "alias_clause_end": alias_clause_end,
            "shared_d_identity_checked": True,
            "symbolic_d_bits": 256,
            "symbolic_nonce_bits": 256,
            "planted_d_pinned_in_cnf": False,
            "planted_nonce_pinned_in_cnf": False,
        }
    finally:
        sha_mod.CNF = base_sha_cnf
        circuit_mod.CNF = base_circuit_cnf
        sha_mod._ch = base_ch
        sha_mod._maj = base_maj
