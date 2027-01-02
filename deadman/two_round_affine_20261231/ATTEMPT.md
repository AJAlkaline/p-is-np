# Two-round W[1] dependency and affine recovery

Date: 2026-12-31

## Result

**Adding the second round does not enlarge the secret search space in this
reduced RFC6979 construction.** `W[1]` introduces four additional public message
bytes, `z[3]` through `z[6]`, but no additional private-key byte. The exact
secret dependency remains only `d[31]`, so the search space remains `2^8 = 256`
candidates.

The public recovery experiment enumerated those candidates, tried both low-S
nonce signs, performed exact affine division for each, and found exactly one
candidate accepted by public `Q` and `r`. It recovered the planted key without
using planted data during recovery.

An independent checker then built the original unfolded two-round CNF and
verified a complete recovered witness:

```text
status                              RECOVERED_AND_VERIFIED
secret search bits                               8
secret candidates                              256
affine divisions performed                     512
accepted candidates                              1
original CNF variables                      133,985
original CNF clauses                        748,235
unsatisfied original clauses                      0
functional gates evaluated                  133,470
nonce and effective-nonce match                true
integer arithmetic identity                    true
public Q and signature r checks                true
planted d match, scored afterward              true
```

This is structure-specific public recovery and witness verification. It is not
a general two-round CNF solver, a full-round secp256k1 attack, or a
polynomial-time SAT result.

## Recovered values

```text
d = 0x57800ad7f55f18285b3b2f241f173a5c17eb39527fe3bffe89ffe640bde008eb
k_eff = 0x3bd05339e2b92b6fe0f1d79831bceabe26d8703fe0f31c0421c1fe97ef6785bf
nonce = 0xc42facc61d46d4901f0e2867ce43154093d66ca6ce5584379e105ff4e0cebb82
q = 0x0aa4bff8b7bb035a35a7614998bb34bed3feef816ac0278996f24eeb50465819
```

Here `k_eff = -nonce mod N`, so the accepted candidate uses the low-S sign flip.
The checker explicitly seeded that sign choice and confirmed the effective nonce
computed by the CNF.

The dependency and recovery driver took 8.3989 seconds, including projection
tests, all candidates, 512 divisions, and public elliptic-curve gates. The
independent CNF verification took 5.6302 seconds internally, including 4.5325
seconds to rebuild the circuit. These are observations for this instance, not
asymptotic bounds.

## Exact W[1] dependency analysis

### Two rounds read only W[0] and W[1]

For `rounds=2`, the truncated SHA-256 compression executes round indices `t=0`
and `t=1`. Those rounds read `W[0]` and `W[1]`; no message-schedule expansion is
performed below round 16. Therefore no current-block word beyond `W[1]` can
introduce a new direct input dependency.

Dependencies from earlier blocks can persist in the chaining state, but each
new block adds only its first eight bytes to the two-round dataflow.

### The sensitive RFC6979 block gains public bytes only

For

```text
K1 = HMAC(K0, V0 || 0x00 || d32 || z32),
```

the padded inner message has three blocks. Their two-round inputs are:

| Block | W[0] | W[1] | Secret content |
|---|---|---|---|
| 0 | inner key-pad bytes 0:4 | inner key-pad bytes 4:8 | none |
| 1 | `V0[0:4]` | `V0[4:8]` | none |
| 2 | `d[31] || z[0:3]` | `z[3:7]` | `d[31]` only |

The other private-key bytes are in block 1's `W[8]` through `W[15]`, beginning
with `W[8] = 0x00 || d[0] || d[1] || d[2]`. Those words are first read at round
index 8, meaning **nine executed rounds**, and are invisible to this two-round
instance.

The outer HMAC now reads the first eight key bytes and the first eight bytes of
the inner digest rather than only the first four. The later RFC6979 HMACs
similarly propagate wider chaining/digest dependencies, but the only external
secret input remains the same block-boundary byte `d[31]`. The second HMAC seed
sees the same sensitive words, and the output HMACs introduce no new seed block.

Thus the exact canonical projection for this implementation is

```text
nonce2(d,z) = nonce2(d & 0xff, z & (0xffffffffffffff << 200)).
```

The message mask retains the first seven bytes of `z`. Compared with one round,
the public dependency grew by four bytes; the private dependency did not grow.

The layout indicates that round 9 is the next important private-dependency
boundary, but rounds 3 through 9 were not run in this experiment and no result
for them is claimed here.

## Public recovery procedure

For each candidate final private-key byte `b` in `0..255`:

1. Compute the two-round nonce from the canonical candidate
   `(d0,z0) = (b, z & Z_TOP7_MASK)` using the existing pure public reference.
2. Reduce the nonce modulo `N` and try both effective nonce signs required by
   low-S normalization.
3. Form the public affine relation

   ```text
   L = q*N + d,    0 <= d < N,
   L = (c*k_eff + e) mod 2^515,
   c = s*r^-1 mod N,
   e = -z*r^-1 mod N.
   ```

4. Reuse `AffineDivisionConstraint` from the word-level Sword implementation to
   derive `q` and `d` by exact 32-bit-limb long division.
5. Accept only if `d*G == Q` and `x(k_eff*G) mod N == r`.

All 256 candidate secret bytes produced distinct nonces, so this is not a
constant-output artifact. Exactly one of the 512 sign-specific affine candidates
passed both public gates.

No planted private key, nonce, truth row, or satisfying assignment was supplied
to the recovery loop. `Q` is an external public acceptance gate, not compiled
into the CNF. The planted key was read only after recovery for scoring.

## Tests performed

`probe_two_round.py` passed:

- 200 deterministic random comparisons between full inputs and their canonical
  `(d & 0xff, z_top7)` representatives;
- 31 individual flips covering every private-key byte except `d[31]`, with no
  nonce change;
- 25 individual flips covering every message byte except `z[0:7]`, with no nonce
  change;
- individual flips of each newly read `W[1]` message byte `z[3]`, `z[4]`, `z[5]`,
  and `z[6]`, all of which changed the nonce in the test instance;
- enumeration of all 256 secret-byte values, yielding 256 distinct nonces;
- unique public recovery and exact division/domain checks.

The random and flip tests corroborate the executable reference. The block-word
layout above supplies the structural reason for the projection.

## Original two-round CNF witness verification

`verify_two_round_cnf.py` independently rebuilt the symbolic RFC6979 circuit at
`rounds=2`, including the low-S effective-nonce selector and affine ECDSA tail.
It seeded recovered `d`, quotient `q`, and the recovered public sign choice, then
evaluated every functional gate in creation order.

Results:

```text
variables                                133,985
clauses                                  748,235
bad clauses                                    0
gates evaluated                        133,470
nonce match                               true
effective nonce match                     true
arithmetic identity match                 true
Q match                                   true
signature r match                         true
planted d match, scored afterward         true
```

This proves that the recovered values satisfy the original two-round encoding,
not merely a detached modular equation. It does not show that the general
reverse-residual solver would discover this witness without the structural
projection.

## Reproduction and files

From the workspace root:

```bash
python -B two_round_affine_20261231/probe_two_round.py
python -B two_round_affine_20261231/verify_two_round_cnf.py
```

Machine-readable results:

- `two_round_recovery.json`: projection tests, search-space measurements,
  recovered values, and public gates;
- `two_round_cnf_verification.json`: original unfolded-CNF witness verification.

Implementation files:

- `probe_two_round.py`: dependency tests and public recovery;
- `verify_two_round_cnf.py`: full two-round circuit construction and witness
  checking.

No previous source or report was edited. The experiment imports the existing
`AffineDivisionConstraint` without modifying the earlier Sword implementations.

## Limitations

1. **The secret enumeration is still explicit.** The method performs 256 nonce
   computations and 512 affine divisions; it has not eliminated the remaining
   eight secret bits algebraically.
2. **Only two rounds were tested.** The layout predicts further dependency
   transitions, including new private bytes at round 9, but those cases require
   separate execution and verification.
3. **The projection is specific to this lab construction.** RFC6979 seed layout,
   HMAC block lengths, truncated rounds, no mask/grind, and low-S handling are
   all part of the analysis.
4. **The driver supplies the structural reduction.** It does not discover such
   projections automatically in arbitrary CNFs.
5. **General Sword complexity is unchanged.** No residual-width, elimination,
   branch-count, or polynomial-runtime bound follows.
6. **Witness checking is not general solving.** The full-CNF result validates
   the recovered assignment but does not establish a general solver's ability
   to find it.
7. **No P=NP or general secp256k1 consequence follows.** The result exploits
   reduced-round block-alignment artifacts that disappear as more message words
   become active.

The next informative experiment is a rounds 3-through-9 dependency sweep. It
would test how long the 8-bit secret search survives and measure the exact jump
when `W[8]` first introduces `d[0]`, `d[1]`, and `d[2]`.
