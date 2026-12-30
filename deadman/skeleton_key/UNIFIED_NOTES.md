# unified_sat — state, fixes, and b8 findings

b8 = `ecdsa_ladder.gen_instance(8)` / `build(8, 1.0)`:
**6,572 vars, 20,039 clauses**. Reference results on the identical CNF:

| solver | result | time | d_match |
|---|---|---:|---|
| CaDiCaL 1.9 (`Cadical195`) | SAT | **0.20 s** | true |
| jacsat (repo DPLL) | SAT | **4.53 s** | true |
| unified_sat as shipped before this pass | UNKNOWN | ~20 s | — |

So b8 is not evidence that the algebra is wrong; it was evidence that the
**final search layer of unified_sat was much weaker than the DPLL it wraps**.
The chunked Gray-prefix fallback burned its whole budget in one corner of the
prefix space (2,000,000 chunks, 100% pruned by prefix-only clauses) even though
CDCL/DPLL finds the model immediately.

## Fixes landed

1. **Termination bug.** `need_lift=True` was never cleared when
   `use_lift=False` or `max_algebra_rounds` was exhausted, so the algebra loop
   spun forever. `unified_sat_test.py validate` now runs.
2. **Stale free list.** Cluster filtering could force variables while
   `free`/`prefix`/`suffix` still contained them, so `_witness` overwrote forced
   values and the witness assertion failed. Free lists are recomputed locally.
3. **Sparse cluster/partition.** Scopes are frozensets with a
   `var -> cluster` inverted index instead of n-bit masks scanned against every
   cluster. `_partition_free_vars` uses dicts keyed by the free set. This made
   the clustering pass linear in literals instead of `scopes * clusters`.
4. **Local renumbering.** After the algebra fixpoint, the residual variables are
   renumbered `0..F-1`; all remains of the search use F-bit masks, not
   global-id-width masks. Known-false literals and satisfied clauses are dropped
   once.
5. **Cached clause columns.** `pos/neg`, row adjacency and occurrence OR are
   cached by clause-DB length; compaction no longer forces a full
   `pack_cols + build_rows` rebuild per round.
6. **Delta-mask transpose.** Gray transition masks are built from the RREF
   dependency map in O(nnz) with byte-level extraction, not O(pivots x
   independents) full-width AND/bit_counts.
7. **Linear-elimination normal form** (`build_reduced_system`). The linear
   subsystem is RREF'd, pivot variables are substituted through the residual
   gate/clause ANF, rows that become linear are absorbed and the linear system is
   re-solved. Only the strictly nonlinear core is returned to the caller; the
   linear basis is returned separately for BCP/GF(2).
8. **XL/F4 degree extension**, target total degree **3**, one stall-triggered
   Macaulay pass:
   - F4 mode (`xl_select="f4"`, default): critical pairs from **leading
     monomials**, multiplier = `lcm/LM`, coprime pairs skipped by the product
     criterion, degree->=2 subset pairs against degree-3 LMs included.
   - XL mode (`xl_select="xl"`) retains support/hub multiplication.
   - Macaulay columns are ordered **degree-descending** so `rref` pivots the
     high-degree monomials first; without this, XL rows are largely inert.
   - `xl_rounds=0` disables; `xl_degree=3`; `max_xl_rows=8192`.
9. **Reduced row basis is now storable for search.** `last_basis` retains the
   post-RREF rows over monomial columns. `_materialize_lift_rows` can turn
   degree->=1 monomials into `y_S <-> AND(S)` auxiliaries and their rows into XOR
   equations. This is OFF by default because of the A/B below.
10. **Exact fallback.** If the chunked decomposition exhausts its budget,
    `solve_unified` now hands the accumulated clause DB (originals + learned
    nogoods + BCP/GF(2)/cluster units) to `jacsat.solve` instead of returning
    UNKNOWN. This makes b8 **SAT / d_match=true in ~57 s**, with
    `fallback_calls=1`. `fallback=None` restores strict budget semantics.

## Key negative/positive results

* **Linear rows:** removing degree-1 *original-variable* definitions is correct
  (substitute them everywhere, keep the normal-form map). What was too
  aggressive was discarding the **reduced monomial row space** after every
  pass. Rebuilding from clause ANF loses the Buchberger/F4 closure.
* **Monomial materialization:** defining every monomial column in the short
  rows as a Tseitin auxiliary is rank-equivalent as a linear system; on b8 it
  produced **0 new original units** at the root and grew the prefix clause set
  from 12,008 to 21,320 (4,096 aux vars / 2,247 equations). It is search-state
  dependent, not an algebraic strengthening; default OFF.
* **XL strength ladder (b8):** linear elimination only 26 units / 25 s;
  repeated XL D=3 35 units / 90 s; repeated F4-lite D=3 38 units / 132 s;
  one-pass F4 D=3 33 units / 61 s (8k rows) and 35 units / 88 s (32k rows).
  All of those alone still ended UNKNOWN — the residual core is a search
  problem, and the exact jacsat fallback is what closes it.
* **What F4 needs next:** a persistent polynomial basis with tail
  interreduction, the chain criterion, and symbolic preprocessing that adds
  only the reducer multiples needed to clear the selected S-polynomial. The
  current implementation keeps one row per leading monomial and discards the
  basis every round, so it is closer to filtered XL than to F4.

## Recommendations

1. Keep `fallback="jacsat"` (default) for capped searches; strict budgeted
   runs should pass `fallback=None`.
2. Do not enable `materialize_rows` unless a later search policy actually uses
   partial product assignments; it adds variables without root pruning.
3. If investing further in algebra: implement the persistent F4 basis above,
   with metrics `new_leading_monomials`, `univariate_rows`, and
   `degree_histogram` per pass. Stop at LM closure, not at “no units this
   round”. Then raise D only for small-support rows.
4. If investing further in search: replace Gray sampling of the prefix space
   with CDCL/DPLL over the residual clauses (the fallback is exactly this);
   Gray enumeration is useful only as an exhaustive completeness certificate,
   and its first 2M samples are provably unrepresentative.

## Reproduction

```
python unified_sat_test.py validate 400
python unified_sat_test.py fuzz 800
python unified_sat_test.py bench
python unified_sat_test.py b8 6 2000
python bench_nonce_compare.py sha256 2 nonce unified 200000
```

`bench_nonce_compare.py` is the rfc6979lab circuit harness; `b8` now reports
SAT once the exact fallback is enabled.
