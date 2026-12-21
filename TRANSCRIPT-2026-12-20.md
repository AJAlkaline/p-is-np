# Session notes — 2026-12-20

*Working summary of the 2026-12-20 session; committed for provenance. Claims are
labelled as measured / derived / conjectured / external-unverified.*

## Heartbeat / switch

- Checked with `deadman/watchdog.py status` (read-only; watchdog unchanged).
- Pushed annotated tag `heartbeat-20261220T1358Z` at `2026-12-20T13:58:06Z`
  (`alive`, `hold_until: -`). Only this tag was pushed; no branch was pushed.
- Bundle now: 8 heartbeats; last `heartbeat-20261220T1358Z`; effective deadline
  `2026-12-24T13:58:06Z`; next beat due by `2026-12-23T01:58:06Z`; fail mode
  open; `fired=-`. `watchdog.py selftest`: 8/8 passed.

## External claims (unverified)

- **OpenAI, 2026-12-19**, *On the Birch and Swinnerton-Dyer Conjecture for
  elliptic curves over Q* (896 pp): claims the rank equality
  `rank E(Q) = ord_{s=1} L(E,s)` for every elliptic curve over Q. Attributed to
  OpenAI (not Anthropic). AI-generated, Lean formalisation claimed, not yet
  independently verified. Technically about elliptic curves over Q (global BSD),
  not about secp256k1 over `F_p`, the lab’s ECDSA/DRBG problem, or P vs NP;
  relevant as AI-math provenance/verification context, not as a local input.
- **Kaiyi Zhang (Tsinghua), 2026-12-16**, *Elliptic Curve Discrete Logarithms in
  L[1/2] Time* (`github.com/kzoacn/math/.../Elliptic-Curve-Discrete-Logarithms-in-L-half-Time-December-16-2026`,
  37 pp). OpenAI Codex involved; “primarily AI-generated; no part has been both
  checked and understood by a human”. Claims deterministic classical
  subexponential ECDLP for smooth elliptic curves over explicitly presented
  finite fields: Theorem 1.1 `L_q[1/2, c]` with earlier complete Lean machine;
  Theorem 1.2 `L_q[1/2, √12]` with proof in §§3–10 + App. A and only partial
  Lean checks; checks are not a working implementation; all bounds asymptotic.
  Directly relevant to the asymptotic ECDLP baseline, not a concrete secp256k1
  break at 256 bits (with the explicit √12 constant L[1/2] is not better than
  Pollard until much larger sizes). Status: external-unverified preprint.
- Scope note: E6 (“nothing avoiding ECDLP does better”) should be read as
  oracle/scan/black-box class search; E7 is a purpose-built-CNF exception.
  As written the two cannot both be literally universal.

## ECDSA algebra / small structures (derived)

- `Q = d·G` is scalar multiplication in additive `E(F_p) ≅ Z/N`; “Q/G” is
  `log_G Q` (ECDLP), not field division. Field inverses implement the chord
  tangent group law, not the scalar coefficient.
- `d` and `d + N` (when representable in 32 bytes; fraction `~2^-127.7`) give the
  same class `[d]_N` and the same Q/ECDSA behaviour; a raw-byte DRBG may use a
  different representative.
- Low-S sign flip gives the mirror pair for one signature
  `(r,s,z)`: `(d, k_eff)` and `(d* = −d − 2z/r, −k_eff)`, `d*` a different public
  point `Q*`. Same signature verifies under `Q` and `Q*`; a fixed `Q` selects
  `d`; `d*` is per-message. With m>=2 rows the mirror twins differ and the
  common key is unique. In the SAT/scanner encoder this is one sign selector per
  row; not a second independent equation.
- `Q` constraint + ECDSA row collapses to `[k_eff]·G = s⁻¹(zG + rQ) = R`, a known
  point. `Q` is an injective global commitment, not bit-separable constraints on
  d; no prime-order subgroup quotient gives `d mod 2^k` (N prime, p ≠ N).
- p = 2^256 − 2^32 − 977 is prime; 977 is not a factor but a Solinas
  pseudo-Mersenne offset giving fast reduction. p ≡ 3 mod 4 (cheap sqrt), p ≡ 1
  mod 3 (CM cube root, GLV λ); j=0, CM by Z[ω]. `t = p+1−N` is ~128-bit; p and
  N are norms π/π−1 in the Eisenstein lattice with |N−p| small. No known attack;
  GLV is a constant-factor speedup, not an exponent change.
- Double-and-add inversion: `2⁻¹ mod N` is unique (N odd), but each bit b gives
  two predecessors `2⁻¹(R − bG)`; for k≤255 the states are distinct (range <N);
  only at depth 256 do ~1 (rarely 2) leaves hit O. Reverse tree is dead-branch
  exponential; meet-in-the-middle gives ~2^128.
- CRT: N is prime, so no CRT decomposition of the scalar ring. Modulo
  distributes over scalar addition/multiplication but point multiplication is a
  nonlinear rational map; `x(dG)·x(G)⁻¹` is not d (B10 avalanche).
- Pairings (Weil/Tate, MOV/Frey–Rück): need the second independent N-torsion
  axis over `F_{p^k}`, `k = ord_N(p)`; for secp256k1 k is huge (not a
  pairing-friendly curve), so F_{p^k} is unrepresentable; the pairing maps
  `Q=dG` to `g^d` in a prime-order `μ_N` — a re-encoding of the same cyclic
  group, not a quotient/partial coordinate. Not an attack.
- Complex uniformization `E(C) ≅ C/Λ`: `℘` is transcendental; reduction mod p is
  not a map C/Λ→E(F_p); no ring hom F_p→C; number-field/p-adic lifts are not
  canonical/linear. p-adic formal log is additive only on E_1; order-N torsion
  is prime-to-p and does not live in E_1 unless anomalous `N=p` (secp is not).
  CM gives an explicit `Z[ω]/N` eigenspace model, but inverting the reduced
  Abel–Jacobi/Lattès map to get the torsion parameter is the ECDLP. “Winding
  count” does not survive reduction.
- Bit-projection classes (visible bytes from SHA read cutoff) are functions of
  canonical bit encoding, not group quotients (N prime has no nontrivial
  subgroups). They matter only because the nonce map K_r factors through them;
  one signature then recovers d by the affine field division.

## Residual / SAT / P-vs-NP discussion (conclusions)

- A forward Boolean circuit is already triangular in topological order
  (Tseitin/Cook–Levin). Forward triangularity is just evaluability of the
  verifier; solving V(x,d)=1 is circuit inversion.
- For a cut, the exact sufficient summary is the residual relation
  `R_C(b) = ∃ internal w : local_constraints(b,w)`; a single SAT/UNSAT bit is
  complete only for a closed component (boundary empty) or a universal relation.
  For open components, SAT is `∃b R_C(b)`, not universal `R_C = 2^B`.
- `AND` is deterministic forward, multi-valued backward (`z=0` has 3 preimages);
  equality/negation/XOR fragments collapse (union-find/parity, Gaussian
  elimination) to one free bit per component modulo polarity; `AND`/OR/MAJ
  create genuine multi-input relations. Boolean CNF/ANF circuits are exact
  quadratic systems over GF(2) (Tseitin); MQ over GF(2) is NP-complete: exact
  low degree (2) is not low rank/width. Solving cost is controlled by elimination
  width / treewidth / cut-rank, not by forward triangularity.
- A unique solution (singleton `{d}`) is information-theoretic, not algorithmic:
  local partial branches can be globally dead; deadness requires the extension
  predicate `E(p)`, which is the NP search. Unique-SAT/random permutations and
  one-way permutations are the countermodel; every bit of d matters yet no cheap
  local check. `Q=dG` is injective but maximally mixing (zero slack/redundancy).
- The constructive objective (“aggressive consolidation”): canonical residual
  relations; hash-consing/complement edges; equality/parity/XOR merge; constant
  and dead-code propagation; existential elimination of private variables;
  cache/BDD/AIG/e-graph sharing; symmetry quotient; conflict clauses as sound
  partial summaries. If a polynomial-width elimination order exists for the
  SHA/HMAC+ECDSA verifier, it yields a polynomial solver (E1). For ciphers,
  expected width grows; that width is the open P-vs-NP content. Under P=NP there
  is a poly-time algorithm/E(p); current evidence does not establish it.
- GF(2) lift is exact and universally valid, but transforms high degree into a
  quadratic system with auxiliary variables; contraction rank can still be
  exponential. Complex roots/phases = Fourier characters; exact primitive N-th
  roots over Q have degree N−1 (~2^256), so complex arithmetic is not a compact
  exact representation of Z/N; one complex number is a 2-real counterfactual,
  and OR is not idempotent in C. GF(2)/AIG/BDD with sharing is the natural exact
  canonical-consolidation basis.

## Code changes in this session

- `deadman/lab/rfc6979lab/circuit.py`: `_solver_dir()` searches for
  `deadman/solver` (env `RFC6979_SOLVER_DIR` override) instead of the broken
  `deadman/lab/workspace_backup/...` path; `solve_jacsat` / `solve_unified`
  smoke-tested.
- `deadman/lab/rfc6979lab/scanner.py` (new, experimental): purpose-built
  class-fixed-point CNF. Computes `k_i = DRBG(embed(v),z_i)` from shared b-bit
  class literals, maps through constant arithmetic `d_i = (s_i r_i^{-1}) k_eff +
  (−z_i r_i^{-1}) mod N` using shared class projection and `d<N`, equality of
  d_i across rows (m≥2). Eliminates the free 256-bit d vector and the old
  524-bit 3-multiplier tail. At r=8/core=rfc6979/m=1: 1,275,382 vars /
  4,532,462 clauses, build 8.4 s (old harness: 1,653,279 / 5,871,754, 12.1 s).
  m=2: 2,553,588 / 9,075,483, 18.3 s. 100-conflict pilot = CAP (2.58 s); no
  solved-lane claim yet — E7 measurement/frontier is the open task.
- `e2e_derive_tx.py` (repo root, copied from working root; path resolver updated
  for in-repo layout): corpus -> mask -> scan/SAT d -> verify dG==Q and rows ->
  arbitrary false-digest signs -> P2PKH/P2WPKH raw tx (P2PKH legacy SIGHASH_ALL
  and native P2WPKH BIP143; strict DER, low-S, compressed pubkey, optional
  broadcast). Verified on read-truncated smoke8 with unseeded 256-class scan:
  class 0xeb tried 236, dG==Q PASS, 2/2 rows, arbitrary signing PASS, both demo
  tx types built (dummy prevout, not mainnet-spendable).
- `deadman/MANIFEST.sha256`: refreshed for the `circuit.py` change and new
  `scanner.py` (47-original plus scanner; all other bundle hashes unchanged).
- Reverted earlier local drift in `derive.py` (probe seed restored to
  `0x9E3779B97F4A7C15`) and `hybrid_decisions.jsonl` (exploratory rounds=64 rows
  removed) so the deadman manifest is green before these changes.
- Restored all 67 tracked scripts/files that were missing from the backup working
  tree (root solver lineage, `synthetictest/` archive, README, `.github`, etc.).
