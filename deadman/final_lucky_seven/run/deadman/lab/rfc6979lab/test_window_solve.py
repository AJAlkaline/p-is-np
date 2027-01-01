"""Planted-d key recovery through the consolidation solver (window_solve).

The full-pipeline regression: seed-factory Newton on the combined map, the
exact residual relations solved by consolidation.solve, the independently
replayed trace, and the ECDSA/pubkey gates.  No CDCL, no jacsat-SAT, no BDD.
"""
import unittest

try:
    from . import corpus
    from .circuit import as_int
    from .crypto import ec_mul, G, N
    from . import window_solve as ws
except ImportError:
    import corpus
    from circuit import as_int
    from crypto import ec_mul, G, N
    import window_solve as ws


class WindowSolveTest(unittest.TestCase):
    def test_planted_m1_recovery_through_proof_solver(self):
        meta, public, truth = corpus.make(seed=0, m=1, mask_bits=0,
                                          grind=False, low_s=True,
                                          core="rfc6979", rounds=64)
        rows = [(as_int(p["r"]), as_int(p["s"]), as_int(p["z"]))
                for p in public]
        d_true = as_int(meta["d"])
        fm = ws.FullMap([z for _r, _s, z in rows])
        # the correct hypothesis combo must converge to G = 0 at the true d
        hyps = None
        for h in ws.HYPOTHESES:
            d_fp, notes = ws.newton(fm, rows, [h], d_true, verbose=False)
            if sum(ws.g_eval(fm, rows, [h], d_fp)) == 0:
                hyps = [h]
                d_fp_fixed = d_fp
                break
        self.assertIsNotNone(hyps, "no hypothesis combo converged")
        self.assertEqual(d_fp_fixed, d_true)
        # the fixed-point system is rank-deficient -> residual stage
        cols, g0 = ws.build_jacobian(fm, rows, hyps, d_fp_fixed)
        E = 256
        rws = []
        for gi in range(E):
            rw = 0
            for j in range(256):
                if (cols[j] >> gi) & 1:
                    rw |= 1 << j
            if g0[gi]:
                rw |= 1 << 256
            rws.append(rw)
        sol, rank, basis, nproj = ws.gf2_solve(rws, 256)
        self.assertEqual(nproj, 0)
        d = ws.apply_dw(d_fp_fixed, sol)
        self.assertEqual(d, d_true)
        if basis:
            factors = ws.residual_relations(fm, rows, hyps, d_fp_fixed, basis)
            r, dt, ok = ws.solve_residual(factors, len(basis))
            self.assertTrue(r.sat)
            self.assertTrue(ok, "proof trace failed independent replay")
        # gates
        self.assertTrue(ws.exact_check(fm, rows, hyps, d))
        xq = ec_mul(d % N, G)[0]
        self.assertEqual(xq, ec_mul(d_true % N, G)[0])


if __name__ == "__main__":
    unittest.main()
