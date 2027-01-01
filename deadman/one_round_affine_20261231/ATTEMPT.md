# One-round affine reduction and recovery

Date: 2026-12-31

## Bottom line

**An analogous word-level affine reduction does survive the one-round
construction, but only after enumerating one secret byte.** The nonce is no
longer input-independent. For the exact reduced-round RFC6979 block layout in
this lab, however, its only secret dependence is the final byte of `d`; its only
message dependence is the first three bytes of public `z`.

The experiment enumerated all 256 possible final bytes, computed each public
nonce candidate, reused the exact affine division from the zero-round word-level
front end for both low-S nonce signs, and applied the public `Q` and `r` gates.
Exactly one candidate was accepted. It recovered the planted key without
supplying the planted key or witness to the recovery procedure.

A separate checker then rebuilt the original unfolded one-round CNF and verified
a complete witness derived from those recovered values:

```text
status                              RECOVERED_AND_VERIFIED
accepted candidates                              1 / 256
affine divisions performed                         512
original CNF variables                          111,505
original CNF clauses                            606,368
unsatisfied original clauses                          0
functional gates evaluated                    110,990
nonce and effective-nonce match                  true
integer arithmetic identity                      true
public Q and signature r checks                  true
planted d match, scored afterward                true
```

This is a successful **structure-specific public recovery plus CNF witness
verification**. It is not a claim that the general reverse-residual solver
solved the one-round CNF, and it is not a full-round secp256k1 attack or a
polynomial-time SAT result.

## Recovered values

```text
d = 0x57800ad7f55f18285b3b2f241f173a5c17eb39527fe3bffe89ffe640bde008eb
k_eff = 0x4909c9b863a016ed1d4836e3d9958aa3918ba2e0ae060379a69cfd4235ede8fb
q = 0x0d57c68a518503d29ba23b5909cbd540a4e92a9bc18fd8726667d9358b6b62cd
```

The accepted candidate's final secret byte was `0xeb`, which is also the final
byte of recovered `d`. The reported nonce equals `k_eff` for this accepted
low-S case.

The dependency and recovery driver took 10.2723 seconds in total, including its
projection tests, all 256 nonce computations, 512 exact divisions, and public
elliptic-curve gates. The independent CNF checker took 3.2461 seconds internally,
including 2.3972 seconds to rebuild the circuit. These are measured runtimes for
this instance, not asymptotic claims.

## Why one round leaves only one secret byte

### A truncated compression reads only `W[0]`

In `sha256_cnf.py`, the message schedule starts with the 16 block words. With
`rounds=1`, the round function reads `W[0]` and no other message word. If the
incoming chaining state is `(a,b,c,d,e,f,g,h) = H`, define the usual first-round
values

```text
T1 = h + Sigma1(e) + Ch(e,f,g) + K[0] + W[0]
T2 = Sigma0(a) + Maj(a,b,c)
```

with arithmetic modulo `2^32`. After the round and feed-forward, the output is

```text
H'[0] = H[0] + T1 + T2
H'[1] = 2*H[1]
H'[2] = 2*H[2]
H'[3] = 2*H[3]
H'[4] = H[4] + H[3] + T1
H'[5] = 2*H[5]
H'[6] = 2*H[6]
H'[7] = 2*H[7]
```

Thus a block can introduce new message dependence only through its first
32-bit word. Dependencies from earlier blocks can remain in the chaining state,
but `W[1]` through `W[15]` of the current block are never read.

### The sensitive block word crosses the `d || z` boundary

For the first RFC6979 HMAC,

```text
K1 = HMAC(K0, V0 || 0x00 || d32 || z32),
```

the inner HMAC message has three 64-byte blocks after padding. Only these first
words can carry message data into a one-round compression:

- block 0: the first four bytes of the constant inner key pad;
- block 1: the first four bytes of constant `V0`;
- block 2: bytes `d[31] || z[0] || z[1] || z[2]`.

The last item follows directly from the byte offsets. The seed begins at inner
message offset 97: 64 bytes of key pad, 32 bytes of `V0`, and one control byte.
The third block begins at offset 128, hence at seed offset `128-97 = 31`.

The outer HMAC has two blocks. Its variable second-block first word is the first
four bytes of the inner digest. Therefore `K1` depends on no secret byte other
than `d[31]`.

Subsequent RFC6979 operations propagate only these reduced dependencies:

- `V1 = HMAC(K1,V0)` uses the first four key bytes of `K1` and constant `V0`;
- `K2 = HMAC(K1,V1 || 0x01 || d32 || z32)` again sees the same boundary word
  `d[31] || z[0:3]`, plus the reduced `K1` and `V1` dependencies;
- `V2 = HMAC(K2,V1)` and the output `HMAC(K2,V2)` propagate those dependencies
  without introducing another seed block.

Consequently, for this exact construction,

```text
nonce1(d,z) = nonce1(d & 0xff, z & (0xffffff << 232)).
```

The right-hand side is a canonical representative with all irrelevant private
and message bytes set to zero. This equation is a structural consequence of the
implemented one-round block schedule; the tests below check that the executable
reference follows it.

## Public recovery construction

For each candidate `b` in `0..255`:

1. Set canonical candidate `d0 = b` and canonical message
   `z0 = z & (0xffffff << 232)`, where `z` is public.
2. Compute the one-round RFC6979 nonce using the existing pure public reference
   on `(d0,z0)` and reduce it modulo `N`.
3. Try both possible effective nonce signs required by low-S normalization.
4. With that nonce fixed, form the same public affine integer relation used in
   the zero-round attempt:

   ```text
   L = q*N + d,    0 <= d < N,
   L = (c*k_eff + e) mod 2^515,
   c = s*r^-1 mod N,
   e = -z*r^-1 mod N.
   ```

5. Reuse `AffineDivisionConstraint` from the word-level Sword implementation to
   obtain the unique quotient and canonical remainder by exact 32-bit-limb long
   division.
6. Accept only if `d*G == Q` and `x(k_eff*G) mod N == r`.

There were 256 distinct nonces among the 256 secret-byte candidates. This rules
out the zero-round explanation that the nonce is simply constant. Nevertheless,
only one of the 512 affine-division candidates passed both public gates.

No planted private key, planted nonce, truth row, or satisfying CNF assignment
was supplied to this loop. `Q` remains an independent public acceptance gate,
not an elliptic-curve constraint embedded in the CNF. Equality with planted `d`
was scored only after recovery.

## Dependency and recovery tests

`probe_one_round.py` passed all of the following:

- 200 deterministic random full-input cases, each comparing the original nonce
  with the nonce of its canonical `(d & 0xff, z_top3)` representative;
- 31 separate flips of every private-key byte other than the final byte, none of
  which changed the nonce;
- 29 separate flips of every message byte other than the first three, none of
  which changed the nonce;
- enumeration of all 256 final-byte candidates, which produced 256 distinct
  nonces;
- exactly one recovery accepted by the independent public `Q` and `r` checks;
- exact division identity and scalar-domain checks for the accepted candidate.

The byte-flip and random tests are executable corroboration. The block-offset
argument above is the reason the projection is exact rather than merely a
heuristic fitted to those samples.

## Original one-round CNF verification

`verify_one_round_cnf.py` independently rebuilt the full symbolic-nonce circuit
at `rounds=1`, including the RFC6979 HMAC network, low-S effective-nonce selector,
and affine ECDSA arithmetic relation.

It seeded only:

- recovered `d` and quotient `q`;
- the nonce-sign choice determined by the recovered public candidate.

It then evaluated the circuit's functional gates in creation order and checked
all original clauses. Results:

```text
variables                                  111,505
clauses                                    606,368
bad clauses                                      0
gates evaluated                          110,990
nonce match                                 true
effective nonce match                       true
arithmetic identity match                   true
Q match                                     true
signature r match                           true
planted d match, scored afterward           true
```

This verifies that the recovered values define a genuine witness for the
original one-round encoding, not merely for a detached arithmetic equation.
Witness construction and verification remain distinct from discovering the
witness with the general reverse-residual solver.

## Reproduction

From the workspace root:

```bash
python -B one_round_affine_20261231/probe_one_round.py
python -B one_round_affine_20261231/verify_one_round_cnf.py
```

Machine-readable results:

- `one_round_recovery.json`: projection tests, candidate enumeration, recovered
  values, and public acceptance gates;
- `one_round_cnf_verification.json`: full original-CNF and arithmetic witness
  verification.

Implementation files:

- `probe_one_round.py`: canonical dependency tests and public recovery;
- `verify_one_round_cnf.py`: independent original-circuit construction and
  witness checking.

No earlier source or report was edited. The new recovery imports the existing
`AffineDivisionConstraint` but does not modify the original Sword or the
previous word-level implementation.

## Limitations and boundary of the result

1. **This is 8-bit enumeration plus affine inversion, not one direct division.**
   The one-round nonce is secret-dependent; the method removes that dependence
   by trying all 256 values of the only secret byte that can affect it.
2. **The projection is construction-specific.** It relies on the lab's RFC6979
   seed format, HMAC block lengths, one-round truncation, no mask/grind, and the
   tested low-S handling. Other cores, extra entropy, message alignments, or
   round counts require a new dependency analysis.
3. **No two-round or 64-round claim follows.** Additional rounds read additional
   block words and expand the dependency set. The single-byte projection cannot
   be extrapolated to the full construction.
4. **The structural metadata is supplied by the driver.** This experiment does
   not automatically discover small public projections in arbitrary CNFs.
5. **The general reverse solver was not rescued.** No residual-width, branch,
   elimination-work, or worst-case runtime bound is established. The general
   exact fallback remains potentially exponential.
6. **CNF verification is not general CNF solving.** The full-circuit check proves
   the recovered witness valid; it does not show that reverse Sword would find
   it unaided.
7. **There is no P=NP or general secp256k1 consequence.** The result exploits an
   extreme reduced-round truncation and its block-boundary artifact.

The natural next boundary test is the two-round construction: determine exactly
which additional seed bytes enter through `W[1]`, and whether the remaining
secret-dependency set is still small enough to enumerate using only public
data.
