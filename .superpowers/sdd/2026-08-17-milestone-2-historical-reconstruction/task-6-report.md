# Task 6 Report: Validation comparison + grading

## What was implemented

- `src/pec_lab/validation/comparison.py`
  - `ValidationEvidence` frozen dataclass with the six evidence frames plus a `metrics: dict[str, float]` bundle.
  - Pure, individually unit-tested functions: `compare_prices`, `compare_dispatch`, `compare_interconnectors`, `compare_binding_constraints`, `compute_energy_balance`, `analyse_marginal_mechanism`, `compute_metrics`.
  - `build_validation_evidence(result, scenario_dir)` reads the fixture parquets and delegates; it never mutates fixture files.
- `src/pec_lab/validation/grading.py`
  - `ValidationGrade` frozen dataclass (`grade`, `reasons`).
  - `grade_validation(evidence)` deriving A/B/C/FAIL from evidence metrics. Grades A/B structurally require dispatch, interconnector and binding-set checks to pass — a grade can never rest on RRP alone (AGENTS.md §5), and the RRP-only unit test enforces this.
- `src/pec_lab/validation/__init__.py` exporting the four public names.
- No nempy imports anywhere in `validation/`; only `DispatchResult` frames and fixture parquets are consumed.

## Fixture schema facts discovered (scenarios/2024-07-28-sa-scarcity/2010)

- All `actual/*` tables use lower-case MMS column names and carry `intervention` (all 0 for this interval) and tz-aware `settlementdate` (+10:00).
  - `prices.parquet` (5×54): `regionid`, `rrp` float64; SA1 RRP 12500.44, NSW1 299.99, VIC1 299.50.
  - `dispatch.parquet` (500×68): `duid`, `totalcleared` float64, `initialmw` float64; most other columns are object dtype.
  - `interconnectors.parquet` (6×18): `interconnectorid`, `mwflow` float64 (note `meteredmwflow`/`mwlosses` are object dtype), `exportlimit`/`importlimit` float64.
  - `constraints.parquet` (1062×13): `constraintid`, `rhs` float64, `marginalvalue` float64, **`lhs` is object (string) dtype**.
  - `regions.parquet` (5×125): `regionid`, `totaldemand` float64, `netinterchange` float64; most others object dtype.
- `historical/` constraint tables use lower-case names: `constraint_unit_lhs` (set, unit, service, coefficient — services are AEMO trader codes ENOF/LDOF/FCAS codes), `constraint_interconnector_lhs`, `constraint_region_lhs`, `constraint_rhs`, `constraint_type` (LE/GE/EQ + cost).
- Bid tables use UPPER-CASE names: `energy_price_bids` (DUID, BIDTYPE, DIRECTION, PRICEBAND1..10), `energy_volume_bids` (DUID, BIDTYPE, DIRECTION, MAXAVAIL, ENABLEMENT*, BANDAVAIL1..10, ramp rates).
- **Trap discovered:** `energy_volume_bids.DIRECTION` is null (`None`) on most rows while `energy_price_bids.DIRECTION` is populated. A naive join on DUID+BIDTYPE+DIRECTION returns zero rows. The join now uses DUID+BIDTYPE and rejects pairings whose directions are both present and different (8 bidirectional DUIDs have duplicate ENERGY rows).

## Threshold constants and SPEC references

In `comparison.py` (all commented as diagnostic, not calibration):

| Constant | Value | Source |
|---|---|---|
| `DUID_ABS_TOLERANCE_MW` / `DUID_REL_TOLERANCE` | 5 MW / 2% | SPEC §7.2 (|delta| <= max(5 MW, 2%)) |
| `BAND_PRICE_TOLERANCE` | $1 | brief's operationalisation of SPEC §7.5 mechanism match |
| `BINDING_SLACK_TOLERANCE_MW` | 0.1 MW | solver feasibility tolerance for "slack ~ 0" |
| `ACTUAL_MARGINAL_VALUE_EPS` | 1e-6 | actual binding = MARGINALVALUE != 0 |

In `grading.py`:

| Constant | Value | Source |
|---|---|---|
| `PORTFOLIO_MAE_LIMIT_MW` | 5 MW | SPEC §7.2 |
| `MATERIAL_REPRODUCTION_MIN_PCT` | 95% | SPEC §7.2 (materially dispatched = actual >= 5 MW) |
| `INTERCONNECTOR_TOLERANCE_MW` | 10 MW | SPEC §7.2 |
| `BINDING_SET_JACCARD_MIN` | 0.9 | **not numeric in SPEC** — diagnostic minimum for SPEC §7.4 agreement; see deviations |
| `GRADE_A_SA_PRICE_REL_PCT` / `GRADE_A_SA_PRICE_ABS` | 1% / $50 (whichever larger) | brief / SPEC §7.5 Grade A |
| `GRADE_B_SA_PRICE_REL_PCT` | 20% | brief / SPEC §7.5 Grade B |

## Verification against the real fixture (echo-model identity check)

A throwaway script (not committed) fed the AEMO actuals back through `build_validation_evidence` as if they were model output. Result: all metrics perfect, binding Jaccard 1.0, and the marginal mechanism resolved to the true price setters — NSW1 299.99 = TUMUT3 PRICEBAND8, VIC1 299.50 = MURRAY PRICEBAND8, SA1 12500.44 = PPCCGT PRICEBAND9 (cleared 380.27 MW into band 9). `grade_validation` returned Grade A. This identity property (perfect reconstruction ⇒ Grade A) was the acceptance check for the two bugs below.

Two defects were found and fixed via failing tests first:

1. **Null DIRECTION join bug** (above): initially produced zero marginal-band candidates against the real fixture.
2. **Degenerate at-limit constraints**: 6 hold-at-zero caps (e.g. `S_TIBG1_ZERO`, `#GSWF1B1_E`) have rhs ≈ 0.0001 MW, actual LHS 0 (at the limit) and MARGINALVALUE 0. Under the brief's two binding definitions (actual: mv != 0; model: slack ~ 0) these can never agree, even for a perfect reconstruction (echo-model Jaccard was 0.25). Rows where the model is at the limit AND the actual interval was also at the limit with zero marginal value are flagged `degenerate` in `constraint_comparison` and excluded from the Jaccard. This uses only source data (the actual `lhs` column) and makes the metric measure genuine disagreement; it is not threshold tuning.

## Test results

- `tests/unit/test_validation_comparison.py`: **15 passed** (price 1, dispatch 3, interconnector 1, binding incl. degenerate flag 2, metrics/Jaccard 1, energy balance 1, marginal mechanism 5, end-to-end `build_validation_evidence` against a synthetic fixture directory 1).
- `tests/unit/test_validation_grading.py`: **9 passed** — includes the five required scenarios (perfect→A; 10% SA drift same mechanism→B; wrong marginal band with matching dispatch→C; dispatch mismatch→FAIL; RRP-only match with bad dispatch→FAIL, asserted not in {A, B}) plus binding-mismatch blocks A/B, interconnector-mismatch blocks A/B, unexplained model price blocks A/B, and reasons-content.
- Focused run: `24 passed in 1.35s`.
- Broader offline suite `tests/unit tests/integration -q --ignore=tests/unit/test_nempy_engine.py`: **102 passed, 1 skipped** (the skip is `test_real_aemo_catalog_smoke.py`, gated on `PEC_LAB_RUN_REAL_AEMO=1`). No failures from the concurrent task's in-progress files.

## Deviations from the brief / judgement calls a reviewer should scrutinise

1. **`BINDING_SET_JACCARD_MIN = 0.9` is an invented numeric.** The brief requires binding-set agreement to gate A/B but gives no bound and SPEC §7.4 is qualitative. 0.9 is documented as diagnostic; revisit when the first real solver validation lands.
2. **Degenerate binding-row exclusion** (described above) goes beyond the brief's literal definitions. Direction of error is conservative for real mismatches (a genuinely mis-binding model set still counts) but a reviewer should confirm the `degenerate` predicate (model at limit ∧ actual at limit ∧ actual mv == 0).
3. **Constraint evaluability**: model binding is recomputed from ENOF/LDOF unit terms and interconnector terms only. Sets with region-level LHS terms (FCAS requirements), non-energy unit services, or EQ type are excluded from the comparison (563 of 1062 fixture sets remain). `DispatchResult` exposes constraint inputs, not solver duals — surfacing engine binding/marginal values later would make this like-for-like (noted for the engine task).
4. **Marginal-band candidates are NEM-wide**, not per-region price-setting chains: the fixture has no DUID→region mapping. With the ±$1 tolerance this is weaker than a true price-setting-chain check; loss-factor-scaled prices and inter-regional transfers are also not modelled in the check. The echo-model run shows exact matches for this interval regardless.
5. **Energy balance** uses the nempy region-summary convention (`dispatch`, `inflow`, loss columns; missing loss columns treated as 0) against `actual/regions.parquet` TOTALDEMAND. Residual is reported in `reasons` but does not gate A/B, since the brief enumerates only dispatch + interconnector + binding-set as structural gates.
6. **Intervention handling**: `_read_actual` keeps the max-intervention rows if a table ever contains multiple intervention values (this interval has only 0). If a future scenario has an intervention run, the price-run/physical-run split needs a deliberate decision.
7. **Units missing from the model** are compared as 0 MW dispatched (they surface as errors rather than disappearing); units missing from constraint LHS evaluation contribute 0 MW.

## Files touched (all owned by this task)

- `src/pec_lab/validation/__init__.py` (new)
- `src/pec_lab/validation/comparison.py` (new)
- `src/pec_lab/validation/grading.py` (new)
- `tests/unit/test_validation_comparison.py` (new)
- `tests/unit/test_validation_grading.py` (new)
- `.superpowers/sdd/2026-08-17-milestone-2-historical-reconstruction/task-6-report.md` (this report)

No files under `scenarios/`, `src/pec_lab/engine/`, `tests/unit/test_nempy_engine.py` or `tests/regression/` were modified.
