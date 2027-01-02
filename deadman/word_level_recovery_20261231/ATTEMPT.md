# Word-level Sword recovery attempt

Date: 2026-12-31

## Result and precise scope

**The specialized word-level Sword front end recovered the planted private key
from the public, folded zero-round arithmetic instance and produced a complete
assignment satisfying every CNF clause.** A separate checker also used the
recovered values to construct a witness for the original unfolded zero-round
CNF, again with no unsatisfied clauses.

This is a stronger result than the earlier public-only arithmetic cross-check:
`WordLevelReverseSwordOfOrigin.solve()` itself returned the verified model. It
is also different from the earlier bit-level reverse-residual run, which timed
out without a model.

The claim is deliberately narrow:

- successful on the degenerate **zero-round** RFC6979 construction;
- successful because its public constant nonce leaves an explicit affine
  division problem with a known integer left-hand side and modulus;
- not a general symbolic-symbolic multiplier algorithm;
- not a general residual-width or polynomial-time SAT result;
- not a one-round or full 64-round RFC6979 recovery;
- not a general attack on secp256k1.

No planted private key or planted witness assignment was supplied to the
solver. The planted `d` was read only after recovery for scoring.

## Recovered values

```text
status = RECOVERED_AND_VERIFIED
method = word_level_long_division+functional_gate_completion

d = 0x57800ad7f55f18285b3b2f241f173a5c17eb39527fe3bffe89ffe640bde008eb
k_eff = 0xa827999ced9eba14f1bbcdc8953fd4e8443949fc6c15a2307e0f66ac6f833464
q = 0x4e24d810a0028ac4f9cd341148a96ecb847579230de6c649049bfb1cb14c3764
```

The following checks all passed:

```text
folded CNF variables                         37,658
folded CNF clauses                          207,470
solver phase                             0.2501086 s
whole command, including construction      2.5284442 s
reverse-residual steps                            0
functional gates evaluated                 37,144
unsatisfied folded CNF clauses                    0
integer arithmetic identity                  true
signature r check                            true
public Q check                               true
planted d match, scored afterward            true
```

Zero reverse steps is expected: the arithmetic shortcut constructed and
verified a model before the general reverse-residual loop was entered. The
0.25-second measurement therefore covers the successful word-level front end,
not a completed bit-level elimination of the circuit.

## Circuit and acceptance boundary

The folded instance uses the public zero-round constant nonce and encodes an
integer relation of the form

```text
L = q*N + d,    0 <= d < N,
```

where `N` is the secp256k1 group order, `L` is known from public signature and
nonce data, and the CNF contains bit vectors for `q` and `d`. The scalar-domain
restriction `0 <= d < N` is an explicit part of `AffineDivisionConstraint`, not
an after-the-fact filter.

Public `Q` is **not** embedded as an elliptic-curve constraint in this CNF. It
remains an independent acceptance gate. A result is labeled
`RECOVERED_AND_VERIFIED` only when all of these checks pass:

1. the complete assignment satisfies every generated CNF clause;
2. the unbounded-integer arithmetic identity holds;
3. `x(k_eff*G) mod N == r`;
4. `d*G == Q`.

Equality with planted `d` is then reported separately as an after-recovery
score. These gates matter: the wrong nonce-sign test below produced a valid CNF
and arithmetic witness but was correctly rejected because its `Q` did not
match.

## Algorithm

### 1. Exact 32-bit-limb long division

`AffineDivisionConstraint.derive()` divides the known nonnegative integer `L`
by the known modulus `N`, using base `B = 2^32`. For each input limb from most
significant to least significant, it computes

```text
A      = remainder*B + input_limb
digit  = floor(A/N)
remainder = A - digit*N
```

The invariant before each step is `remainder < N`. Consequently
`A < N*B`, so every quotient digit fits in one 32-bit limb. The 515-bit input
requires 16 limbs. At completion, the code checks

```text
q*N + remainder == L
0 <= remainder < N
```

and checks that both derived integers fit their CNF bit vectors. The canonical
remainder is the candidate private scalar `d`; the accumulated digits form
`q`.

This is exact integer arithmetic. It does not enumerate carries, guess
quotient limbs, branch on private-key bits, or invoke the planted witness.

### 2. Functional gate completion

The derived quotient and remainder bits seed their corresponding CNF literals.
The front end then traverses the instance's creation-ordered gate metadata and
evaluates AND, OR, XOR, XOR3, MUX, and MAJ gates. Separate full-adder metadata
is skipped because its logic is already represented by XOR3 and MAJ gates.

Any still-unassigned variable is provisionally set to false. This is not by
itself evidence of satisfiability, so the implementation then evaluates every
original CNF clause. The arithmetic shortcut is accepted only if the number of
bad clauses is zero.

### 3. Exact fallback and external verification

If division, gate completion, or full-CNF verification fails, the shortcut
returns no model. `solve()` then delegates to the unchanged exact
`ReverseSwordOfOrigin` implementation. An arithmetic candidate is never
silently returned as SAT without CNF verification.

After a model is found, `run_word_sword.py` independently rechecks the CNF,
integer identity, signature `r`, and public `Q`, and only then compares against
the planted key.

## Original unfolded-CNF verification

The folded and unfolded circuits are related but not identical encodings. To
avoid treating folded-CNF satisfaction as sufficient,
`verify_word_full_cnf.py` re-seeded the recovered `d`, `q`, and `k_eff` into the
original unfolded zero-round circuit, evaluated its functional gates, and
checked every original clause.

```text
original unfolded CNF clauses          207,735
unsatisfied original clauses                 0
functional gates evaluated              37,144
public Q match                            true
planted d match                           true
general-rounds claim                     false
```

Thus the specialized Sword front end recovered `d` from the folded public
arithmetic relation, and its recovered values also yield a witness for the
original unfolded zero-round CNF.

## Validation performed

All commands used `python -B`; the new Python sources also set
`sys.dont_write_bytecode = True`.

### Division tests

`test_word_sword.py` passed 209 cases:

- nine edge-case combinations using quotients `0`, `1`, and `2^257-1`, and
  remainders `0`, `1`, and `N-1`;
- 200 deterministic random 257-bit quotient and scalar-remainder cases.

Every case returned exactly the expected quotient and remainder and verified
the division identity.

### Public acceptance-gate tests

- Correct nonce sign: `RECOVERED_AND_VERIFIED`.
- Wrong nonce sign: `MODEL_REJECTED_BY_PUBLIC_GATE`. Its arithmetic identity
  was valid and its folded CNF had zero bad clauses, but `Q_match` was false.

### Contradictory-CNF test

A unit clause contradicting the derived private-key bit was added to a test
instance. Long division still succeeded, but `_attempt_word_model()` rejected
the candidate because the full-CNF check found the contradiction. This checks
that arithmetic success cannot bypass CNF validation.

### General fallback tests

With no arithmetic metadata, 50 random small CNFs were solved through the exact
reverse fallback. Every SAT/UNSAT verdict agreed with exhaustive enumeration,
and every returned model satisfied its formula.

These finite tests validate the observed implementation behavior; they are not
a proof of polynomial runtime or universal completeness.

## Comparison with bit-level reverse Sword

The final optimized public-folded bit-level run from the preceding attempt used
the same general reverse-solver family but no word-arithmetic shortcut:

```text
status                    ABORTED
variables                  37,658
clauses                   207,470
elapsed                   363.37 s
reverse steps                 951
recursive branches              0
model                      none
```

By contrast, the word-level front end returned a verified model in 0.2501
seconds of solver time with zero reverse steps. This demonstrates the value of
recognizing the explicit arithmetic structure in this instance. It does not
show that the general reverse-residual construction was repaired or that its
residuals are polynomially bounded.

## Reproduction

From the workspace root:

```bash
python -B word_level_recovery_20261231/run_word_sword.py 30 1
python -B word_level_recovery_20261231/test_word_sword.py
python -B word_level_recovery_20261231/verify_word_full_cnf.py
```

Machine-readable observations are stored in:

- `word_sword_recovery.json`: recovery values, timings, CNF and public gates;
- `word_test_results.json`: division, rejection, contradiction, and fallback
  test summary;
- `word_full_cnf_verification.json`: original unfolded-CNF witness check.

Implementation files:

- `word_sword.py`: exact affine division, gate completion, CNF gate, and exact
  fallback;
- `run_word_sword.py`: public-only instance construction and recovery driver;
- `test_word_sword.py`: arithmetic and solver regression tests;
- `verify_word_full_cnf.py`: independent original-circuit witness evaluation.

The prior `sword_of_origin/SwordOfOrigin` source was not edited. The new
front end is a subclass of the previously added `ReverseSwordOfOrigin`.

## Remaining limitations

1. **The left-hand side is constant here.** At zero rounds, the reduced nonce
   construction is input-independent. Once the public constant nonce is
   folded, recovering the scalar is ordinary exact division by `N`. The method
   does not solve a general multiplier with two unknown wide operands.
2. **Arithmetic metadata is supplied explicitly.** The driver identifies the
   `L`, `N`, quotient-literal vector, and remainder-literal vector. The solver
   does not discover arbitrary exploitable affine divisions in arbitrary CNFs.
3. **The fallback retains worst-case exponential behavior.** Full-CNF
   verification makes the shortcut sound for accepted models, but it does not
   improve the general solver's completeness, residual growth, or runtime
   bounds when no shortcut applies.
4. **`Q` remains external.** The CNF model alone admitted the wrong-sign
   arithmetic candidate. Public-key verification was necessary to select the
   intended signature-compatible recovery.
5. **No nonzero-round recovery is claimed.** One-round and 64-round instances
   were not solved or validated by this experiment. In particular, the
   zero-round constant-nonce simplification cannot be assumed to survive.
6. **No P=NP consequence follows.** This is structure-specific arithmetic plus
   linear-time witness checking for a constructed candidate, not a universal
   polynomial-time CNF solver.

The meaningful next experiment is to determine whether any comparably explicit
word-level affine relation remains in the one-round construction without using
planted data. If it does not, the present shortcut has reached its natural
boundary rather than merely needing a larger time budget.
