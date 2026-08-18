# Task 6 Fix Report: BDOF terms in the binding-constraint gate

Fixes the Important review finding on commit 461199f: the model-binding
recomputation in `validation/comparison.py` treated `{"ENOF", "LDOF"}` as the
only energy LHS services, silently excluding 274 constraint sets that carry
BDOF (bidirectional-unit energy offer) terms — including the actually-binding,
price-setting `V^^SML_NIL_3` — and disclosed nothing about the coverage gap.

## What changed

- `src/pec_lab/validation/comparison.py`
  - `_ENERGY_LHS_SERVICES` now includes `BDOF`; the misleading "FCAS trader
    services" comment was replaced with an accurate description of what is
    excluded (FCAS trader services, and DROF pending verification) and why.
  - `compare_binding_constraints` values unit LHS terms per trader service:
    ENOF = generator-side energy dispatch, LDOF = load-side energy dispatch
    (consumption-positive), BDOF = net MW (generator − load). When the model
    frame has no `dispatch_type` column, the per-unit sum is taken as already
    following the AEMO TOTALCLEARED convention (see below).
  - Non-evaluable sets are no longer dropped from `constraint_comparison`;
    they are kept with a new `evaluable` = False flag (`model_binding` forced
    False) so the coverage is visible in the evidence frame.
  - `compute_metrics` adds `actual_binding_sets_total`,
    `actual_binding_sets_evaluable`, `actual_binding_sets_excluded`; the
    Jaccard is still computed over evaluable (non-degenerate) sets only.
- `src/pec_lab/validation/grading.py`
  - The binding-set reason now discloses coverage, e.g.
    `binding-constraint set agreed: Jaccard 1.00 (min 0.9); 3 of 15 actual
    binding sets evaluable, 12 excluded from the comparison`.
  - Thresholds unchanged — this is a classification-correctness fix.
- Tests: 6 new/updated cases in `tests/unit/test_validation_comparison.py`
  (BDOF evaluable + net convention with `dispatch_type`, net-not-gross guard,
  no-`dispatch_type` net path, LDOF load-side path, evaluable-flag behaviour,
  coverage metrics) and 1 new + 1 updated in
  `tests/unit/test_validation_grading.py` (coverage disclosure in reasons).
  All were written first and failed for the expected reasons.

## Verified BDOF sign convention

Three independent sources agree; documented here as the basis for the code:

1. **Fixture** (`scenarios/2024-07-28-sa-scarcity/2010`): `V^^SML_NIL_3`
   carries GANNB1 `BDOF +0.180` alongside GANNBG1 `ENOF +0.180` and GANNBL1
   `LDOF -0.180` — the BDOF coefficient has the ENOF (generation-positive)
   sign for the same physical plant. Recomputing the LHS from actual
   TOTALCLEARED (net for bidirectional units, consumption-positive for the
   load DUID GANNBL1) plus the Murraylink MWFLOW reproduces the actual LHS
   exactly: 148.023859 vs recorded 148.02386 (= RHS; marginal value
   −10,903.06). All 8 bidirectional DUIDs (BALB1, BHB1, DALNTH1, DPNTB1,
   GANNB1, RIVNB2, TIB1, WANDB1) have TOTALCLEARED 0.0 this interval, with
   duplicate GENERATOR/LOAD ENERGY bid rows per DUID.
2. **nempy input translation** (`nempy/historical_inputs/constraints.py:74-76`):
   the trader-service map sends `ENOF`, `LDOF`, `DROF` **and `BDOF`** to the
   model service `'energy'` — nempy's own solve evaluates BDOF terms as
   energy terms.
3. **nempy constraint linkage** (`nempy/spot_market_backend/variable_ids.py:164-171`):
   in the unit-level constraint map used for generic constraints
   (`markets.py:2960`), a bidirectional unit's **load-side** energy variables
   get coefficient **−1.0** (generator side +1.0). A BDOF LHS term therefore
   applies `coefficient × (generator MW − load MW)` — net, generation-positive.

Mapping model output onto this: `market.get_unit_dispatch()` (assembled into
`DispatchResult.unit_dispatch` by `nempy_engine._assemble_result`) returns
`unit, dispatch_type, service, dispatch` with non-negative per-side values, so
with `dispatch_type` present the code computes the net explicitly
(`gen − load`); this is unambiguous. Without a `dispatch_type` column (the
synthetic tests and the echo-the-actuals check, which feed TOTALCLEARED), the
per-unit value is already net under the AEMO convention and is used as-is.
The ambiguous case — a bidirectional unit whose frame lacks `dispatch_type`
and whose dispatch is *not* net — cannot arise from either producer and is
documented in the `compare_binding_constraints` docstring rather than
special-cased.

**DROF remains excluded** (11 LHS rows in the fixture): nempy maps it to
energy too, but no binding DROF set exists in this interval to verify the
wholesale-demand-response sign convention against, so including it would be a
guess. The exclusion is now stated accurately in the comment and counted in
the coverage metrics.

## Verification against the real fixture (echo-the-actuals identity check)

Throwaway read-only script (not committed) fed the AEMO actuals back through
`build_validation_evidence` as a fake `DispatchResult`. Full output:

```
=== evaluable-set count ===
constraint_comparison rows: 1062
evaluable sets: 837 (was 563 of 1062)

=== binding coverage ===
actual_binding_sets_total: 15.0
actual_binding_sets_evaluable: 3.0
actual_binding_sets_excluded: 12.0
evaluable & actual-binding sets: ['T::T_NIL_1', 'V^^SML_NIL_3', 'V_VS_LB_HY_50']

=== V^^SML_NIL_3 ===
actual_binding         True
model_binding          True
rhs               148.02386
degenerate            False
evaluable              True
evaluable and agrees: True

=== identity-check metrics / grade ===
binding_set_jaccard: 1.0
duid_mae_mw: 0.0 max_ic_delta_mw: 0.0
max_price_delta: 0.0
grade: A
 reason: dispatch passed: MAE 0.00 MW (limit 5.0), material units within tolerance 100.0% (min 95.0%)
 reason: interconnector flows passed: max delta 0.00 MW (limit 10.0)
 reason: binding-constraint set agreed: Jaccard 1.00 (min 0.9); 3 of 15 actual binding sets evaluable, 12 excluded from the comparison
 reason: price-setting mechanism matches actual marginal band
 reason: SA1 price delta $0.00 (0.00%); Grade A envelope $125.00, Grade B envelope 20.0%
 reason: energy-balance max residual 0.00 MW
 reason: grade A

=== disagreements over evaluable, non-degenerate sets ===
(none)
```

Before/after summary:

| Quantity | Before | After |
|---|---|---|
| Evaluable constraint sets | 563 of 1062 | 837 of 1062 |
| Actual binding sets evaluable | 2 of 15 (`T::T_NIL_1`, `V_VS_LB_HY_50`) | 3 of 15 (+ `V^^SML_NIL_3`) |
| `V^^SML_NIL_3` (price-setting, mv −10,903) | silently dropped | evaluable, agrees |
| Coverage disclosure in grading reasons | none | "3 of 15 actual binding sets evaluable, 12 excluded" |

The remaining 12 excluded binding sets are genuinely outside the energy
recomputation: 11 are regional FCAS requirement constraints (region-level
LHS terms) and 1 (`F_T_AUFLS2_R6`) has only an R6SE unit term.

## Test results

- Focused: `tests/unit/test_validation_comparison.py` +
  `tests/unit/test_validation_grading.py` → **30 passed** (was 24; 8 tests
  failed before the implementation, all for the expected reasons).
- Full offline suite `tests/unit tests/integration -q` → **152 passed,
  1 skipped** (the skip is `test_real_aemo_catalog_smoke.py`, gated on
  `PEC_LAB_RUN_REAL_AEMO=1`).

## Surprises / notes for the reviewer

1. nempy maps **DROF** to energy as well; keeping it excluded is a deliberate
   verification-scope decision, not an oversight (documented in the comment
   and above). Revisit if a scenario with a binding DROF set appears.
2. `DispatchResult.unit_dispatch` actually carries a `dispatch_type` column
   from nempy that the `domain/results.py` docstring does not mention
   ("columns: unit, service, dispatch"). The validation layer now uses it
   when present; the docstring in `domain/` is another task's file and was
   left alone.
3. `compare_dispatch` and `_marginal_band_prices` still group energy dispatch
   by unit without netting `dispatch_type`. For a bidirectional unit dispatched
   on one side only (the normal solver outcome) this is correct; a
   simultaneously-dispatched gen+load pair would overstate `model_mw` against
   net TOTALCLEARED there. Out of scope for this finding (binding gate only),
   flagged for the engine-validation integration task.
